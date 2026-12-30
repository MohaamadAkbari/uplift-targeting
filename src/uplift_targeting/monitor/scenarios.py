"""Four stories of 8 campaigns each, through the real batch job and the real monitor (Phase 9 brief, step 4).

**Every outcome is invented (D145).** Whether a customer buys is drawn from two known rates, with an email and without,
whatever their features. What a buyer spends is one of the real amounts, drawn at random. So the right answer is known,
and this tests the monitors. It says nothing about the policy, which failed its test.

`make monitor-scenarios` runs once (D151), after the rehearsal matches, and saves reports/monitoring.json. A scenario
that misses its alert is saved as a miss: no seed and no limit is changed to repair it.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.evaluate.judge import JudgeError, attempts_so_far, check_first_run, write_json
from uplift_targeting.evaluate.judge_guard import FreezeError, RerunError, check_clean_tree
from uplift_targeting.features.build import FEATURES
from uplift_targeting.models.official import OfficialRunError, check_package, head, load_data
from uplift_targeting.monitor import drift, lift, rehearsal
from uplift_targeting.monitor.rehearsal import BASE_RATE, CAMPAIGNS, CHANGE, EFFECT
from uplift_targeting.monitor.rules import Rules, load_rules
from uplift_targeting.monitor.run import monitor
from uplift_targeting.serve.assign import MENS, WOMENS
from uplift_targeting.serve.campaign import ASSIGNMENTS, NOTE, run_campaign
from uplift_targeting.serve.final_model import library_versions

FOLDER = Path("outputs/monitoring")
STARTED = Path("outputs/monitoring_started.json")
RESULTS, REPORT = Path("reports/monitoring.json"), Path("reports/monitoring.md")
REPLACED = 0.40  # S2: the share of customers who are new from the fifth campaign on
MISTAKES = 0.10  # S3: the share of control customers who are emailed
LIFT_ALERT, DRIFT_ALERT, SEND_ALERT, BROKEN = "lift", "drift", "send", "broken_experiment"


@dataclass(frozen=True)
class Scenario:
    title: str
    change: str
    expected: str


SCENARIOS = {
    "S0": Scenario("Healthy", "Nothing changes", "No alert"),
    "S1": Scenario("Dead email", "The email's effect is zero", "Lift alert by campaign 8 (about 98% likely)"),
    "S2": Scenario(
        "New customers",
        f"{REPLACED:.0%} of customers are replaced by new ones, with the features of recent web customers",
        "Look on newbie and channel, and no drift alert",
    ),
    "S3": Scenario(
        "Broken send",
        f"{MISTAKES:.0%} of control customers are emailed",
        "Broken-experiment alert, and no lift shown",
    ),
}


@dataclass(frozen=True)
class World:
    """Where the invented outcomes come from."""

    base_rate: float
    effect: float
    amounts: np.ndarray  # what buyers spend, with no link to who spent it


# --- the customers and what they do -----------------------------------------------------------------------------------


def _rng(rules: Rules, name: str, campaign: int) -> np.random.Generator:
    """One stream per scenario and campaign, so a scenario doesn't depend on the ones before it."""
    return np.random.default_rng([rules.scenario_seed, list(SCENARIOS).index(name), campaign])


