"""Safeguards that run before the judging run computes anything (ADR 0003 §10; D51, D54, D64, D75, D81).

There is no untouched test set (L5). These checks are the protection against choosing and judging on the same
customers, against changing the protocol after the fact, and against rerunning until a result looks good:

- check_folds (data/folds.py): the folds are the ones the seed gives, and match the recorded SHA-256 (D64). The leak
  guard trusts the folds it is given, so this runs first.
- check_no_leak: no row of outer fold k was used to fit, select or refit anything for fold k, every row that should
  have been used is logged (D75), and fold k's scores came from fold k's model and cover exactly its customers.
- check_freeze: ADR 0003 is byte-for-byte the version whose SHA-256 was recorded when the owner approved it.
- check_not_already_judged: a committed reports/evaluation.md means the judge has run; a rerun needs a reason.
- check_clean_tree: no uncommitted change can affect the run.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from uplift_targeting.data.folds import check_folds

ROLES = ("inner_fit", "selection", "mu_fit", "refit")
ALL_ROWS_ROLE = "mu_fit"  # the outcome models behind Gamma use both groups, whoever the scored model learns from (D75)
FREEZE_KEY = "adr_0003_sha256"


class LeakError(RuntimeError):
    """A held-out customer touched its own fold's model, or a log is too incomplete to show that none did."""


class FreezeError(RuntimeError):
    """The protocol isn't frozen, has changed since it was frozen, or the working tree isn't clean."""


class RerunError(RuntimeError):
    """The judge has already run, and no reason for a rerun was given."""


# --- leak guard -------------------------------------------------------------------------------------------------


def load_selection_logs(directory: str | Path, seed: int) -> list[dict]:
    """The selection logs `seed{seed}_fold{k}.json` in `directory`, ordered by fold."""
    paths = sorted(Path(directory).glob(f"seed{seed}_fold*.json"))
    logs = [json.loads(p.read_text()) for p in paths]
    return sorted(logs, key=lambda log: log["outer_fold"])


def _as_eligible(eligible, n: int) -> np.ndarray:
    if eligible is None:
        return np.ones(n, dtype=bool)
    eligible = np.asarray(eligible)
    if eligible.dtype != bool or eligible.shape != (n,):
        raise LeakError("eligible must be one boolean per customer")
    return eligible


def _row_numbers(values, what: str) -> list[int]:
    """The rows as ints. int() alone would read 0.9 or True as a row, so anything else is refused (D81)."""
    rows = list(values)
    for row in rows:
        if isinstance(row, bool) or not isinstance(row, int | np.integer):
            raise LeakError(f"{what}: {row!r} is not a whole number, so it can't be a row number")
    return [int(row) for row in rows]


def check_no_leak(folds, logs: Sequence[dict], seed: int | None = None, score_model=None, eligible=None) -> None:
    """Refuse unless every outer fold's log is honest and complete.

    Each role must list exactly the rows it is allowed, each once: a log that leaves rows out can hide a leak (D75).
    Every fit is logged under one of ROLES; any other role is refused, as its rows would go unchecked (D81).
    With inner folds, `inner_fit` and `selection` list the rows used across all of them, which is every allowed row.

    folds: the outer fold of each customer (row index -> fold).
    logs: one dict per outer fold: {seed, outer_fold, model_id, indices: {role: [rows]}, scored: [rows]}.
    score_model: optionally, the model_id that produced each customer's score.
    eligible: optionally, a boolean per customer: who the scored model may learn from. None means everyone (the uplift
        learners); the response model passes the emailed customers. `mu_fit` always needs every training row.
    """
    folds = np.asarray(folds)
    eligible = _as_eligible(eligible, folds.size)
    fold_ids = [int(k) for k in np.unique(folds)]
    by_fold: dict[int, dict] = {}
    for log in logs:
        k = int(log["outer_fold"])
        if seed is not None and int(log["seed"]) != seed:
            raise LeakError(f"fold {k}: log is for seed {log['seed']}, the run is for seed {seed}")
        if k in by_fold:
            raise LeakError(f"fold {k}: more than one selection log")
        by_fold[k] = log
    missing = sorted(set(fold_ids) - set(by_fold))
    if missing:
        raise LeakError(f"selection logs missing for folds {missing}")
    unknown = sorted(set(by_fold) - set(fold_ids))
    if unknown:
        raise LeakError(f"selection logs for folds that don't exist: {unknown}")

    fold_of_model: dict[str, int] = {}
    for k in fold_ids:
        model_id = by_fold[k]["model_id"]
        if model_id in fold_of_model:
            raise LeakError(f"fold {k}: model_id {model_id} is already used by fold {fold_of_model[model_id]}")
        fold_of_model[model_id] = k

    for k in fold_ids:
        held = set(np.flatnonzero(folds == k).tolist())
        train = folds != k
        log = by_fold[k]
        extra_roles = sorted(set(log["indices"]) - set(ROLES))
        if extra_roles:
            raise LeakError(f"fold {k}: the log has roles the guard doesn't check: {extra_roles}")
        for role in ROLES:
            used = log["indices"].get(role)
            if used is None:
                raise LeakError(f"fold {k}: the log doesn't record the rows used for {role}")
            rows = _row_numbers(used, f"fold {k}, {role}")
            unique = set(rows)
            overlap = held & unique
            if overlap:
                raise LeakError(
                    f"fold {k}: {len(overlap)} held-out rows were used for {role} (e.g. row {min(overlap)})"
                )
            allowed = set(np.flatnonzero(train if role == ALL_ROWS_ROLE else train & eligible).tolist())
            if not allowed:
                raise LeakError(f"fold {k}: no rows are allowed for {role}, so there is nothing to check")
            if unique != allowed:
                raise LeakError(
                    f"fold {k}: the rows logged for {role} are not exactly the allowed training rows "
                    f"({len(allowed - unique)} missing, {len(unique - allowed)} extra)"
                )
            if len(rows) != len(unique):
                raise LeakError(f"fold {k}: the log for {role} lists {len(rows) - len(unique)} rows more than once")
        scored = _row_numbers(log["scored"], f"fold {k}, scored")
        if len(scored) != len(set(scored)) or set(scored) != held:
            raise LeakError(f"fold {k}: the scored rows are not exactly fold {k}'s held-out rows")

    if score_model is not None:
        score_model = np.asarray(score_model)
        if score_model.shape != folds.shape:
            raise LeakError("score_model must name one model per customer")
        expected = np.array([by_fold[int(k)]["model_id"] for k in folds])
        wrong = np.flatnonzero(score_model != expected)
        if wrong.size:
            i = int(wrong[0])
            raise LeakError(
                f"{wrong.size} scores came from another fold's model "
                f"(row {i}: came from {score_model[i]}, expected {expected[i]})"
            )


