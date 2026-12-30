"""reports/monitoring.md, from the saved numbers of the scenarios' one run (Phase 9 brief, step 5).

The words are fixed and only the numbers come from the run, so a scenario that missed its alert is shown as a miss.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.monitor import drift
from uplift_targeting.monitor.rehearsal import CAMPAIGNS, CHANGE, REFERENCE
from uplift_targeting.monitor.rules import Rules, load_rules
from uplift_targeting.monitor.scenarios import BROKEN, DRIFT_ALERT, LIFT_ALERT, REPORT, RESULTS, SCENARIOS, SEND_ALERT

FIRST_LINE = (
    "**Every outcome here is invented. This tests the monitors, not the policy, which failed its test.**"
    " ([Evaluation](evaluation.md))"
)
AVERAGE_BASKET = 116.36  # what a buyer spends on average (D16); the scenarios draw from the same amounts


class ReportError(RuntimeError):
    """There is no run to report."""


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [f"| {' | '.join(row)} |" for row in (header, ["---"] * len(header), *rows)]


def _points(interval: Mapping) -> str:
    return "{:+.2f} [{:+.2f}, {:+.2f}]".format(*(100 * interval[key] for key in ("estimate", "low", "high")))


def _usd(interval: Mapping) -> str:
    return "{:+.3f} [{:+.3f}, {:+.3f}]".format(*(interval[key] for key in ("estimate", "low", "high")))


def _highest(drifted: Mapping) -> str:
    name = max(drifted["psi"], key=drifted["psi"].get)
    return f"{drifted['psi'][name]:.2f}" + ("" if drifted["status"] == drift.OK else f" ({name})")


def _first(readings: Sequence[Mapping], alert: str) -> int | None:
    return next((reading["number"] for reading in readings if alert in reading["alerts"]), None)


def _happened(readings: Sequence[Mapping]) -> str:
    """What the monitor said, whatever was expected."""
    found = []
    for kind, words in (
        (BROKEN, "Broken-experiment alert"),
        (SEND_ALERT, "Send alert"),
        (LIFT_ALERT, "Lift alert"),
        (DRIFT_ALERT, "Drift alert"),
    ):
        numbers = [str(reading["number"]) for reading in readings if kind in reading["alerts"]]
        if numbers:
            found.append(f"{words} at campaign{'s' if len(numbers) > 1 else ''} {', '.join(numbers)}")
    looked = [reading for reading in readings if reading["drift"]["status"] == drift.LOOK]
    if looked:
        features = [name for name, status in looked[0]["drift"]["statuses"].items() if status == drift.LOOK]
        numbers = ", ".join(str(reading["number"]) for reading in looked)
        found.append(f"Look on {' and '.join(features)} at campaigns {numbers}")
    return "; ".join(found) or "No alert"


def true_profit(rates: Mapping, econ: Economics) -> float:
    """What the invented email really earns per customer on the list, before anything is changed."""
    with_email = (
        (econ.margin_rate - econ.discount_rate) * AVERAGE_BASKET * (rates["without_email"] + rates["email_adds"])
    )
    return with_email - econ.cost_per_contact - econ.margin_rate * AVERAGE_BASKET * rates["without_email"]


def _delay(readings: Sequence[Mapping]) -> str:
    first = _first(readings, LIFT_ALERT)
    if first is None:
        return (
            f"- **S1: the alert never came** in the {CAMPAIGNS - CHANGE + 1} campaigns after the email stopped working."
        )
    late = first - CHANGE
    before = f'The {late} before it still read "ok".' if late else "It was the first one."
    return (
        f"- **S1: the alert came at campaign {first},** the {late + 1}{_suffix(late + 1)} with a dead email. {before}"
    )


def _suffix(n: int) -> str:
    return {1: "st", 2: "nd", 3: "rd"}.get(n, "th")


def build_report(saved: Mapping, econ: Economics, rules: Rules) -> str:
    run, scenarios, rates = saved["run"], saved["scenarios"], saved["rates"]
    met = sum(found["as_expected"] for found in scenarios.values())
    earns = true_profit(rates, econ)
    lines = [
        FIRST_LINE,
        "",
        "# Monitoring: would we notice? (Phase 9)",
        "",
        "*Built by `make monitor-report` from [monitoring.json](monitoring.json), which `make monitor-scenarios` "
        f"wrote once, at commit `{run['commit'][:7]}`. The rules, limits and seeds were fixed before that run (D151). "
        "What to do about an alert is in the [runbook](../docs/runbook.md).*",
        "",
        f"**{met} of {len(scenarios)} scenarios went as expected.**",
        "",
    ]
    if run["rerun_reason"]:
        lines += [f"**This is a rerun.** The reason given: {run['rerun_reason']}", ""]
    lines += ["## The four scenarios", ""]
    lines += [
        f"Each one is {CAMPAIGNS} campaigns of 64,000 customers, sent by the real batch job and read by `make "
        f"monitor`. Whatever changes, changes from campaign {CHANGE} on.",
        "",
    ]
    lines += _table(
        ["Scenario", f"From campaign {CHANGE}", "Expected", "What happened", "Result"],
        [
            [
                f"**{name} {SCENARIOS[name].title}**",
                SCENARIOS[name].change,
                SCENARIOS[name].expected,
                _happened(found["readings"]),
                "As expected" if found["as_expected"] else "**Miss**",
            ]
            for name, found in scenarios.items()
        ],
    )
    lines += ["", "**What to take from it**", ""]
    lines += [
        _delay(scenarios["S1"]["readings"]),
        f'- **"Ok" doesn\'t mean that the email pays.** The invented email adds purchases, and still '
        f"{'loses' if earns < 0 else 'earns'} about ${abs(earns):.2f} per customer on the list, because of "
        "its cost and its discount. The lift alert only asks whether the email changes anything.",
        "- **One path per scenario proves little.** How often the rules are right is in the next table.",
        "",
        "## How often the lift alert is right",
        "",
        f"From {rules.rehearsal_draws:,} draws of {CAMPAIGNS} campaigns (`make monitor-rehearsal`). "
        "The run starts only if these match the values set beforehand.",
        "",
    ]
    lines += _table(
        ["Situation", "Found", "Set beforehand"],
        [
            [name, f"{saved['rehearsal'][name]:.1f}%", f"{expected}% ± {tolerance}"]
            for name, (expected, tolerance) in REFERENCE.items()
        ],
    )
    lines += [
        "",
        "- **A dead email is found, but slowly.** A halved effect is missed more often than not.",
        "- These figures assume that a customer's purchases in one campaign say nothing about the next one. "
        "Real customers have habits ([L16](../docs/limitations.md)).",
        "",
        "## Every reading",
        "",
        "Purchases are in percentage points, with 95% intervals: customers on the list minus control customers who "
        "would have been on it. Profit is in USD per customer on the list, over all campaigns so far, and never raises "
        "an alert (D149).",
        "",
    ]
    for name, found in scenarios.items():
        rows = []
        for reading in found["readings"]:
            one, pooled, profit = reading["lift_one"], reading["lift"], reading["profit"]
            rows.append(
                [
                    str(reading["number"]),
                    _points(one["interval"]) if one else "not calculated",
                    (_points(pooled["interval"]) if pooled["interval"] else "too early")
                    if pooled
                    else "not calculated",
                    (_usd(profit["interval"]) if profit["interval"] else "too early") if profit else "not calculated",
                    _highest(reading["drift"]),
                    ", ".join(reading["alerts"]).replace("_", " ") or "–",
                ]
            )
        lines += [f"**{name} {SCENARIOS[name].title}**", ""]
        header = ["Campaign", "This campaign", f"Last {rules.window} together", "Profit", "Highest PSI", "Alerts"]
        lines += [*_table(header, rows), ""]
    broken = next((r for r in scenarios["S3"]["readings"] if r["problems"]), None)
    if broken:
        lines += [f'In S3, the monitor\'s own words: "{broken["problems"][0]["detail"]}".', ""]
    lines += [
        "## What this doesn't show",
        "",
        "- Nothing about real customers, or about whether the targeting policy is worth using. It failed its test.",
        "- Invented purchases don't depend on the customer's features, on earlier emails or on the season.",
        "- S2 changes who the customers are, and not how they react.",
        "- The send alert was added after this run (D156, D159), so no scenario tests it. Every email here was sent as "
        "planned, so it would have changed none of these readings.",
        "",
    ]
    return "\n".join(lines)


def main(root: Path) -> None:
    path = Path(root) / RESULTS
    if not path.exists():
        raise ReportError(f"{RESULTS} doesn't exist: `make monitor-scenarios` writes it, once")
    report = build_report(json.loads(path.read_text()), load_economics(), load_rules())
    (Path(root) / REPORT).write_text(report)
    print(f"Wrote {REPORT}")
