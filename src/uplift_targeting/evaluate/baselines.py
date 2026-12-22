"""The Phase 4 baselines: the response model, random targeting and emailing everyone, valued by the frozen protocol.

ADR 0003 §3 and §5-8; D08, D36, D77, D80. Seed 0 only. The protocol, the folds and the selection logs are checked
before any policy value is computed. No uplift learner is fitted or read here. Run with `make baselines`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics
from uplift_targeting.data.folds import check_folds, outer_folds
from uplift_targeting.evaluate.bootstrap import Interval
from uplift_targeting.evaluate.judge_guard import check_freeze, check_no_leak, load_selection_logs
from uplift_targeting.evaluate.policy_value import (
    aipw_pseudo,
    ipw_pseudo,
    paired_bootstrap,
    propensity,
    top_share_policy,
)
from uplift_targeting.evaluate.preliminary import fmt, fmt_points
from uplift_targeting.models.response import LOG_DIRECTORY, CrossFit, cross_fit, outcomes, save_logs

SEED = 0
N_BOOT = 2000
ADR = Path("docs/decisions/0003-evaluation-protocol.md")
FREEZE = Path("configs/protocol_freeze.yaml")
PRELIMINARY = Path("reports/preliminary_check.md")
KINDS = {"response": "Response model", "expected spend": "Expected-spend ranking", "random": "Random"}
EVERYONE = "everyone"


@dataclass(frozen=True)
class Valued:
    """Every baseline on one outcome with one estimator. Policies are named "<kind> <budget>", or "everyone"."""

    values: dict[str, Interval]  # against emailing no one, per eligible customer
    differences: dict[tuple[str, str], Interval]  # paired: first minus second
    share_emailed: dict[str, float]
    spread: float  # the standard deviation of the per-customer pseudo-outcome


Results = dict[tuple[str, str], Valued]  # (outcome, estimator)


def budgets(econ: Economics) -> tuple[float, ...]:
    return tuple(sorted({econ.budget_share, *econ.budget_sensitivity}))


def evaluate(df: pd.DataFrame, folds: np.ndarray, run: CrossFit, econ: Economics) -> Results:
    """Value every baseline on every outcome, with AIPW (primary, D34) and IPW beside it."""
    emailed = df["emailed"].to_numpy()
    e = propensity(emailed)
    policies = {EVERYONE: np.ones(len(df))}
    comparisons = []
    for b in budgets(econ):
        policies[f"response {b:.0%}"] = top_share_policy(run.response, b, folds)
        policies[f"expected spend {b:.0%}"] = top_share_policy(run.spend, b, folds)
        policies[f"random {b:.0%}"] = np.full(len(df), b)  # the exact expectation, not one draw
        comparisons += [(f"response {b:.0%}", f"random {b:.0%}"), (f"response {b:.0%}", EVERYONE)]
    shares = {name: float(np.mean(decisions)) for name, decisions in policies.items()}

    results: Results = {}
    for outcome, y in outcomes(df, econ).items():
        for estimator, gamma in {
            "AIPW": aipw_pseudo(y, emailed, e, *run.mu[outcome]),
            "IPW": ipw_pseudo(y, emailed, e),
        }.items():
            values, differences = paired_bootstrap(gamma, policies, emailed, comparisons, n_boot=N_BOOT, seed=SEED)
            results[(outcome, estimator)] = Valued(values, differences, shares, float(np.std(gamma)))
    return results


def run_checked(df: pd.DataFrame, econ: Economics, root: Path, log_directory: Path) -> tuple[Results, list[dict]]:
    """Fit the baselines and value them, refusing before any value if a check fails.

    The logs are read back from the files, so what is checked is what is left on disk.
    """
    check_freeze(root / ADR, root / FREEZE)
    folds = outer_folds(df, SEED)
    check_folds(folds, df, SEED)
    run = cross_fit(df, folds, SEED, econ)
    save_logs(run.logs, log_directory)
    logs = load_selection_logs(log_directory, SEED)
    check_no_leak(folds, logs, seed=SEED, score_model=run.model_id, eligible=df["emailed"].to_numpy())
    return evaluate(df, folds, run, econ), logs


# --- words (D80): strong ones only when the interval excludes zero --------------------------------------------------


def reading(difference: Interval) -> str:
    if not difference.excludes_zero():
        return "no evidence of a difference"
    return "better" if difference.estimate > 0 else "worse"


def versus_nothing(value: Interval) -> str:
    if not value.excludes_zero():
        return "no evidence that it earns or loses money"
    return "earns money" if value.estimate > 0 else "loses money"


def headline(value: Interval, against_random: Interval, budget: float) -> str:
    return (
        f"**At the {budget:.0%} budget, the response model's incremental profit is {fmt(value)} USD per customer: "
        f"{versus_nothing(value)}. Against random targeting at the same budget: {fmt(against_random)}, "
        f"{reading(against_random)}.**"
    )


# --- the report -----------------------------------------------------------------------------------------------------


def per_email_rows(preliminary: str) -> list[str]:
    """The men's and women's rows of the preliminary check's uplift table, as they stand there (D77)."""
    _, found, section = preliminary.partition("## Uplift against no email")
    rows = [line for line in section.split("\n## ")[0].splitlines() if line.startswith(("| Mens", "| Womens"))]
    if not found or len(rows) != 2:
        raise ValueError(f"{PRELIMINARY} has no uplift table with one row per email: run `make preliminary`")
    return rows


def _bold_if(condition: bool, text: str) -> str:
    return f"**{text}**" if condition else text


