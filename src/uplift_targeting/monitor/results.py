"""What happened after a campaign, and whether its experiment can be trusted (Phase 9, D147).

The results file has one row for every customer in the campaign, buyers or not:

- customer_id
- sent: the email that went out, `mens` or `womens`, or empty for none
- converted: 1 if they bought within two weeks, or 0
- spend: what they spent in those two weeks, in USD

Two things can stop a reading. A file that is wrong, or a campaign that was changed after it was written, is refused
(ResultsError). A correct file can still show that the experiment broke, for example because a control customer was
emailed. Then the problems are listed, and the customers can't be read, so no lift or profit can be worked out
(BrokenExperimentError).
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from uplift_targeting.evaluate.judge_guard import file_sha256
from uplift_targeting.monitor.rules import Rules, load_rules
from uplift_targeting.serve.assign import MENS, WOMENS, check_ids
from uplift_targeting.serve.campaign import ASSIGNMENTS, RUN, TARGETING_LIST

COLUMNS = ("customer_id", "sent", "converted", "spend")
PARSER = (pd.errors.ParserError, pd.errors.ParserWarning)


class ResultsError(ValueError):
    """The results or the campaign's files are wrong, so nothing is read."""


class BrokenExperimentError(RuntimeError):
    """The files are right, but the comparison between the groups isn't fair any more."""


@dataclass(frozen=True)
class Problem:
    name: str  # also the runbook's entry
    detail: str


@dataclass(frozen=True)
class CampaignResults:
    """One campaign and what followed. `customers()` is the only way to the outcomes."""

    campaign: str
    run: dict  # run.json: the inputs and the economics
    counts: dict[str, int]
    problems: tuple[Problem, ...]
    _customers: pd.DataFrame

    def customers(self) -> pd.DataFrame:
        """One row per customer: the plan, and `sent`, `converted` and `spend`. Refused if the experiment is broken."""
        if self.problems:
            found = "; ".join(problem.detail for problem in self.problems)
            raise BrokenExperimentError(
                f"campaign {self.campaign!r} is a broken experiment: {found}. Lift and profit are not calculated"
            )
        return self._customers.copy()


# --- the results file -------------------------------------------------------------------------------------------------


def _some(ids: Iterable[str]) -> str:
    """How many customers, and the first three."""
    ids = sorted(ids)
    more = ", ..." if len(ids) > 3 else ""
    return f"{len(ids):,} customer{'s' if len(ids) != 1 else ''} ({', '.join(ids[:3])}{more})"


def read_results(path: str | Path) -> pd.DataFrame:
    """The results file, checked. Everything is read as text first, so no value is guessed or changed on the way in."""
    try:
        with warnings.catch_warnings():
            # A row with more values than the header, such as a spend of 40,50: pandas would cut it to 40 and only warn
            warnings.simplefilter("error", pd.errors.ParserWarning)
            header = pd.read_csv(path, dtype=str, keep_default_na=False, header=None, nrows=1).iloc[0].tolist()
            raw = pd.read_csv(path, dtype=str, keep_default_na=False, index_col=False)
    except (OSError, UnicodeDecodeError, pd.errors.EmptyDataError, *PARSER) as error:
        raise ResultsError(f"the results file can't be read: {error}") from error
    repeated = [name for name in COLUMNS if header.count(name) > 1]
    if repeated:  # pandas would rename the second one and read the first
        raise ResultsError(f"the results file has more than one column {', '.join(repeated)}")
    missing = [name for name in COLUMNS if name not in raw.columns]
    if missing:
        raise ResultsError(f"the results file has no column {', '.join(missing)}")
    try:
        ids = check_ids(raw["customer_id"])
    except ValueError as error:
        raise ResultsError(f"in the results file, {error}") from error

    def refuse(bad, message: str) -> None:
        if np.any(bad):
            raise ResultsError(f"{_some(raw.loc[np.asarray(bad), 'customer_id'])}: {message}")

    refuse(~raw["sent"].isin(["", MENS, WOMENS]), f"sent must be {MENS}, {WOMENS} or empty")
    refuse(~raw["converted"].isin(["0", "1"]), "converted must be 0 or 1")
    converted = (raw["converted"] == "1").to_numpy()
    spend = pd.to_numeric(raw["spend"], errors="coerce").to_numpy(dtype=float)
    refuse(~np.isfinite(spend), "spend must be a number")
    refuse(spend < 0, "spend is negative")
    refuse((spend > 0) & ~converted, "spend without a purchase")
    return pd.DataFrame({"customer_id": ids, "sent": raw["sent"], "converted": converted.astype(int), "spend": spend})