def with_new_customers(customers: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """The same number of customers, where some are replaced by new IDs with the features of recent web customers."""
    alike = np.flatnonzero((customers["newbie"] == 1) & (customers["channel"] == "Web"))
    leaving = np.sort(rng.choice(len(customers), int(REPLACED * len(customers)), replace=False))
    new = customers.iloc[rng.choice(alike, leaving.size)].assign(customer_id=[f"new-{i}" for i in range(leaving.size)])
    staying = customers.drop(index=customers.index[leaving])
    return pd.concat([staying, new], ignore_index=True)


def invent_results(
    plan: pd.DataFrame, world: World, rng: np.random.Generator, *, effect: float, mistakes: float
) -> pd.DataFrame:
    """The results file: what was sent, who bought and what they spent."""
    sent = plan["email"].astype(object).where(plan["email"].notna(), "").to_numpy(copy=True)
    if mistakes:
        control = np.flatnonzero(plan["group"] == "control")
        wrong = rng.choice(control, int(round(mistakes * control.size)), replace=False)
        sent[wrong] = rng.choice([MENS, WOMENS], wrong.size)
    bought = rng.random(len(plan)) < world.base_rate + effect * (sent != "")
    spend = np.where(bought, rng.choice(world.amounts, len(plan)), 0.0)
    return pd.DataFrame(
        {"customer_id": plan["customer_id"], "sent": sent, "converted": bought.astype(int), "spend": spend}
    )


# --- one scenario -----------------------------------------------------------------------------------------------------


def run_scenario(
    root: Path, name: str, customers: pd.DataFrame, world: World, *, reference: dict, rules: Rules
) -> list[dict]:
    """The 8 readings of one scenario. Its files go to outputs/monitoring/<name>/, never to outputs/campaigns/."""
    folder = FOLDER / name
    customers = customers.assign(customer_id=customers["customer_id"].astype(str))
    readings = []
    for number in range(1, CAMPAIGNS + 1):
        changed = number >= CHANGE
        if name == "S2" and number == CHANGE:
            customers = with_new_customers(customers, _rng(rules, name, 0))
        campaign_id = f"{name}-{number}"
        with contextlib.redirect_stdout(io.StringIO()):
            made = run_campaign(root, customers, campaign_id, campaigns=folder / "campaigns")
        results = invent_results(
            pd.read_parquet(made / ASSIGNMENTS),
            world,
            _rng(rules, name, number),
            effect=0.0 if name == "S1" and changed else world.effect,
            mistakes=MISTAKES if name == "S3" and changed else 0.0,
        )
        path = root / folder / "results" / f"{campaign_id}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(path, index=False)
        reading = monitor(
            root,
            campaign_id,
            customers,
            results=path,
            campaigns=folder / "campaigns",
            readings=folder / "readings",
            reference=reference,
            rules=rules,
        )
        del reading["note"]
        readings.append(reading)
    return readings


def as_expected(name: str, readings: Sequence[dict]) -> bool:
    """Whether the brief's prediction came true. The other alerts are in the readings, whatever this says."""
    before, after = readings[: CHANGE - 1], readings[CHANGE - 1 :]

    def alert(kind, among):
        return [kind in reading["alerts"] for reading in among]

    if name == "S0":
        return not any(reading["alerts"] for reading in readings)
    if name == "S1":
        return any(alert(LIFT_ALERT, after)) and not any(alert(LIFT_ALERT, before))
    if name == "S2":
        looks = all(
            reading["drift"]["statuses"][feature] == drift.LOOK
            for reading in after
            for feature in ("newbie", "channel")
        )
        return looks and not any(alert(DRIFT_ALERT, readings))
    silent = all(reading["lift_one"] is reading["lift"] is reading["profit"] is None for reading in after)
    return all(alert(BROKEN, after)) and silent and not any(alert(BROKEN, before))


def must_stop(outcome: dict) -> list[str]:
    """The brief's reasons to stop and ask. S1 missing its alert is a result and not a reason."""
    return [name for name in ("S0", "S3") if not outcome[name]["as_expected"]]


# --- the one run ------------------------------------------------------------------------------------------------------


def run_scenarios(
    root: Path,
    *,
    rerun_reason: str | None = None,
    load_data: Callable[[Path], pd.DataFrame] = load_data,
    reference: dict | None = None,
    rules: Rules | None = None,
    rates: tuple[float, float] = (BASE_RATE, EFFECT),
) -> dict:
    """Rehearse, run the four scenarios once, and save what happened, misses included."""
    root, rules, reference = Path(root).resolve(), rules or load_rules(), reference or drift.load_reference()
    check_clean_tree(root)
    check_package(root)
    this_run = {"commit": head(root), "versions": library_versions()}
    reason = check_first_run(root, this_run, rerun_reason, STARTED, (RESULTS, REPORT))
    rehearsed = rehearsal.measure(rules)
    if problems := rehearsal.compare(rehearsed):
        raise JudgeError("the rehearsal doesn't match the Phase 9 brief, so nothing was run: " + "; ".join(problems))
    print("The rehearsal matches the brief", flush=True)

    attempts = [*attempts_so_far(root, STARTED), {**this_run, "rerun_reason": reason, "finished": False}]
    write_json(root / STARTED, attempts)
    df = load_data(root)
    customers = df[list(FEATURES)].assign(customer_id=np.arange(len(df)))
    spent = df["spend"].to_numpy(dtype=float)
    world = World(*rates, amounts=np.sort(spent[spent > 0]))
    shutil.rmtree(root / FOLDER, ignore_errors=True)
    outcome = {}
    for name, scenario in SCENARIOS.items():
        readings = run_scenario(root, name, customers, world, reference=reference, rules=rules)
        outcome[name] = {"as_expected": as_expected(name, readings), "readings": readings}
        print(f"{name} {scenario.title}: done", flush=True)

    check_clean_tree(root)
    if head(root) != this_run["commit"]:
        raise JudgeError("the commit changed during the run, so nothing was saved")
    attempts[-1]["finished"] = True
    write_json(root / STARTED, attempts)
    record = {**this_run, "rerun_reason": reason, "attempts": attempts}
    saved = {
        "kind": "invented outcomes",
        "note": NOTE,
        "run": record,
        "seeds": {"rehearsal": rules.rehearsal_seed, "scenarios": rules.scenario_seed},
        "rates": {"without_email": rates[0], "email_adds": rates[1]},
        "rehearsal": rehearsed,
        "scenarios": outcome,
    }
    write_json(root / RESULTS, saved)
    return saved


# --- in words ---------------------------------------------------------------------------------------------------------


def _cell(reading: dict) -> str:
    if reading["alerts"]:
        return "/".join(
            {LIFT_ALERT: "LIFT", SEND_ALERT: "SEND", DRIFT_ALERT: "DRIFT", BROKEN: "BROKEN"}[kind]
            for kind in reading["alerts"]
        )
    if reading["drift"]["status"] == drift.LOOK:
        return "look"
    return "wait" if reading["lift"]["status"] == lift.TOO_FEW else "ok"


def describe(saved: dict) -> str:
    lines = ["Every outcome is invented. This tests the monitors, not the policy, which failed its test.", ""]
    lines.append(f"{'Campaign':<20}" + "".join(f"{number:<8}" for number in range(1, CAMPAIGNS + 1)))
    for name, found in saved["scenarios"].items():
        cells = "".join(f"{_cell(reading):<8}" for reading in found["readings"])
        verdict = "as expected" if found["as_expected"] else "NOT AS EXPECTED"
        lines.append(f"{name + ' ' + SCENARIOS[name].title:<20}{cells}{verdict}")
    lines += [
        "",
        f"wait: fewer than {load_rules().window} campaigns so far. What changes, changes from campaign {CHANGE}",
    ]
    return "\n".join(lines)


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    parser = argparse.ArgumentParser(description="The four monitoring scenarios, once (D151).")
    parser.add_argument("--rerun-reason", help="why it must run again; it is saved with the results")
    options = parser.parse_args(arguments)
    try:
        saved = run_scenarios(root, rerun_reason=options.rerun_reason)
    except (JudgeError, FreezeError, RerunError, OfficialRunError) as error:
        raise SystemExit(f"The scenarios didn't run. {error}") from error
    print("\n" + describe(saved))
    print(f"\nSaved in {RESULTS}. Commit it now, whatever it says")
    if stop := must_stop(saved["scenarios"]):
        print(f"STOP AND ASK: {', '.join(stop)} didn't go as the brief expects")
