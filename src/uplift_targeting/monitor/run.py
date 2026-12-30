"""`make monitor ID=...`: read one campaign two weeks after it was sent (D144).

It reads the campaign's folder, its results file and its customers, prints the reading and saves it in
outputs/readings/<ID>.json. It never changes a campaign, a model or a rule (D150).

Campaigns carry no date, so outputs/readings/history.json keeps the order in which they were first read. "The last 4
campaigns" are the last 4 in that order: read each campaign once its results are in, oldest first. A broken experiment
gets no lift and no profit, and later readings leave it out.

After a correction, the saved readings of later campaigns are out of date. They are named until they are read again, and
never rewritten without being asked for (D157).
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.hillstrom import FILENAME
from uplift_targeting.evaluate.judge_guard import file_sha256
from uplift_targeting.features.build import build_features
from uplift_targeting.monitor import drift, lift
from uplift_targeting.monitor.results import CampaignResults, ResultsError, read_campaign
from uplift_targeting.monitor.rules import Rules, load_rules
from uplift_targeting.serve.assign import check_campaign_id, check_ids
from uplift_targeting.serve.campaign import (
    ASSIGNMENTS,
    CAMPAIGNS,
    NOTE,
    _customers_sha256,
    read_customers,
    read_hillstrom_customers,
)

RESULTS = Path("outputs/results")
READINGS = Path("outputs/readings")
HISTORY = "history.json"
RUNBOOK = "docs/runbook.md"


class HistoryError(ValueError):
    """The campaign was read before with other results, or the record of what was read can't be used."""


# --- the order of the campaigns ---------------------------------------------------------------------------------------


