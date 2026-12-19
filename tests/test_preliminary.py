import numpy as np
import pandas as pd
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate import preliminary


@pytest.fixture(scope="module")
def synthetic():
    """A small randomised campaign: emails raise the purchase rate; buyers spend 100."""
    rng = np.random.default_rng(0)
    n = 3000
    arm = rng.choice(["No E-Mail", "Mens E-Mail", "Womens E-Mail"], n)
    buy = rng.random(n) < np.where(arm == "No E-Mail", 0.01, 0.03)
    return pd.DataFrame(
        {
            "arm": arm,
            "emailed": arm != "No E-Mail",
            "visit": (buy | (rng.random(n) < 0.1)).astype(int),
            "conversion": buy.astype(int),
            "spend": np.where(buy, 100.0, 0.0),
            "newbie": rng.integers(0, 2, n),
            "channel": rng.choice(["Web", "Phone", "Multichannel"], n),
            "history": rng.uniform(30, 900, n),
        }
    )


def test_arm_table_profit_follows_the_economics(synthetic):
    econ = load_economics()
    table = preliminary.arm_table(synthetic, econ)
    ctrl = synthetic[synthetic.arm == "No E-Mail"]
    assert table.loc["No E-Mail", "profit"] == pytest.approx(0.30 * ctrl.spend.mean())
    mens = synthetic[synthetic.arm == "Mens E-Mail"]
    assert table.loc["Mens E-Mail", "profit"] == pytest.approx(0.20 * mens.spend.mean() - 0.10)


def test_report_has_every_section(synthetic, monkeypatch):
    monkeypatch.setattr(preliminary, "N_BOOT", 50)  # keep the test fast
    report = preliminary.build_report(synthetic, load_economics())
    for heading in [
        "## Data",
        "## Outcomes and profit by arm",
        "## Uplift against no email",
        "## The four customer types, priced",
        "## Profit uplift by segment",
        "## How much signal a held-out test would have",
    ]:
        assert heading in report
    assert "| Sure thing | $100.00 | $100.00 | -10.10 |" in report


def test_any_email_pools_both_emails(synthetic):
    econ = load_economics()
    pooled = preliminary.profit_uplift(synthetic, preliminary.ANY_EMAIL, econ)
    p = preliminary.with_profit(synthetic, econ)
    expected = p.loc[p.emailed, "profit"].mean() - p.loc[p.arm == "No E-Mail", "profit"].mean()
    assert pooled.estimate == pytest.approx(expected)


def test_report_shows_the_pooled_row_first(synthetic, monkeypatch):
    monkeypatch.setattr(preliminary, "N_BOOT", 50)
    report = preliminary.build_report(synthetic, load_economics())
    table = report.split("## Uplift against no email")[1].split("##")[0]
    rows = [line for line in table.splitlines() if line.startswith("| ") and "---" not in line][1:]
    assert rows[0].startswith("| **Any email** |")
    assert [r.split(" |")[0] for r in rows[1:]] == ["| Mens E-Mail", "| Womens E-Mail"]