def _value_table(result: Valued, econ: Economics, show) -> list[str]:
    lines = ["| Policy | Emailed | Value |", "| --- | ---: | ---: |"]
    for kind, label in KINDS.items():
        for b in budgets(econ):
            name = f"{kind} {b:.0%}"
            main_row = kind == "response" and b == econ.budget_share
            cells = (label, f"{result.share_emailed[name]:.0%}", show(result.values[name]))
            lines.append("| " + " | ".join(_bold_if(main_row, cell) for cell in cells) + " |")
    lines.append(f"| Email everyone | {result.share_emailed[EVERYONE]:.0%} | {show(result.values[EVERYONE])} |")
    return lines


def _difference_table(result: Valued, econ: Economics, show) -> list[str]:
    lines = [
        "| Budget | Response − random | Reading | Response − email everyone | Reading |",
        "| ---: | ---: | --- | ---: | --- |",
    ]
    for b in budgets(econ):
        name = f"response {b:.0%}"
        random, everyone = result.differences[(name, f"random {b:.0%}")], result.differences[(name, EVERYONE)]
        cells = (f"{b:.0%}", show(random), reading(random), show(everyone), reading(everyone))
        lines.append("| " + " | ".join(_bold_if(b == econ.budget_share, cell) for cell in cells) + " |")
    return lines


def build_report(results: Results, logs: Sequence[dict], preliminary: str, econ: Economics) -> str:
    main_budget = econ.budget_share
    profit = results[("profit", "AIPW")]
    response = f"response {main_budget:.0%}"
    titles = {
        "profit": (f"Profit, {econ.discount_rate:.0%} discount (the main case)", "USD per customer", fmt),
        "conversion": ("Conversions", "percentage points", fmt_points),
        "profit_no_discount": ("Profit, no discount", "USD per customer", fmt),
    }
    lines = [
        "# Baselines (Phase 4)",
        "",
        headline(profit.values[response], profit.differences[(response, f"random {main_budget:.0%}")], main_budget),
        "",
        "*Generated by `make baselines` (`scripts/baselines.py`), after the protocol freeze, the folds and the leak",
        "guard had been checked. No uplift model is fitted here, and the project's verdict is not judged here.*",
        "",
        "- **Value** is incremental: against emailing no one, per eligible customer, over the two-week window.",
        f"- **Method:** cross-fitted on 5 folds, seed {SEED}, all 64,000 customers; AIPW unless stated; budgets applied"
        " within each fold (ADR 0003).",
        f"- **Intervals:** 95%, from a paired bootstrap of {N_BOOT:,} resamples. They don't cover the variation from"
        " refitting the models.",
        '- **Words:** "better", "worse", "earns" and "loses" are used only when the interval excludes zero (D80).',
        f"- **The {main_budget:.0%} budget is the main setting** (D06). The others are sensitivities. With this many"
        " comparisons, a few intervals will exclude zero by chance.",
        "",
    ]
    for outcome, (title, unit, show) in titles.items():
        result = results[(outcome, "AIPW")]
        lines += [f"## {title}", "", f"In {unit}.", "", *_value_table(result, econ, show), ""]
        lines += [*_difference_table(result, econ, show), ""]
        if outcome == "conversion":
            lines += [
                "Emailing everyone sends more emails, and an email adds conversions on average, so a smaller policy is"
                " expected to win fewer. The fair test of the ranking is random targeting at the same budget.",
                "",
            ]

    lines += [
        "## AIPW and IPW side by side",
        "",
        f"At the {main_budget:.0%} budget. Both are unbiased here; AIPW is the primary one (D34, D78). The spread is"
        " the standard deviation of the per-customer pseudo-outcome: a lower one means a narrower interval.",
        "",
        "| Outcome | Estimator | Response model | Random | Email everyone | Spread |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for outcome, (title, _, show) in titles.items():
        for estimator in ("AIPW", "IPW"):
            result = results[(outcome, estimator)]
            cells = [show(result.values[name]) for name in (response, f"random {main_budget:.0%}", EVERYONE)]
            scale = 100 if outcome == "conversion" else 1
            lines.append(f"| {title} | {estimator} | {' | '.join(cells)} | {scale * result.spread:.3f} |")

    lines += [
        "",
        "## How the response model was chosen",
        "",
        "In each fold, six settings were compared by log-loss on emailed customers, over 3 inner folds. The simplest"
        " one within one standard error of the best is chosen. A constant prediction gives everyone the average"
        " purchase rate; lower is better.",
        "",
        "| Fold | Chosen | Best mean | Log-loss, chosen | Log-loss, constant |",
        "| ---: | --- | --- | ---: | ---: |",
    ]
    for log in logs:
        chosen, constant = np.mean(log["inner_scores"][log["choice"]]), np.mean(log["constant_scores"])
        lines.append(f"| {log['outer_fold']} | {log['choice']} | {log['best']} | {chosen:.5f} | {constant:.5f} |")

    lines += [
        "",
        "## Each email sent to everyone",
        "",
        "Quoted from the [preliminary check](preliminary_check.md): differences in means, not AIPW.",
        "",
        "| Email | Conversion uplift (points) | Spend uplift | Profit uplift, "
        f"{econ.discount_rate:.0%} discount | Profit uplift, no discount |",
        "| --- | ---: | ---: | ---: | ---: |",
        *per_email_rows(preliminary),
        "",
    ]
    return "\n".join(lines)


def main(data_path: Path, out_path: Path, econ: Economics, root: Path) -> None:
    from uplift_targeting.data.checks import check_contract
    from uplift_targeting.data.hillstrom import load, verify

    df = load(verify(data_path))
    check_contract(df)
    results, logs = run_checked(df, econ, root, root / LOG_DIRECTORY)
    report = build_report(results, logs, (root / PRELIMINARY).read_text(), econ)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report)
    print(f"wrote {out_path}")
