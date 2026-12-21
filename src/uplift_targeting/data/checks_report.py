"""Phase 2 report: reports/data_checks.md, from the checks in `data/checks.py`. Run with `make eda`.

It shows features by arm and the pooled spend of all buyers, and never an outcome by feature or by arm (D26). Outcome
rates by arm are in reports/preliminary_check.md. Numbers are rounded so the file is byte-identical across machines.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from uplift_targeting.data import checks
from uplift_targeting.data.checks import (
    AUC_STOP,
    CONTRASTS,
    N_PERMUTATIONS,
    P_MIN,
    SEED,
    SMD_STOP,
    Randomisation,
)
from uplift_targeting.data.hillstrom import N_ROWS, SHA256
from uplift_targeting.features.build import FEATURES, build_features


def fmt_p(p: float) -> str:
    if p != p:  # NaN
        return "n/a"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def fmt_shuffle_p(p: float) -> str:
    """Above 0.10 the exact value moves with the scikit-learn version (0.368 on 1.10, 0.348 on 1.5 for this file),
    because the shuffled models change a little. Below it, where the verdict could turn, the value is shown."""
    return "> 0.10" if p >= 0.10 else fmt_p(p)


def fmt_result(ok: bool) -> str:
    return "pass" if ok else "**FAIL**"


def fmt_difference(x: float) -> str:
    text = f"{x:+.3f}"
    return "0.000" if text in ("+0.000", "-0.000") else text  # a rounded zero has no sign


def title(result: Randomisation) -> str:
    """The first line of the report is the verdict."""
    if result.passed:
        return "# Data checks: the randomisation holds"
    return "# Data checks: STOP, the randomisation gate fails"


def randomisation_section(result: Randomisation) -> list[str]:
    sizes, propensity = result.sizes, result.propensity
    counts = " / ".join(f"{n:,}" for n in sizes.counts.values())
    lines = [
        "## Randomisation",
        "",
        f"The gate is four tests, each needing p ≥ {P_MIN} (D60, D69). A high p-value means the arms look like a fair "
        "random split.",
        "",
        "| Gate | Result | p-value | |",
        "| --- | --- | ---: | --- |",
        f"| Arm sizes against equal thirds (chi-squared) | {counts} | {fmt_p(sizes.test.p_value)} "
        f"| {fmt_result(sizes.test.passed)} |",
    ]
    for contrast, test in result.balance.tests.items():
        lines.append(
            f"| All features together, {contrast} (F-test) | F = {test.statistic:.3f} | {fmt_p(test.p_value)} "
            f"| {fmt_result(test.passed)} |"
        )
    lines += [
        f"| Can a model tell who was emailed? (shuffle test) | AUC = {propensity.auc:.3f} "
        f"| {fmt_shuffle_p(propensity.p_value)} | {fmt_result(propensity.passed)} |",
        "",
        "The F-tests compare averages. The shuffle test also sees faults that leave the averages alone, such as "
        "too many customers at both extremes.",
        "",
    ]
    interval = propensity.null_interval()
    if interval is not None:
        lines += [
            f"With the email assignment shuffled {propensity.null.size} times (seed {SEED}), 95% of AUCs fall between "
            f"{interval[0]:.3f} and {interval[1]:.3f}. The p-value is how often a shuffle scores at least as high as "
            'the real assignment. Above 0.10 it is shown as "> 0.10", because its exact value shifts a '
            "little between scikit-learn versions.",
            "",
        ]
    worst = max(result.balance.largest(contrast) for contrast in CONTRASTS)
    lines += [
        f"Two wider limits also stop the project: an AUC above {AUC_STOP:.2f}, or a standardised difference above "
        f"{SMD_STOP:.2f}. The largest difference here is {worst:.3f}.",
        "",
    ]
    return lines


def balance_section(differences: pd.DataFrame) -> list[str]:
    lines = [
        "## Balance by feature",
        "",
        "Standardised mean differences: the gap between two groups' means, in standard deviations.",
        "",
        "| Feature | " + " | ".join(CONTRASTS) + " |",
        "| --- |" + " ---: |" * len(CONTRASTS),
    ]
    for feature, row in differences.iterrows():
        cells = " | ".join(fmt_difference(row[contrast]) for contrast in CONTRASTS)
        lines.append(f"| `{feature}` | {cells} |")
    largest = " | ".join(f"**{differences[contrast].abs().max():.3f}**" for contrast in CONTRASTS)
    return [*lines, f"| **Largest, ignoring sign** | {largest} |", ""]


def spend_section(p: checks.SpendProfile, n: int) -> list[str]:
    return [
        "## Spend among buyers",
        "",
        "All arms pooled. Outcome rates by arm are in the [preliminary check](preliminary_check.md).",
        "",
        "| | |",
        "| --- | ---: |",
        f"| Buyers | {p.buyers:,} of {n:,} ({p.buyers / n:.2%}) |",
        f"| Median spend | ${p.median:.2f} |",
        f"| 90th percentile | ${p.p90:.2f} |",
        f"| 95th percentile | ${p.p95:.2f} |",
        f"| 99th percentile | ${p.p99:.2f} |",
        f"| Maximum | ${p.maximum:.2f} ({p.at_maximum} buyers) |",
        f"| Share of all spend held by the top 1% of buyers ({p.top_buyers}) | {p.top_share:.1%} |",
        "",
        f"**The ADR 0004 cap, ${p.cap:.2f}**, changes {p.capped} buyers and removes {p.removed_share:.1%} of spend "
        "([ADR 0004](../docs/decisions/0004-capped-spend-sensitivity.md)). Its effect by arm is not shown, because "
        "that would hint at the capped result before the judging run.",
        "",
    ]


def duplicates_section(d: checks.Duplicates, n: int) -> list[str]:
    return [
        "## Customers with identical features",
        "",
        f"The file has no customer ID. {d.sharing:,} of {n:,} customers share all {len(FEATURES)} features with "
        f"someone else, and {d.sharing_at_minimum:,} of them are at the minimum past-year spend of "
        f"${d.minimum_history:.2f}. Every row is kept: the protocol is frozen on the whole file.",
        "",
    ]


def build_report(
    df: pd.DataFrame, n_rows: int = N_ROWS, n_permutations: int = N_PERMUTATIONS
) -> tuple[str, Randomisation]:
    """The report and the gate's result. Raises ContractError before computing anything if the data is wrong."""
    checks.check_contract(df, n_rows)
    X = build_features(df)
    result = checks.check_randomisation(X, df["arm"], n_permutations)
    if result.passed:
        verdict = [
            f"All four tests pass: on the {len(FEATURES)} features, the three arms look like a fair random split. The "
            "checks can't see a difference in anything the file doesn't record."
        ]
    else:
        verdict = ["**Do not continue to Phase 4.** Problems found:", "", *(f"- {p}" for p in result.problems)]
    lines = [
        title(result),
        "",
        *verdict,
        "",
        "*Generated by `make eda` (`scripts/data_checks.py`). No outcome is shown by feature or by arm (D26).*",
        "",
        "## Data rules",
        "",
        f"The file is the recorded release (SHA-256 `{SHA256[:12]}…`, D15) and meets every rule in "
        f"`check_contract`: {n_rows:,} rows, no missing values, every value in its expected range, spend above 0 "
        "exactly when the customer bought, and every buyer visited.",
        "",
        *randomisation_section(result),
        *balance_section(result.balance.differences),
        *spend_section(checks.spend_profile(df["spend"]), len(df)),
        *duplicates_section(checks.duplicates(X), len(df)),
    ]
    return "\n".join(lines), result


def main(data_path: Path, out_path: Path) -> int:
    """Write the report. Returns 1 if the gate fails, so `make eda` fails too; the report is written either way."""
    from uplift_targeting.data.hillstrom import load, verify

    print(f"running the data checks; the {N_PERMUTATIONS} shuffles take a few minutes")
    report, result = build_report(load(verify(data_path)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"wrote {out_path}")
    for problem in result.problems:
        print(f"STOP: {problem}")
    return 0 if result.passed else 1
