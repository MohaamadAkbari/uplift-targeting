"""reports/monitoring.md and docs/runbook.md (Phase 9 brief, step 5)."""

import copy
import json
import re
from pathlib import Path

import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate.judge_guard import file_sha256
from uplift_targeting.monitor.report import ReportError, build_report, main, true_profit
from uplift_targeting.monitor.rules import load_rules
from uplift_targeting.monitor.scenarios import REPORT, RESULTS, SCENARIOS

ROOT = Path(__file__).resolve().parents[1]
ECON, RULES = load_economics(), load_rules()
SAVED = json.loads((ROOT / RESULTS).read_text())
RUNBOOK = (ROOT / "docs" / "runbook.md").read_text()


@pytest.fixture
def saved():
    return copy.deepcopy(SAVED)


def build(saved):
    return build_report(saved, ECON, RULES)


def test_the_committed_report_is_the_one_these_numbers_give():
    assert (ROOT / REPORT).read_text() == build(SAVED)


def test_the_first_line_says_that_it_is_invented_and_that_the_policy_failed():
    assert (
        build(SAVED)
        .splitlines()[0]
        .startswith(
            "**Every outcome here is invented. This tests the monitors, not the policy, which failed its test.**"
        )
    )


def test_the_run_was_the_first_and_only_one():
    assert len(SAVED["run"]["attempts"]) == 1 and SAVED["run"]["rerun_reason"] is None
    assert SAVED["seeds"] == {"rehearsal": RULES.rehearsal_seed, "scenarios": RULES.scenario_seed}


def test_a_missed_alert_is_shown_as_a_miss(saved):
    found = saved["scenarios"]["S1"]
    found["as_expected"] = False
    for reading in found["readings"]:
        reading["alerts"] = []
    report = build(saved)
    assert "**3 of 4 scenarios went as expected.**" in report
    assert "| No alert | **Miss** |" in report and "the alert never came" in report


def test_an_unexpected_alert_is_shown_too(saved):
    saved["scenarios"]["S0"]["readings"][5]["alerts"] = ["lift", "drift"]
    assert "| Lift alert at campaign 6; Drift alert at campaign 6 |" in build(saved)


def test_the_saved_numbers_never_changed_and_the_report_says_what_came_later():
    assert file_sha256(ROOT / RESULTS).startswith("deb22a0ebc8bdf68")
    counts = [reading["counts"] for found in SAVED["scenarios"].values() for reading in found["readings"]]
    assert all(count["on_the_list_not_sent"] == count["wrong_email_sent"] == 0 for count in counts)
    assert "The send alert was added after this run (D156, D159)" in build(SAVED)


@pytest.mark.parametrize("text", [RUNBOOK, (ROOT / "docs" / "limitations.md").read_text()])
def test_the_false_alarm_rate_is_quoted_with_its_number_of_campaigns(text):
    assert all(rate in text for rate in ("2% in 8", "9% in 26", "19% in 52"))


def test_a_rerun_is_never_silent(saved):
    saved["run"]["rerun_reason"] = "a bug in S2"
    assert "**This is a rerun.** The reason given: a bug in S2" in build(saved)


def test_every_reading_is_in_the_report():
    rows = re.findall(r"^\| [1-8] \| .*\|$", build(SAVED), re.M)
    assert len(rows) == 8 * len(SCENARIOS)
    assert sum("not calculated | not calculated | not calculated" in row for row in rows) == 4


def test_the_invented_email_loses_money_by_hand():
    """20% of 116.36 at a purchase rate of 1.0681%, less the email, against 30% of it at 0.5726%."""
    by_hand = 0.2 * 116.36 * 0.010681 - 0.10 - 0.3 * 116.36 * 0.005726
    assert true_profit(SAVED["rates"], ECON) == pytest.approx(by_hand) == pytest.approx(-0.0513, abs=1e-4)


def test_without_a_run_there_is_no_report(tmp_path):
    with pytest.raises(ReportError, match="monitor-scenarios"):
        main(tmp_path)


# --- the runbook ------------------------------------------------------------------------------------------------------


def anchor(title):
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


def test_every_alert_has_its_page():
    for name, title in (
        ("broken_experiment", "Broken experiment"),
        ("send", "Send alert"),
        ("lift", "Lift alert"),
        ("drift", "Drift"),
    ):
        assert f"`{name}`" in RUNBOOK and f"\n## {title}\n" in RUNBOOK


@pytest.mark.parametrize(
    "name",
    [
        "docs/runbook.md",
        "docs/deployment.md",
        "docs/model_card.md",
        "docs/iteration_plan.md",
        "docs/writeup.md",
        "docs/limitations.md",
        str(REPORT),
        "README.md",
    ],
)
def test_links_lead_somewhere(name):
    path = ROOT / name
    for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
        if target.startswith("http"):
            continue
        file, _, part = target.partition("#")
        linked = (path.parent / file).resolve() if file else path
        assert linked.exists(), target
        if part:
            titles = re.findall(r"^#+ (.+)$", linked.read_text(), re.M)
            assert part in map(anchor, titles), target
