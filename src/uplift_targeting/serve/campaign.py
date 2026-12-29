"""The batch job: one campaign's targeting list, written once (D132-D138).

It reads customer IDs and the seven features, never an outcome. It sets the permanent control group aside, scores
everyone, and emails the highest scores within the budget. Three files go to outputs/campaigns/<ID>/:

- targeting_list.csv: the customers to email, and nothing about money (D129).
- assignments.parquet: everyone, for monitoring only. `would_email` marks the control customers who would have been
  emailed: the fair comparison for the customers who were (D134).
- run.json: the inputs, the counts and the verdict.

The policy failed its test, and every row that names a customer says so (D117).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.hillstrom import FILENAME, verify
from uplift_targeting.evaluate import judge
from uplift_targeting.evaluate.evaluation import verdict
from uplift_targeting.evaluate.judge_guard import _git, file_sha256
from uplift_targeting.evaluate.policy_value import budget_count
from uplift_targeting.features.build import FEATURES, build_features
from uplift_targeting.serve.assign import (
    CONTROL_SALT,
    EMAIL_SALT,
    MENS,
    TIE_SALT,
    WOMENS,
    check_campaign_id,
    check_ids,
    emails,
    in_control,
    tie_key,
)
from uplift_targeting.serve.final_model import (
    MANIFEST,
    MODEL,
    MODEL_ECONOMICS,
    FinalModelError,
    library_versions,
    load_final_model,
)

CAMPAIGNS = Path("outputs/campaigns")
TARGETING_LIST, ASSIGNMENTS, RUN = "targeting_list.csv", "assignments.parquet", "run.json"
CAMPAIGN_ECONOMICS = (*MODEL_ECONOMICS, "budget_share", "control_share")
NOTE = "Demonstration only: this targeting policy failed its test. Don't use it to choose customers for profit"
SMALL = 0.05  # below this share emailed, stop and ask (Phase 8 brief)


class CampaignError(RuntimeError):
    """The campaign would replace or contradict one that already exists, or carry a wrong warning."""


# --- who is emailed ---------------------------------------------------------------------------------------------------


def decide(ids: Sequence[str], scores, econ: Economics, campaign_id: str) -> pd.DataFrame:
    """One row per customer, sorted by ID: their group, whether they are emailed, with which email, and their rank.

    The budget is a share of the customers outside the control group (D11), and only scores above zero are emailed
    (D07). `would_email` applies the same cut-off to the control group. If the budget isn't used up, that cut-off is
    zero, so every control customer with a positive score would have been emailed.
    """
    scores = np.asarray(scores, dtype=float)
    if scores.shape != (len(ids),) or not np.isfinite(scores).all():
        raise ValueError("scores must hold one finite number per customer")
    control = in_control(ids, econ.control_share)
    order = np.lexsort((tie_key(ids), -scores))  # everyone, best first; ties by hash, never by place in the file
    place = np.empty(len(ids), dtype=int)
    place[order] = np.arange(len(ids))

    budget = budget_count(econ.budget_share, int((~control).sum()))
    chosen = order[~control[order]][:budget]
    chosen = chosen[scores[chosen] > 0]
    would = scores > 0
    if chosen.size == budget:  # the budget ran out, so the last customer emailed sets the cut-off
        would &= place <= (place[chosen[-1]] if budget else -1)

    email, rank = np.full(len(ids), None, dtype=object), np.zeros(len(ids), dtype=int)
    email[chosen] = emails([ids[i] for i in chosen], campaign_id)
    rank[chosen] = np.arange(1, chosen.size + 1)
    plan = pd.DataFrame(
        {
            "customer_id": list(ids),
            "group": np.where(control, "control", "eligible"),
            "would_email": would,
            "email": pd.array(email, dtype="string"),
            "rank": pd.array(rank, dtype="Int64"),
            "score": scores,
            "note": NOTE,
        }
    )
    plan["rank"] = plan["rank"].where(plan["rank"] > 0)
    return plan.sort_values("customer_id", ignore_index=True)


# --- what goes in -----------------------------------------------------------------------------------------------------


def read_hillstrom_customers(path: str | Path) -> pd.DataFrame:
    """Hillstrom's customers as a new campaign would see them: features only. Its row number is the ID (L8)."""
    frame = pd.read_csv(verify(path), usecols=list(FEATURES))
    return frame.assign(customer_id=np.arange(len(frame)))


