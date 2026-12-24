"""The decision layer's one run (ADR 0005, D124): the budget simulator, the choice of email and the optimiser.

**Descriptive only.** It checks the same things as the judge, and then that the judge's own numbers come out again. Only
then is anything new valued. It saves its numbers in reports/decision_policy.json and prints none; `make policy-report`
builds the report from that file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.checks import N_PERMUTATIONS
from uplift_targeting.data.folds import check_folds
from uplift_targeting.evaluate import judge
from uplift_targeting.evaluate.gates import N_BOOT, VERDICT_SEED, SeedInputs
from uplift_targeting.evaluate.judge import (
    JudgeError,
    attempts_so_far,
    check_first_run,
    check_versions,
    load_official_scores,
    write_json,
)
from uplift_targeting.evaluate.judge_fits import NO_DISCOUNT_LOGS, fit_no_discount, fit_response
from uplift_targeting.evaluate.judge_guard import check_clean_tree, check_freeze, check_no_leak, load_selection_logs
from uplift_targeting.evaluate.policy_value import budget_count
from uplift_targeting.models.nested import save_logs
from uplift_targeting.models.official import ADR, FOLD_HASHES, FREEZE, check_package, head, load_data
from uplift_targeting.models.response import LOG_DIRECTORY as RESPONSE_LOGS
from uplift_targeting.policy.optimise import greedy_with_limits, rank_policy, solve, total_score
from uplift_targeting.policy.per_email import emails_look_alike, fit_per_email, value_per_email
from uplift_targeting.policy.simulator import check_known, simulate

ADR_0005 = Path("docs/decisions/0005-decision-layer.md")
RESULTS = Path("reports/decision_policy.json")
REPORT = Path("reports/decision_policy.md")
STARTED = Path("outputs/policy/run.json")
COPY = Path("outputs/policy/decision_policy.json")


class DecisionInputs(NamedTuple):
    df: pd.DataFrame
    econ: Economics
    run: SeedInputs  # the judged policy: seed 0's folds and scores, and the outcome models
    tau_no_discount: np.ndarray


def _optimiser(scores: np.ndarray, econ: Economics) -> dict:
    """Ranking against the solver, on the scores alone: no outcome is involved, and no list is kept (D122, D126)."""
    emails = budget_count(econ.budget_share, len(scores))
    limits = (emails // 2, emails // 2)
    ranked = total_score(scores, rank_policy(scores, econ.budget_share))
    with_limits = {
        "solver": total_score(scores, solve(scores, emails, limits)),
        "greedy": total_score(scores, greedy_with_limits(scores, emails, limits)),
    }
    return {
        "customers": len(scores),
        "emails": emails,
        "limit_per_email": limits[0],
        "no_limits": {"ranking": ranked, "solver": total_score(scores, solve(scores, emails))},
        "with_limits": with_limits,
    }


def measure_decisions(
    inputs: DecisionInputs,
    *,
    evaluation: Mapping | None = None,
    n_boot: int = N_BOOT,
    n_permutations: int = N_PERMUTATIONS,
) -> dict:
    """Every number of the decision report.

    evaluation: the judge's numbers. They are reproduced and compared before anything new is valued.
        A rehearsal has none.
    """
    df, econ, run = inputs.df, inputs.econ, inputs.run
    if evaluation is not None:
        known = simulate(df, run, inputs.tau_no_discount, econ, n_boot=n_boot, known_only=True)
        check_known(known, evaluation)
        print("The judge's numbers come out again", flush=True)

    alike = emails_look_alike(df, n_permutations)
    per_email = {"valued": alike.passed, "auc": alike.auc, "p_value": alike.p_value, "shuffles": n_permutations}
    optimiser = None
    if alike.passed:
        fitted = fit_per_email(df, run.folds, econ)
        per_email |= value_per_email(df, run.folds, fitted, run.tau, econ, n_boot=n_boot)
        optimiser = _optimiser(fitted.scores, econ)
    print("The choice of email is done", flush=True)

    simulated = simulate(df, run, inputs.tau_no_discount, econ, n_boot=n_boot)
    if evaluation is not None:
        check_known(simulated, evaluation)
    return {
        "settings": {
            "customers": len(df),
            "budget": econ.budget_share,
            "discount": econ.discount_rate,
            "resamples": n_boot,
        },
        "simulator": simulated,
        "per_email": per_email,
        "optimiser": optimiser,
    }


def run_policy(
    root: Path,
    *,
    rerun_reason: str | None = None,
    load_data: Callable[[Path], pd.DataFrame] = load_data,
    n_boot: int = N_BOOT,
    n_permutations: int = N_PERMUTATIONS,
) -> None:
    """Check everything, compute the numbers once, and save them."""
    root = Path(root)
    check_clean_tree(root)
    check_package(root)
    this_run = {"commit": head(root), "versions": check_versions(root)}
    check_freeze(root / ADR, root / FREEZE)
    adr = hashlib.sha256((root / ADR_0005).read_bytes()).hexdigest()
    evaluation = json.loads((root / judge.RESULTS).read_text())
    if evaluation["kind"] != "official":
        raise JudgeError(f"{judge.RESULTS} doesn't hold the judging run")
    reason = check_first_run(root, this_run, rerun_reason, STARTED, (RESULTS, REPORT))

    df, econ = load_data(root), load_economics()
    scored = load_official_scores(root)[VERDICT_SEED]
    check_folds(scored.folds, df, VERDICT_SEED, root / FOLD_HASHES)
    print("The code, data, folds, official scores and logs are the recorded ones", flush=True)

    attempts = [*attempts_so_far(root, STARTED), {**this_run, "rerun_reason": reason, "finished": False}]
    write_json(root / STARTED, attempts)

    response = fit_response(df, scored.folds, VERDICT_SEED, econ, root / RESPONSE_LOGS)
    no_discount = fit_no_discount(df, scored.folds, scored.logs, response.logs, econ)
    save_logs(no_discount.logs, root / NO_DISCOUNT_LOGS)
    saved = load_selection_logs(root / NO_DISCOUNT_LOGS, VERDICT_SEED)
    check_no_leak(scored.folds, saved, seed=VERDICT_SEED, score_model=no_discount.model_id)

    inputs = DecisionInputs(df, econ, SeedInputs(scored.folds, scored.tau, response), no_discount.tau)
    numbers = measure_decisions(inputs, evaluation=evaluation, n_boot=n_boot, n_permutations=n_permutations)

    check_clean_tree(root)
    if head(root) != this_run["commit"]:
        raise JudgeError("the commit changed during the run, so its numbers were not saved")
    attempts[-1]["finished"] = True
    record = {**this_run, "adr_0005_sha256": adr, "rerun_reason": reason, "attempts": attempts}
    write_json(root / COPY, {"kind": "official", "run": record, **numbers})
    write_json(root / STARTED, attempts)
    shutil.copyfile(root / COPY, root / RESULTS)
    print(f"Done. The numbers are in {RESULTS}. Now run `make policy-report`, and commit everything it writes")


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    parser = argparse.ArgumentParser(description="The decision layer's one run (ADR 0005, D124).")
    parser.add_argument("--rerun-reason", help="why it must run again; it is written into the report")
    options = parser.parse_args(arguments)
    run_policy(root, rerun_reason=options.rerun_reason)
