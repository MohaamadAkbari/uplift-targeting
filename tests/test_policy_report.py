"""reports/decision_policy.md: numbers without verdicts (D116, D117, D125). The numbers here are invented."""

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.policy import report, run
from uplift_targeting.policy.report import ReportError, build_report, main

ROOT = Path(__file__).resolve().parents[1]
STRONG = re.compile(
    r"\b(beats?|beaten|earns?|earned|loses?|lost|better|best|worse|worst|wins?|won|outperform\w*|significant\w*"
    r"|improv\w*|gains?|helps?|works?|pays off|recommend\w*|optimal|should)\b",
    re.IGNORECASE,
)
SURE = [0.05, 0.02, 0.08]  # an interval that excludes zero: the words must not change
NOISE = [0.004, -0.028, 0.036]


@pytest.fixture
def numbers():
    names = ("choice", "same_random", "same_mens", "same_womens", "random_random", "judged_random")
    block = {"values": dict.fromkeys(names, NOISE), "differences": dict.fromkeys(names[1:], SURE)}
    shares = [f"{b}%" for b in range(5, 65, 5)]
    budgets = {b: {"share_emailed": min(int(b[:-1]), 40.4) / 100, "uplift": NOISE, "random": SURE} for b in shares}
    steps = {f"{a} to {b}": NOISE for a, b in zip(shares[:-1], shares[1:], strict=True)} | {"30% to 60%": SURE}
    return copy.deepcopy(
        {
            "kind": "official",
            "run": {"commit": "abc1234" + "0" * 33, "adr_0005_sha256": "9a315160" + "0" * 56, "rerun_reason": None},
            "settings": {"customers": 64000, "budget": 0.3, "discount": 0.1, "resamples": 2000},
            "simulator": {d: {"budgets": budgets, "steps": steps} for d in ("10%", "0%")},
            "per_email": {
                "valued": True,
                "auc": 0.503,
                "p_value": 0.37,
                "shuffles": 200,
                "share_emailed": 0.297,
                "share_mens": 0.654,
                "share_judged": 0.288,
                "AIPW": block,
                "IPW": block,
            },
            "optimiser": {
                "customers": 64000,
                "emails": 19200,
                "limit_per_email": 9600,
                "no_limits": {"ranking": 4000.0, "solver": 4000.0},
                "with_limits": {"solver": 3800.0, "greedy": 3750.0},
            },
        }
    )


def build(numbers):
    return build_report(numbers, load_economics())


def test_the_first_line_says_that_the_policy_failed(numbers):
    first = build(numbers).splitlines()[0]
    assert first.startswith("**The uplift policy failed its test")
    assert "how decisions would be made, not that they pay" in first


@pytest.mark.parametrize("interval", [SURE, NOISE, [-0.05, -0.08, -0.02]])
def test_there_are_no_strong_words_whatever_the_numbers(numbers, interval):
    for table in numbers["simulator"].values():
        table["steps"] = dict.fromkeys(table["steps"], interval)
    for estimator in ("AIPW", "IPW"):
        numbers["per_email"][estimator]["differences"] = dict.fromkeys(
            numbers["per_email"][estimator]["differences"], interval
        )
    found = STRONG.search(build(numbers))
    assert found is None, found


def test_the_words_do_not_depend_on_the_numbers(numbers):
    """Take the numbers out, and two very different results read the same."""
    other = copy.deepcopy(numbers)
    for estimator in ("AIPW", "IPW"):
        other["per_email"][estimator]["differences"] = dict.fromkeys(other["per_email"]["AIPW"]["differences"], NOISE)
    words = [re.sub(r"[-+]?[\d.,]+", "#", build(n)) for n in (numbers, other)]
    assert words[0] == words[1]


def test_every_budget_is_shown_with_the_share_really_emailed(numbers):
    text = build(numbers)
    for budget in range(5, 65, 5):
        assert len(re.findall(rf"^\| {budget}% \|", text, re.MULTILINE)) == 1
    assert "| 60% | 40.4% |" in text
    assert "If the budget doubles, from 30% to 60%" in text
    assert "the share emailed goes from 30.0% to 40.4%" in text


def test_the_main_comparison_comes_first_and_mens_for_all_carries_its_warning(numbers):
    text = build(numbers)
    rows = [line for line in text.splitlines() if line.startswith("| Choice −") or line.startswith("| **Choice −")]
    assert rows[0].startswith("| **Choice − same customers, random email**")
    assert "after seeing that the men's email did well on average" in text
    assert "65.4%" in text


def test_the_optimiser_is_shown_as_shares_of_the_score_never_as_money(numbers):
    text = build(numbers)
    section = text.split("## The optimiser")[1]
    assert "5.0%" in section and "1.2%" in section  # what the limits cost, and what greedy misses
    assert "$" not in section and "USD" not in section and " 4,000" not in section


def test_a_failed_shuffle_test_is_said_and_nothing_else_is_shown(numbers):
    numbers["per_email"] = {"valued": False, "auc": 0.6, "p_value": 0.005, "shuffles": 200}
    numbers["optimiser"] = None
    text = build(numbers)
    assert "p = 0.005" in text and "nothing about the choice of email was valued" in text
    assert "Choice −" not in text and "## The optimiser" not in text


def test_the_p_value_is_banded_because_it_moves_between_versions(numbers):
    assert "p > 0.10" in build(numbers) and "0.37" not in build(numbers)


def test_a_rerun_says_why(numbers):
    assert "rerun" not in build(numbers)
    numbers["run"]["rerun_reason"] = "a bug in the simulator"
    assert "a bug in the simulator" in build(numbers)


def test_only_the_official_file_becomes_the_report(numbers, tmp_path):
    with pytest.raises(ReportError, match="make policy"):
        main(tmp_path)
    path = tmp_path / run.RESULTS
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(numbers | {"kind": "rehearsal"}))
    with pytest.raises(ReportError, match="rehearsal"):
        main(tmp_path)
    path.write_text(json.dumps(numbers))
    main(tmp_path)
    assert (tmp_path / run.REPORT).read_text() == build(numbers)


def test_the_report_never_values_a_policy():
    source = Path(report.__file__).read_text()
    for name in ("paired_bootstrap", "measure_decisions", "simulate(", "load_data", "run_policy"):
        assert name not in source


def test_the_script_starts():
    done = subprocess.run([sys.executable, str(ROOT / "scripts/policy_report.py")], capture_output=True, text=True)
    if not (ROOT / run.RESULTS).exists():
        assert done.returncode != 0 and "make policy" in done.stderr