def read_customers(path: str | Path) -> pd.DataFrame:
    """Customers from a CSV file with a customer_id and the seven features. IDs stay text, so 007 isn't 7."""
    return pd.read_csv(path, usecols=["customer_id", *FEATURES], dtype={"customer_id": str})


def _customers_sha256(ids: Sequence[str], X: pd.DataFrame) -> str:
    """The same for the same customers in any order."""
    order = sorted(range(len(ids)), key=ids.__getitem__)
    digest = hashlib.sha256("\n".join(ids[i] for i in order).encode())
    digest.update(X.to_numpy(dtype="<f8")[order].tobytes())
    return digest.hexdigest()


def _judged(root: Path) -> str:
    """The verdict, from the judge's numbers. The warning on every row says FAIL, so nothing else is accepted."""
    main = json.loads((root / judge.RESULTS).read_text())["main"]["profit"]["AIPW"]
    share = main["share_emailed"]["uplift"]
    found = verdict(main["differences"]["response"], main["values"]["uplift"], share)
    if found != "FAIL":
        raise CampaignError(f"the verdict in {judge.RESULTS} is {found!r}, but the warning on the list says it failed")
    return found


def _commit(root: Path) -> str:
    """The code that ran. A container has no repository and no git, so its image says which commit it was built from."""
    if shutil.which("git") is None:
        return os.environ.get("UPLIFT_COMMIT", "unknown")
    found = _git(root, "rev-parse", "HEAD")
    if found.returncode != 0:
        return os.environ.get("UPLIFT_COMMIT", "unknown")
    changed = _git(root, "status", "--porcelain").stdout.strip()
    return found.stdout.strip() + ("+changes" if changed else "")


# --- what comes out ---------------------------------------------------------------------------------------------------


def _list_of(plan: pd.DataFrame) -> pd.DataFrame:
    emailed = plan[plan["email"].notna()].sort_values("rank")
    return emailed[["customer_id", "email", "rank", "note"]]


def _write_list(plan: pd.DataFrame, path: Path) -> None:
    path.write_bytes(_list_of(plan).to_csv(index=False, lineterminator="\n").encode())


def _write_assignments(plan: pd.DataFrame, path: Path) -> None:
    plan.to_parquet(path, index=False)


def _write_run(run: dict, path: Path) -> None:
    path.write_text(json.dumps(run, indent=1) + "\n")


def _counts(plan: pd.DataFrame) -> dict[str, int]:
    control = plan["group"] == "control"
    counts = {
        "customers": len(plan),
        "control": control.sum(),
        "eligible": (~control).sum(),
        "scored_above_zero": (plan["score"] > 0).sum(),
        "emailed": plan["email"].notna().sum(),
        "mens": (plan["email"] == MENS).sum(),
        "womens": (plan["email"] == WOMENS).sum(),
        "control_would_email": (control & plan["would_email"]).sum(),
    }
    return {name: int(count) for name, count in counts.items()}


def _check_existing(folder: Path, inputs: dict, plan: pd.DataFrame) -> None:
    """The campaign exists: accept it only if it is this one, whole and unchanged (D138)."""
    run = json.loads((folder / RUN).read_text())
    other = [name for name, value in inputs.items() if run["inputs"].get(name) != value]
    if other:
        raise CampaignError(
            f"campaign {folder.name!r} already exists with other inputs ({', '.join(other)}). Use a new ID (D138)"
        )
    for name, recorded in run["files_sha256"].items():
        if file_sha256(folder / name) != recorded:
            raise CampaignError(f"{folder / name} has changed since the campaign was written")
    # The values and not the file, whose bytes depend on the version of pyarrow
    if not pd.read_parquet(folder / ASSIGNMENTS).equals(plan):
        raise CampaignError(
            f"campaign {folder.name!r} has the same inputs, but this code or machine gives a different result. The "
            "first one was kept"
        )


