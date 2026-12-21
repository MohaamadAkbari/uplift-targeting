"""The Phase 2 report: the verdict comes first, a failed gate stops the run, and no outcome is shown by feature."""

import numpy as np
import pytest

from uplift_targeting.data import checks, checks_report
from uplift_targeting.data.checks import ContractError
from uplift_targeting.data.hillstrom import CONTROL
from uplift_targeting.features.build import COLUMNS


def report(df, n_permutations=2):
    """Two shuffles are too few for the gate to pass; tests that need a pass use the `shuffles` fixture."""
    return checks_report.build_report(df, n_rows=len(df), n_permutations=n_permutations)


@pytest.fixture
def shuffles(monkeypatch):
    """Replace the 200 slow shuffles with hand-made ones around an ordinary AUC."""
    made = checks.Propensity(0.501, np.linspace(0.494, 0.506, 200))
    monkeypatch.setattr(checks, "propensity_auc", lambda X, emailed, n_permutations, seed: made)


@pytest.fixture
def broken(full_campaign):
    """A thousand customers of the no-email arm have gone missing."""
    lost = full_campaign.index[full_campaign.arm == CONTROL][:1_000]
    return full_campaign.drop(index=lost).reset_index(drop=True)


def test_the_first_line_is_the_verdict(full_campaign, broken, shuffles):
    good, result = report(full_campaign)
    assert result.passed and good.splitlines()[0] == "# Data checks: the randomisation holds"
    bad, result = report(broken)
    assert not result.passed and bad.splitlines()[0] == "# Data checks: STOP, the randomisation gate fails"
    assert "- arm sizes: p = " in bad and "| **FAIL** |" in bad


def test_every_section_and_feature_is_present(campaign):
    text, _ = report(campaign)
    for heading in ["Data rules", "Randomisation", "Balance by feature", "Spend among buyers", "Customers with"]:
        assert f"\n## {heading}" in text
    for column in COLUMNS:
        assert f"| `{column}` |" in text
    assert "shuffled 2 times" in text


def test_the_gate_table_has_four_tests(full_campaign, shuffles):
    text, result = report(full_campaign)
    table = text.split("## Randomisation")[1].split("\n\n")[2].splitlines()
    assert len(table) == 2 + 4 and all(row.endswith("| pass |") for row in table[2:])
    assert "All four tests pass" in text and "AUC = 0.501" in table[-1]
    assert "| > 0.10 | pass |" in table[-1]


def test_too_few_shuffles_stop_the_report(full_campaign):
    text, result = report(full_campaign)
    assert not result.passed and "STOP" in text.splitlines()[0]
    assert "- shuffle test: 2 shuffles are too few for it to fail" in text and "| n/a | **FAIL** |" in text


def test_no_outcome_is_related_to_a_feature_or_an_arm(campaign):
    """Hand every customer someone else's outcomes. A report that used outcomes by feature or by arm would change."""
    outcomes = ["visit", "conversion", "spend"]
    shuffled = campaign.copy()
    order = np.random.default_rng(1).permutation(len(campaign))
    shuffled[outcomes] = campaign[outcomes].to_numpy()[order]
    shuffled = shuffled.astype(campaign.dtypes.to_dict())
    assert not shuffled["spend"].equals(campaign["spend"])
    assert report(shuffled)[0] == report(campaign)[0]


def test_bad_data_stops_before_any_check(campaign):
    campaign.loc[0, "recency"] = 13
    with pytest.raises(ContractError, match="recency"):
        report(campaign)


@pytest.mark.parametrize("fails", [False, True])
def test_main_writes_the_report_and_returns_the_verdict(full_campaign, broken, shuffles, tmp_path, monkeypatch, fails):
    """`make eda` must fail when the gate fails, and still leave the report to read."""
    from uplift_targeting.data import hillstrom

    built = report(broken if fails else full_campaign)
    monkeypatch.setattr(hillstrom, "verify", lambda path: path)
    monkeypatch.setattr(hillstrom, "load", lambda path: None)
    monkeypatch.setattr(checks_report, "build_report", lambda df: built)
    out = tmp_path / "reports" / "data_checks.md"
    assert checks_report.main(tmp_path / "data.csv", out) == int(fails)
    assert out.read_text(encoding="utf-8") == built[0]


def test_formatting():
    assert checks_report.fmt_p(0.0004) == "< 0.001" and checks_report.fmt_p(0.0016) == "0.002"
    assert checks_report.fmt_p(np.nan) == "n/a"
    assert checks_report.fmt_shuffle_p(0.37) == "> 0.10" and checks_report.fmt_shuffle_p(0.0099) == "0.010"
    assert checks_report.fmt_shuffle_p(np.nan) == "n/a"
    assert checks_report.fmt_difference(-0.0001) == "0.000" and checks_report.fmt_difference(0.0123) == "+0.012"
