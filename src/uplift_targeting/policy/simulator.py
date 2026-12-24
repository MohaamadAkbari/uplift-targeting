"""What a budget buys: the judged policy's measured value at each budget (ADR 0005 §5, D123).

**Descriptive only.** The policy failed its test, and this can't change that. Every figure is a measured policy value
with an interval, never a sum of scores (D117, L13).

Some of these numbers are in reports/evaluation.json already. They must come out the same, which proves the set-up
before any new budget is valued.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics
from uplift_targeting.evaluate.gates import N_BOOT, SeedInputs
from uplift_targeting.evaluate.policy_value import aipw_pseudo, paired_bootstrap, propensity, uplift_policy
from uplift_targeting.models.response import outcomes

BUDGETS = tuple(percent / 100 for percent in range(5, 65, 5))
DOUBLING = (0.30, 0.60)  # "if the budget doubles"
SEED = 0
TOLERANCE = 1e-9


class SimulatorError(RuntimeError):
    """This set-up doesn't give the judge's numbers again."""


def _name(share: float) -> str:
    return f"{share:.0%}"


def _table(scores, gamma, run: SeedInputs, emailed, budgets, steps, n_boot: int) -> dict:
    uplift = {b: uplift_policy(scores, b, run.folds) for b in budgets}
    policies = {("uplift", b): policy for b, policy in uplift.items()}
    policies |= {("random", b): np.full(len(gamma), b) for b in budgets}
    pairs = [(("uplift", after), ("uplift", before)) for before, after in steps]
    values, differences = paired_bootstrap(gamma, policies, emailed, pairs, n_boot=n_boot, seed=SEED)

    def plain(interval) -> list[float]:
        return [interval.estimate, interval.low, interval.high]

    return {
        "budgets": {
            _name(b): {
                "share_emailed": float(uplift[b].mean()),
                "uplift": plain(values[("uplift", b)]),
                "random": plain(values[("random", b)]),
            }
            for b in budgets
        },
        "steps": {
            f"{_name(before)} to {_name(after)}": plain(difference)
            for (before, after), difference in zip(steps, differences.values(), strict=True)
        },
    }


def simulate(
    df: pd.DataFrame,
    run: SeedInputs,
    tau_no_discount: np.ndarray,
    econ: Economics,
    n_boot: int = N_BOOT,
    known_only: bool = False,
) -> dict:
    """Values by budget at the main discount and at none, and what each step up in budget adds.

    known_only: only the budgets that evaluation.json holds, so that they can be checked first.
    """
    emailed, y = df["emailed"].to_numpy(), outcomes(df, econ)
    e = propensity(emailed)
    steps = [*zip(BUDGETS[:-1], BUDGETS[1:], strict=True), DOUBLING]
    tables = {}
    for rate, outcome, scores, known in (
        (econ.discount_rate, "profit", run.tau, tuple(sorted({econ.budget_share, *econ.budget_sensitivity}))),
        (0.0, "profit_no_discount", tau_no_discount, (econ.budget_share,)),
    ):
        gamma = aipw_pseudo(y[outcome], emailed, e, *run.response.mu[outcome])
        budgets, moves = (known, []) if known_only else (BUDGETS, steps)
        tables[_name(rate)] = _table(scores, gamma, run, emailed, budgets, moves, n_boot)
    return tables


def check_known(simulated: Mapping, evaluation: Mapping) -> None:
    """Refuse unless every number that the judge has already given comes out the same."""
    settings = evaluation["settings"]
    main, budget = _name(settings["discount"]), _name(settings["budget"])
    blocks = {(main, budget): evaluation["main"]["profit"]["AIPW"], ("0%", budget): evaluation["no_discount"]["profit"]}
    blocks |= {(main, share): block["profit"] for share, block in evaluation["budgets"].items()}
    for (discount, share), block in blocks.items():
        row = simulated[discount]["budgets"][share]
        expected = [*block["values"]["uplift"], *block["values"]["random"], block["share_emailed"]["uplift"]]
        gap = np.abs(np.array([*row["uplift"], *row["random"], row["share_emailed"]]) - np.array(expected)).max()
        if not gap <= TOLERANCE:  # written this way so that NaN is refused too
            raise SimulatorError(f"the judge's numbers don't come out again at a {share} budget, {discount} discount")