# --- the campaign -----------------------------------------------------------------------------------------------------


def load_campaign(folder: str | Path) -> tuple[pd.DataFrame, dict]:
    """The plan for every customer, and run.json. Refuses files that differ from the hashes recorded in run.json."""
    folder = Path(folder)
    absent = [name for name in (RUN, TARGETING_LIST, ASSIGNMENTS) if not (folder / name).is_file()]
    if absent:
        raise ResultsError(f"{folder} isn't a whole campaign: no {', '.join(absent)}")
    run = json.loads((folder / RUN).read_text())
    if run["campaign"] != folder.name:
        raise ResultsError(f"{folder} says that it is campaign {run['campaign']!r}")
    for name in (TARGETING_LIST, ASSIGNMENTS):
        recorded = run["files_sha256"].get(name)
        if recorded is None:
            raise ResultsError(f"{RUN} has no hash for {name}")
        if file_sha256(folder / name) != recorded:
            raise ResultsError(f"{name} in {folder} has changed since the campaign was written")
    return pd.read_parquet(folder / ASSIGNMENTS), run


# --- is it still a fair comparison? -----------------------------------------------------------------------------------


def size_p_value(control: int, total: int, share: float) -> float:
    """How often chance alone gives a control group this far from its planned share, or further."""
    return float(binomtest(control, total, share).pvalue)


def _groups(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Who is in the control group, who was on the list, and who got an email."""
    control = (frame["group"] == "control").to_numpy()
    listed = frame["email"].notna().to_numpy()
    return control, listed, (frame["sent"] != "").to_numpy()


def check_experiment(frame: pd.DataFrame, control_share: float, limit: float) -> tuple[Problem, ...]:
    """Everything that makes the comparison unfair, worst first. An empty tuple means that it can be read.

    limit: a group size with a smaller p-value than this is a problem. The control group is permanent, so a loose limit
    would raise the same false alarm every time.
    """
    control, listed, sent = _groups(frame)
    would = control & frame["would_email"].to_numpy(dtype=bool)
    problems = []
    if emailed := int((control & sent).sum()):
        problems.append(Problem("control_emailed", f"{emailed:,} of {control.sum():,} control customers were emailed"))
    if emailed := int((~control & ~listed & sent).sum()):
        problems.append(Problem("off_list_emailed", f"{emailed:,} customers who weren't on the list were emailed"))
    for name, words, part, total in (
        ("control_size", "the control group", control.sum(), len(frame)),
        ("comparison_size", "the control customers who would have been emailed", would.sum(), (would | listed).sum()),
    ):
        p = size_p_value(int(part), int(total), control_share) if total else 1.0
        if p < limit:
            detail = f"{words}: {part:,} of {total:,}, where {control_share:.0%} was planned (p = {p:.1g})"
            problems.append(Problem(name, detail))
    return tuple(problems)


def read_campaign(folder: str | Path, results: str | Path, rules: Rules | None = None) -> CampaignResults:
    """One campaign with its results: checked, matched customer by customer, and tested for a broken experiment."""
    plan, run = load_campaign(folder)
    found = read_results(results)
    planned, reported = set(plan["customer_id"]), set(found["customer_id"])
    if unknown := reported - planned:
        raise ResultsError(f"the results hold customers who are not in the campaign: {_some(unknown)}")
    if missing := planned - reported:
        raise ResultsError(f"missing from the results: {_some(missing)}. Customers who didn't buy need a row too")
    frame = plan.merge(found, on="customer_id", how="left", validate="one_to_one")

    control, listed, sent = _groups(frame)
    counts = {
        "customers": len(frame),
        "control": control.sum(),
        "emailed": listed.sum(),
        "control_would_email": (control & frame["would_email"]).sum(),
        "on_the_list_not_sent": (listed & ~sent).sum(),
        "wrong_email_sent": (listed & sent & (frame["sent"] != frame["email"]).fillna(False)).sum(),
    }
    return CampaignResults(
        campaign=run["campaign"],
        run=run,
        counts={name: int(count) for name, count in counts.items()},
        problems=check_experiment(
            frame, run["inputs"]["economics"]["control_share"], (rules or load_rules()).size_limit
        ),
        _customers=frame,
    )
