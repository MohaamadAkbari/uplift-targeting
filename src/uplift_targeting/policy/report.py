"""reports/decision_policy.md, from the saved numbers of the decision layer's run (ADR 0005; D116, D117, D124, D125).

Every analysis here is descriptive, on data that has already been judged on. So the words are the same whatever the
numbers are: values and intervals, and no verdict.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.policy.run import REPORT, RESULTS

COMPARISONS = {
    "same_random": "**Choice − same customers, random email**",
    "same_mens": "Choice − same customers, all men's",
    "same_womens": "Choice − same customers, all women's",
    "random_random": "Choice − random customers, random email",
    "judged_random": "Choice − the judged policy, random email",
}
POLICIES = {
    "choice": "**Choice:** each customer's higher-scoring email",
    "same_random": "Same customers, random email",
    "same_mens": "Same customers, all men's",
    "same_womens": "Same customers, all women's",
    "random_random": "Random customers, random email",
    "judged_random": "The judged policy, random email",
}


class ReportError(RuntimeError):
    """There is no decision run to report."""


def _usd(interval: Sequence[float]) -> str:
    estimate, low, high = interval
    return f"{estimate:+.4f} [{low:+.4f}, {high:+.4f}]"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """The first column holds text and the others numbers."""
    ruler = ["---", *["---:"] * (len(header) - 1)]
    return [f"| {' | '.join(row)} |" for row in (header, ruler, *rows)]


def _p_value(p: float) -> str:
    """Banded above 0.10, where it moves between library versions and decides nothing (D73)."""
    return "p > 0.10" if p > 0.10 else f"p = {p:.3f}"


def _opening(results: Mapping, econ: Economics) -> list[str]:
    run, settings = results["run"], results["settings"]
    lines = [
        "**The uplift policy failed its test ([evaluation](evaluation.md)). This report shows how decisions would be"
        " made, not that they pay.**",
        "",
        "# The decision layer: budgets, and which email to send (Phase 7)",
        "",
        "*Built by `make policy-report` from [decision_policy.json](decision_policy.json), which `make policy` wrote"
        f" once at commit `{run['commit'][:7]}`. The rules are in [ADR 0005](../docs/decisions/0005-decision-layer.md)"
        f" (SHA-256 `{run['adr_0005_sha256'][:8]}…`), written before anything new here was seen. The"
        " values at budgets of 10, 20, 30 and 50% with the discount, and at 30% without it, are the judge's own.*",
        "",
    ]
    if run["rerun_reason"]:
        lines += [f"**This is a rerun. The reason: {run['rerun_reason']}**", ""]
    return [
        *lines,
        f"- **Everything here is descriptive.** The {settings['customers']:,} customers have already been judged on, so"
        " nothing in this report can confirm that a policy pays, or change the verdict.",
        "- **Values** are measured in the trial: USD of profit per customer over two weeks, against emailing no one,"
        f" with 95% intervals from {settings['resamples']:,} resamples. They are never sums of scores"
        " ([L13](../docs/limitations.md)).",
        "- **Many numbers are compared,** so some intervals exclude zero by chance.",
        f"- **Economics:** a {econ.margin_rate:.0%} margin, ${econ.cost_per_contact:.2f} per email and a"
        f" {econ.discount_rate:.0%} discount for emailed buyers. These values are illustrative (D03).",
        "",
    ]


def _simulator(results: Mapping) -> list[str]:
    settings = results["settings"]
    names = {f"{settings['discount']:.0%}": f"{settings['discount']:.0%} discount", "0%": "no discount"}
    tables = results["simulator"]
    lines = [
        "## What a budget buys",
        "",
        "The judged policy at each budget. It emails only customers whose score is above zero (D07), so it can stop"
        " before the budget is spent. **Emailed** is the share it really emails. Random targeting always spends the"
        " whole budget.",
        "",
    ]
    rows = []
    for budget in tables[f"{settings['discount']:.0%}"]["budgets"]:
        row = [budget]
        for discount in names:
            cells = tables[discount]["budgets"][budget]
            row += [f"{cells['share_emailed']:.1%}", _usd(cells["uplift"]), _usd(cells["random"])]
        rows.append(row)
    header = ["Budget"]
    for name in names.values():
        header += [f"Emailed, {name}", f"Uplift policy, {name}", f"Random, {name}"]
    lines += [*_table(header, rows), ""]

    lines += ["**If the budget doubles, from 30% to 60%:**", ""]
    for discount, name in names.items():
        budgets = tables[discount]["budgets"]
        before, after = budgets["30%"]["share_emailed"], budgets["60%"]["share_emailed"]
        lines.append(
            f"- With {'a ' if discount != '0%' else ''}{name}, the share emailed goes from {before:.1%} to {after:.1%},"
            f" and the value changes by {_usd(tables[discount]['steps']['30% to 60%'])}."
        )
    steps = [step for step in next(iter(tables.values()))["steps"] if step != "30% to 60%"]
    rows = [[step, *(_usd(tables[discount]["steps"][step]) for discount in names)] for step in steps]
    return [
        *lines,
        "",
        "What each extra 5% of budget adds:",
        "",
        *_table(["Budget", *(name.capitalize() for name in names.values())], rows),
        "",
        "Without the discount, each fold's learner was refitted on that profit, with no new selection (D43). Fold 4's"
        " scores are changes in the purchase rate, so there the guardrail checks purchases and not profit (D92).",
        "",
    ]


def _choice(results: Mapping) -> list[str]:
    data, budget = results["per_email"], results["settings"]["budget"]
    lines = [
        "## Which email to send",
        "",
        "Two models score each customer: men's email against none, and women's email against none. The learner was"
        " fixed in advance, with no selection (D120).",
        "",
        f"**Before anything was valued,** a model tried to tell the men's group from the women's by their features. Its"
        f" AUC is {data['auc']:.3f}, against {data['shuffles']} shuffles: {_p_value(data['p_value'])}. The limit is"
        " 0.01.",
        "",
    ]
    if not data["valued"]:
        return [*lines, "The groups differ, so nothing about the choice of email was valued (ADR 0005 §4).", ""]
    return [
        *lines,
        f"At the {budget:.0%} budget, *choice* emails {data['share_emailed']:.1%} of customers, and"
        f" {data['share_mens']:.1%}"
        " of them get the men's email.",
        "",
        *_table(
            ["Policy", "AIPW", "IPW"],
            [[label, *(_usd(data[e]["values"][key]) for e in ("AIPW", "IPW"))] for key, label in POLICIES.items()],
        ),
        "",
        "The first comparison is the main one: the same customers are emailed, and only the choice of email differs"
        " (D121).",
        "",
        *_table(
            ["Comparison", "AIPW", "IPW"],
            [
                [label, *(_usd(data[e]["differences"][key]) for e in ("AIPW", "IPW"))]
                for key, label in COMPARISONS.items()
            ],
        ),
        "",
        "\"All men's\" is the simplest rival, but it was picked after seeing that the men's email did well on average"
        " ([preliminary check](preliminary_check.md)). A random email means either one, 50/50.",
        "",
    ]


def _optimiser(results: Mapping) -> list[str]:
    data = results["optimiser"]
    if data is None:
        return []
    free, limited = data["no_limits"], data["with_limits"]

    def share(total: float) -> str:
        return f"{total / free['ranking']:.1%}"

    return [
        "## The optimiser",
        "",
        f"This plans {data['emails']:,} emails for {data['customers']:,} customers from the scores alone. No outcome is"
        " used, and no customer list is kept (D126). Totals are shares of the highest total score that ranking reaches"
        " without limits.",
        "",
        *_table(
            ["Method", "No limit per email", f"At most {data['limit_per_email']:,} of each"],
            [
                ["Ranking (greedy when there are limits)", share(free["ranking"]), share(limited["greedy"])],
                ["Linear program", share(free["solver"]), share(limited["solver"])],
            ],
        ),
        "",
        "- **Without limits,** ranking is exact, because every email costs the same.",
        f"- **With limits,** the plan gives up {1 - limited['solver'] / free['ranking']:.1%} of the total score. The"
        f" greedy rule misses another {(limited['solver'] - limited['greedy']) / free['ranking']:.1%} that the linear"
        " program finds.",
        "- With equal scores, several plans can reach the same total. That is why a plan with limits is never valued on"
        " outcomes (D122).",
        "",
    ]


def build_report(results: Mapping, econ: Economics) -> str:
    return "\n".join([*_opening(results, econ), *_simulator(results), *_choice(results), *_optimiser(results)])


def main(root: Path) -> None:
    root = Path(root)
    path = root / RESULTS
    if not path.exists():
        raise ReportError(f"{RESULTS} doesn't exist: only `make policy` writes it")
    results = json.loads(path.read_text())
    if results["kind"] != "official":
        raise ReportError(f"{RESULTS} holds a {results['kind']}, not the official run")
    (root / REPORT).write_text(build_report(results, load_economics()))
    print(f"wrote {REPORT}")