def _write_json(content, path: Path) -> None:
    """Whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.part")
    part.write_text(json.dumps(content, indent=1) + "\n")
    os.replace(part, path)


def _load_history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        history = json.loads(path.read_text())
        if not all({"campaign", "results", "results_sha256", "corrections"} <= known.keys() for known in history):
            raise ValueError("an entry isn't whole")
        if not isinstance(history, list):
            raise ValueError("it isn't a list")
    except (ValueError, AttributeError) as error:
        raise HistoryError(
            f"{path} is damaged ({error}). Restore it from a backup. Without one, delete it and read every campaign "
            "again, oldest first"
        ) from error
    return history


def out_of_date(root: Path, readings: Path = READINGS) -> list[str]:
    """Campaigns whose saved reading was made before an earlier campaign was corrected, oldest first."""
    return [known["campaign"] for known in _load_history(Path(root) / readings / HISTORY) if known.get("out_of_date")]


def _place(history: list[dict], entry: dict, corrected: str | None) -> tuple[list[dict], int]:
    """The history with this campaign in it, and its place. A campaign that was read before keeps its place."""
    for i, known in enumerate(history):
        if known["campaign"] != entry["campaign"]:
            if known["results_sha256"] == entry["results_sha256"]:
                raise HistoryError(f"these results were already read as campaign {known['campaign']!r}")
            continue
        if known["results_sha256"] == entry["results_sha256"]:
            return [*history[:i], {**entry, "corrections": known["corrections"]}, *history[i + 1 :]], i
        if not corrected:
            raise HistoryError(
                f"campaign {entry['campaign']!r} was read before, with other results. If these are a correction, say "
                "why: CORRECTED='late returns added'"
            )
        earlier = [*known["corrections"], {"replaced_sha256": known["results_sha256"], "reason": corrected}]
        later = [{**known, "out_of_date": True} for known in history[i + 1 :]]
        return [*history[:i], {**entry, "corrections": earlier}, *later], i
    return [*history, {**entry, "corrections": []}], len(history)


# --- one reading ------------------------------------------------------------------------------------------------------


def _economics(run: dict) -> Economics:
    """The campaign's own economics, which may differ from today's."""
    return replace(load_economics(), **run["inputs"]["economics"])


def _read_drift(campaign: CampaignResults, folder: Path, customers: pd.DataFrame, reference: dict, rules: Rules):
    found = _customers_sha256(check_ids(customers["customer_id"]), build_features(customers))
    if found != campaign.run["inputs"]["customers_sha256"]:
        raise ResultsError(f"these aren't the customers that campaign {campaign.campaign!r} was made from")
    if campaign.run["inputs"]["model_sha256"] != reference["model_sha256"]:
        raise drift.DriftError(
            "the drift reference was made with another model: replace it with make monitor-reference"
        )
    scores = pd.read_parquet(folder / ASSIGNMENTS, columns=["score"])["score"]
    return drift.read_drift(customers, scores, reference["groups"], rules)


def monitor(
    root: Path,
    campaign_id: str,
    customers: pd.DataFrame,
    *,
    results: Path | None = None,
    corrected: str | None = None,
    campaigns: Path = CAMPAIGNS,
    readings: Path = READINGS,
    reference: dict | None = None,
    rules: Rules | None = None,
) -> dict:
    """Read one campaign, together with the ones read before it. Nothing is saved if anything is refused."""
    root, rules, reference = Path(root).resolve(), rules or load_rules(), reference or drift.load_reference()
    folder = root / campaigns / check_campaign_id(campaign_id)
    results = Path(results or root / RESULTS / f"{campaign_id}.csv").resolve()
    now = read_campaign(folder, results, rules)
    drifted = _read_drift(now, folder, customers, reference, rules)

    history_file = root / readings / HISTORY
    history = _load_history(history_file)
    where = results.relative_to(root) if results.is_relative_to(root) else results  # so the repository can be moved
    entry = {"campaign": campaign_id, "results": where.as_posix(), "results_sha256": file_sha256(results)}
    history, place = _place(history, entry, corrected)

    buyers, profits, left_out = [], [], []
    for known in history[: place + 1]:
        if known["campaign"] == campaign_id:
            campaign = now
        else:
            if file_sha256(root / known["results"]) != known["results_sha256"]:
                raise ResultsError(f"the results of campaign {known['campaign']!r} have changed since they were read")
            campaign = read_campaign(root / campaigns / known["campaign"], root / known["results"], rules)
        if campaign.problems:
            left_out.append(campaign.campaign)
            continue
        everyone = campaign.customers()
        buyers.append(lift.count_buyers(everyone))
        profits.append(lift.profit_rows(everyone, _economics(campaign.run)))

    reading = {
        "campaign": campaign_id,
        "number": place + 1,
        "note": NOTE,
        "counts": now.counts,
        "problems": [asdict(problem) for problem in now.problems],
        "left_out": left_out,
        "lift_one": None,
        "lift": None,
        "profit": None,
        "drift": asdict(drifted),
    }
    if not now.problems:
        reading["lift_one"] = asdict(lift.one_campaign(buyers[-1], rules.level))
        reading["lift"] = asdict(lift.pooled_lift(buyers, rules.window, rules.level))
        reading["profit"] = asdict(lift.pooled_profit(profits, rules.window, rules.level))
        for name in ("lift_one", "lift"):
            reading[name]["buyers"] = reading[name]["buyers"]._asdict()
    reading["alerts"] = alerts(reading, rules)
    _write_json(reading, root / readings / f"{campaign_id}.json")
    _write_json(history, history_file)
    return reading


def _bad_send(counts: dict, rules: Rules) -> bool:
    """Whether too much of the list got no email, or too much of it got the other one (D156)."""
    worst = max(counts["on_the_list_not_sent"], counts["wrong_email_sent"])
    return counts["emailed"] > 0 and worst / counts["emailed"] > rules.send_limit


def alerts(reading: dict, rules: Rules) -> list[str]:
    """What needs a person, as the runbook names it. "Look" isn't an alert."""
    found = ["broken_experiment"] if reading["problems"] else []
    if _bad_send(reading["counts"], rules):
        found.append("send")
    if reading["lift"] and reading["lift"]["status"] == lift.ALERT:
        found.append("lift")
    if reading["drift"]["status"] == drift.ALERT:
        found.append("drift")
    return found