# --- freeze -----------------------------------------------------------------------------------------------------


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def record_freeze(adr: str | Path, freeze_file: str | Path) -> str:
    """Write the ADR's SHA-256 to the freeze file. Run once, as the last commit of pull request 3."""
    digest = file_sha256(adr)
    Path(freeze_file).write_text(
        "# The SHA-256 of docs/decisions/0003-evaluation-protocol.md when the owner approved it (D51).\n"
        "# `make judge` refuses to run if the ADR no longer matches. Change only with a new ADR.\n"
        f"{FREEZE_KEY}: {digest}\n"
    )
    return digest


def check_freeze(adr: str | Path, freeze_file: str | Path) -> str:
    """Return the frozen SHA-256, or refuse if the ADR is not frozen or has changed since."""
    freeze_file = Path(freeze_file)
    if not freeze_file.exists():
        raise FreezeError(f"the protocol is not frozen: {freeze_file} doesn't exist")
    recorded = (yaml.safe_load(freeze_file.read_text()) or {}).get(FREEZE_KEY)
    if not recorded:
        raise FreezeError(f"the protocol is not frozen: no {FREEZE_KEY} in {freeze_file}")
    actual = file_sha256(adr)
    if actual != recorded:
        raise FreezeError(f"{adr} has changed since it was frozen ({actual[:12]} != {recorded[:12]})")
    return recorded


# --- run once and a clean tree ------------------------------------------------------------------------------------


def _git(repo: str | Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def check_clean_tree(repo: str | Path) -> None:
    """Refuse if there are uncommitted changes or untracked files (ignored files, like data/, don't count)."""
    status = _git(repo, "status", "--porcelain")
    if status.returncode != 0:
        raise FreezeError(f"not a git repository: {repo}")
    if status.stdout.strip():
        first = status.stdout.strip().splitlines()[0]
        raise FreezeError(f"uncommitted changes in the working tree (e.g. {first!r}); commit or stash them first")


def check_not_already_judged(repo: str | Path, report: str | Path, rerun_reason: str | None = None) -> str | None:
    """Refuse a second judging run unless a reason is given (D54). Returns the reason, if any."""
    tracked = _git(repo, "ls-files", "--error-unmatch", str(Path(report).resolve())).returncode == 0
    if not tracked:
        return None
    if rerun_reason is None or not rerun_reason.strip():
        raise RerunError(
            f"{report} is already committed: the judge has run. A rerun needs --rerun-reason, "
            "and the reason goes in the decision log"
        )
    return rerun_reason.strip()


def preflight(
    repo: str | Path,
    adr: str | Path,
    freeze_file: str | Path,
    report: str | Path,
    fold_hashes: str | Path,
    df: pd.DataFrame,
    folds,
    logs: Iterable[dict],
    seed: int,
    score_model=None,
    rerun_reason: str | None = None,
) -> dict:
    """Every check, in order. Returns what the report's header records.

    df is the whole data file, in its own order; fold_hashes is configs/folds.yaml.
    """
    check_clean_tree(repo)
    frozen = check_freeze(adr, freeze_file)
    reason = check_not_already_judged(repo, report, rerun_reason)
    folds_sha256 = check_folds(folds, df, seed, fold_hashes)
    check_no_leak(folds, list(logs), seed=seed, score_model=score_model)
    commit = _git(repo, "rev-parse", "HEAD").stdout.strip()
    return {"commit": commit, "adr_0003_sha256": frozen, "folds_sha256": folds_sha256, "rerun_reason": reason}