def run_campaign(
    root: Path,
    customers: pd.DataFrame,
    campaign_id: str,
    *,
    econ: Economics | None = None,
    model: Path = MODEL,
    manifest: Path = MANIFEST,
    campaigns: Path = CAMPAIGNS,
) -> Path:
    """Write one campaign, whole or not at all, and return its folder.

    customers: one row each, with a `customer_id` and the seven features. Any other column is ignored.
    """
    root, econ = Path(root), econ or load_economics()
    folder = root / campaigns / check_campaign_id(campaign_id)
    if "customer_id" not in customers.columns:
        raise ValueError("the customers need a customer_id column")
    ids = check_ids(customers["customer_id"])
    X = build_features(customers)
    judged = _judged(root)
    learner = load_final_model(root / model, root / manifest, econ)

    plan = decide(ids, learner.predict(X), econ, campaign_id)
    inputs = {
        "customers_sha256": _customers_sha256(ids, X),
        "model_sha256": file_sha256(root / model),
        "economics": {name: getattr(econ, name) for name in CAMPAIGN_ECONOMICS},
        "salts": [CONTROL_SALT, TIE_SALT, EMAIL_SALT],
    }
    counts = _counts(plan)
    if folder.exists():
        _check_existing(folder, inputs, plan)
        print(f"Campaign {campaign_id!r} already exists and is identical: nothing was written")
        return folder

    folder.parent.mkdir(parents=True, exist_ok=True)
    part = Path(tempfile.mkdtemp(prefix=".part-", dir=folder.parent))
    try:
        _write_list(plan, part / TARGETING_LIST)
        _write_assignments(plan, part / ASSIGNMENTS)
        run = {
            "campaign": campaign_id,
            "verdict": judged,
            "note": NOTE,
            "counts": counts,
            "inputs": inputs,
            "files_sha256": {name: file_sha256(part / name) for name in (TARGETING_LIST, ASSIGNMENTS)},
            "commit": _commit(root),
            "versions": library_versions(),
        }
        _write_run(run, part / RUN)
        part.chmod(0o755)  # mkdtemp makes a private folder
        part.rename(folder)
    except BaseException:  # also Ctrl-C
        shutil.rmtree(part, ignore_errors=True)
        raise
    print(f"{counts['emailed']:,} of {counts['eligible']:,} customers outside the control group: {folder}\n{NOTE}")
    if counts["emailed"] < SMALL * counts["eligible"]:
        print(f"WARNING: fewer than {SMALL:.0%} are emailed. Stop and ask. Don't change the model")
    return folder


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    parser = argparse.ArgumentParser(description="Write one campaign's targeting list.")
    parser.add_argument("campaign_id", help="a new name for each campaign, such as demo-001")
    parser.add_argument("--customers", type=Path, help="a CSV file of customers (default: Hillstrom's)")
    options = parser.parse_args(arguments)
    root = Path(root)
    hillstrom = root / "data" / "raw" / FILENAME
    needed = {root / MODEL: "make final-model", root / MANIFEST: "make final-model"}
    needed[options.customers or hillstrom] = "check the path" if options.customers else "make data"
    missing = [f"- {path}: {what}" for path, what in needed.items() if not path.exists()]
    if missing:
        raise SystemExit("The batch job isn't ready. Missing:\n" + "\n".join(missing))
    try:
        customers = read_customers(options.customers) if options.customers else read_hillstrom_customers(hillstrom)
        run_campaign(root, customers, options.campaign_id)
    except (CampaignError, FinalModelError, ValueError, PermissionError) as error:
        raise SystemExit(f"No campaign was written. {error}") from error