# --- in words ---------------------------------------------------------------------------------------------------------


def _points(interval: dict) -> str:
    low, high = 100 * interval["low"], 100 * interval["high"]
    return f"{100 * interval['estimate']:+.2f} points [{low:+.2f}, {high:+.2f}]"


def _dollars(interval: dict) -> str:
    return f"{interval['estimate']:+.3f} USD per customer on the list [{interval['low']:+.3f}, {interval['high']:+.3f}]"


def _plural(n: int) -> str:
    return f"{n} campaign{'' if n == 1 else 's'}"


def describe(reading: dict, rules: Rules) -> str:
    counts = reading["counts"]
    lines = [f"Campaign {reading['campaign']} (number {reading['number']})", NOTE, ""]
    if reading["problems"]:
        lines.append("Experiment: BROKEN. Lift and profit are not calculated")
        lines += [f"- {problem['detail']}" for problem in reading["problems"]]
    else:
        lines.append("Experiment: ok")
        one, pooled, profit = reading["lift_one"], reading["lift"], reading["profit"]
        shown = _points(one["interval"]) if one["interval"] else one["status"]
        lines.append(f"Purchases, this campaign: {shown}. One campaign is never an alert")
        if pooled["interval"]:
            verdict = "ALERT, no clear lift" if pooled["status"] == lift.ALERT else "ok"
            lines.append(f"Purchases, last {_plural(pooled['campaigns'])}: {_points(pooled['interval'])}: {verdict}")
        else:
            lines.append(f"Purchases, together: {pooled['status']} ({pooled['campaigns']} of {rules.window})")
        if profit["interval"]:
            lines.append(f"Profit, all {_plural(profit['campaigns'])}: {_dollars(profit['interval'])}. Never an alert")
        else:
            lines.append(f"Profit: {profit['status']} ({profit['campaigns']} of {rules.window})")
    lines.append(
        f"Sending: {'ALERT, ' if _bad_send(counts, rules) else ''}{counts['on_the_list_not_sent']:,} of "
        f"{counts['emailed']:,} customers on the list got no email, and "
        f"{counts['wrong_email_sent']:,} got the other one"
    )
    drifted = reading["drift"]
    worst = sorted(drifted["psi"], key=drifted["psi"].get, reverse=True)
    named = [name for name in worst if drifted["statuses"][name] in (drift.LOOK, drift.ALERT)] or worst[:1]
    values = ", ".join(f"{name} {drifted['psi'][name]:.2f}" for name in named)
    word = drifted["status"].upper() if drifted["status"] == drift.ALERT else drifted["status"]
    lines.append(f"Drift: {word} (PSI: {values})")
    others = [name for name in reading["left_out"] if name != reading["campaign"]]
    if others:
        lines.append(f"Left out, because their experiment was broken: {', '.join(others)}")
    found = ", ".join(reading["alerts"])
    lines += ["", f"ALERTS: {found}. See {RUNBOOK}. A person decides what to do" if found else "No alerts"]
    return "\n".join(lines)


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    parser = argparse.ArgumentParser(description="Read one campaign after its results are in.")
    parser.add_argument("campaign_id")
    parser.add_argument("--results", type=Path, help=f"the results file (default: {RESULTS}/<ID>.csv)")
    parser.add_argument("--customers", type=Path, help="the campaign's customers, if they weren't Hillstrom's")
    parser.add_argument("--corrected", help="why these results replace the ones read before")
    options = parser.parse_args(arguments)
    try:
        if options.customers:
            customers = read_customers(options.customers)
        else:
            customers = read_hillstrom_customers(Path(root) / "data" / "raw" / FILENAME)
        reading = monitor(root, options.campaign_id, customers, results=options.results, corrected=options.corrected)
    except (ValueError, OSError) as error:
        raise SystemExit(f"Nothing was read or saved. {error}") from error
    print(describe(reading, load_rules()))
    if again := out_of_date(root):
        print(f"\nAn earlier campaign was corrected. Read these again, in this order: {', '.join(again)}")
