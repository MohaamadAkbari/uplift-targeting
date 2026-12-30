"""The lift alert and the pooled profit (D146, D149)."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.monitor.lift import (
    ALERT,
    NO_COMPARISON,
    OK,
    TOO_FEW,
    Buyers,
    count_buyers,
    newcombe,
    one_campaign,
    pooled_lift,
    pooled_profit,
    profit_rows,
)
from uplift_targeting.monitor.rules import load_rules

ECON = load_economics()
HEALTHY, DEAD = Buyers(17_304, 185, 1_808, 10), Buyers(17_304, 99, 1_808, 10)


def customers(rows):
    """Rows of: ID, group, would_email, email, sent, converted, spend."""
    frame = pd.DataFrame(rows, columns=["customer_id", "group", "would_email", "email", "sent", "converted", "spend"])
    return frame.assign(email=frame["email"].astype("string"))


# --- purchases --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("counts", "low", "high"),
    [((56, 70, 48, 80), 0.0524, 0.3339), ((9, 10, 3, 10), 0.1705, 0.8090), ((10, 10, 0, 10), 0.6075, 1.0000)],
)
def test_newcombes_interval_matches_his_paper(counts, low, high):
    """Newcombe (1998), Statistics in Medicine 17:873, table II, method 10."""
    difference, found_low, found_high = newcombe(*counts, 0.95)
    assert difference == pytest.approx(counts[0] / counts[1] - counts[2] / counts[3])
    assert (found_low, found_high) == (pytest.approx(low, abs=5e-5), pytest.approx(high, abs=5e-5))


def test_it_works_on_arrays_as_on_numbers():
    together = newcombe(np.array([56, 9]), np.array([70, 10]), np.array([48, 3]), np.array([80, 10]), 0.95)
    assert [value[1] for value in together] == pytest.approx(newcombe(9, 10, 3, 10, 0.95))


def test_the_comparison_is_with_control_customers_who_would_have_been_emailed():
    """The whole control group has another purchase rate here, because it also holds customers who score low."""
    frame = customers(
        [(f"e{i}", "eligible", True, "mens", "mens", int(i < 4), 30.0 * (i < 4)) for i in range(10)]
        + [(f"o{i}", "eligible", False, None, "", 1, 30.0) for i in range(7)]
        + [(f"w{i}", "control", True, None, "", int(i < 2), 30.0 * (i < 2)) for i in range(10)]
        + [(f"c{i}", "control", False, None, "", 1, 30.0) for i in range(10)]
    )
    buyers = count_buyers(frame)
    assert buyers == Buyers(10, 4, 10, 2)
    fair = one_campaign(buyers, 0.95).interval.estimate
    whole = 4 / 10 - frame.loc[frame["group"] == "control", "converted"].mean()
    assert fair == pytest.approx(0.2) and whole == pytest.approx(-0.2)


def test_the_list_decides_and_not_who_the_email_reached():
    rows = [("a", "eligible", True, "mens", "", 1, 10.0), ("b", "control", True, None, "", 0, 0.0)]
    assert count_buyers(customers(rows)) == Buyers(1, 1, 1, 0)


def test_one_campaign_is_never_an_alert():
    lift = one_campaign(DEAD, 0.95)
    assert lift.interval.low < 0 and lift.status == OK


@pytest.mark.parametrize("n", [1, 2, 3])
def test_before_the_fourth_campaign_there_is_no_verdict(n):
    lift = pooled_lift([DEAD] * n, 4, 0.95)
    assert (lift.status, lift.campaigns, lift.interval) == (TOO_FEW, n, None)


def test_four_campaigns_are_judged_together():
    lift = pooled_lift([HEALTHY] * 4, 4, 0.95)
    assert lift.status == OK and lift.interval.low > 0
    assert lift.buyers == Buyers(*(4 * count for count in HEALTHY))
    assert pooled_lift([DEAD] * 4, 4, 0.95).status == ALERT


def test_only_the_last_four_count():
    lift = pooled_lift([HEALTHY] * 9 + [DEAD] * 4, 4, 0.95)
    assert lift.status == ALERT and lift.buyers == Buyers(*(4 * count for count in DEAD))


def test_an_interval_that_ends_at_zero_is_an_alert():
    """The lower end must be above zero. With no buyers at all, it is below."""
    assert pooled_lift([Buyers(100, 0, 100, 0)] * 4, 4, 0.95).status == ALERT


@pytest.mark.parametrize("empty", [Buyers(0, 0, 0, 0), Buyers(0, 0, 5, 1), Buyers(5, 1, 0, 0)])
def test_a_side_with_nobody_gives_no_number(empty):
    assert one_campaign(empty, 0.95).status == NO_COMPARISON
    assert pooled_lift([empty] * 4, 4, 0.95).status == NO_COMPARISON


# --- profit -----------------------------------------------------------------------------------------------------------


def test_profit_uses_the_campaigns_economics_and_what_was_really_sent():
    rows = [
        ("a", "eligible", True, "mens", "mens", 1, 100.0),  # 20% of 100, less the email
        ("b", "eligible", True, "mens", "", 1, 100.0),  # never sent: no cost and no discount
        ("c", "control", True, None, "", 1, 100.0),
        ("d", "control", False, None, "", 1, 100.0),  # not compared
        ("e", "eligible", False, None, "", 1, 100.0),  # not compared
    ]
    found = profit_rows(customers(rows), ECON)
    assert found["customer_id"].tolist() == ["a", "b", "c"]
    assert found["listed"].tolist() == [True, True, False]
    assert found["profit"].tolist() == pytest.approx([19.9, 30.0, 30.0])
    assert profit_rows(customers(rows), replace(ECON, discount_rate=0.0))["profit"][0] == pytest.approx(29.9)


def rows_of(seed, n=400, ids=None):
    rng = np.random.default_rng(seed)
    ids = [f"{seed}-{i}" for i in range(n)] if ids is None else ids
    return pd.DataFrame({"customer_id": ids, "listed": np.arange(n) < n // 2, "profit": rng.normal(size=n)})


def test_profit_waits_for_four_campaigns():
    assert pooled_profit([rows_of(0)] * 3, 4, 0.95).status == TOO_FEW


def test_with_new_customers_every_time_it_is_the_usual_interval():
    campaigns = [rows_of(seed) for seed in range(4)]
    everyone = pd.concat(campaigns)
    a, b = (everyone.loc[everyone["listed"] == side, "profit"] for side in (True, False))
    half = 1.959964 * np.sqrt(a.var() / len(a) + b.var() / len(b))
    found = pooled_profit(campaigns, 4, 0.95).interval
    assert found.estimate == pytest.approx(a.mean() - b.mean())
    assert (found.high - found.low) / 2 == pytest.approx(half, rel=1e-6)


def test_the_same_customers_repeating_themselves_add_no_certainty():
    """Four identical campaigns say no more than one. Counting them as four would halve the interval."""
    ids = [f"c{i}" for i in range(400)]
    same = [rows_of(0, ids=ids)] * 4
    once = [rows_of(0, ids=ids)]
    found, single = pooled_profit(same, 4, 0.95).interval, pooled_profit(once, 1, 0.95).interval
    assert found.high - found.low == pytest.approx(single.high - single.low)


def test_profit_pools_every_campaign_and_not_only_the_last_four():
    campaigns = [rows_of(seed) for seed in range(6)]
    everyone = pd.concat(campaigns)
    means = everyone.groupby("listed")["profit"].mean()
    found = pooled_profit(campaigns, 4, 0.95)
    assert found.campaigns == 6 and found.interval.estimate == pytest.approx(means[True] - means[False])


def test_profit_with_nobody_on_one_side_gives_no_number():
    assert pooled_profit([rows_of(s).assign(listed=True) for s in range(4)], 4, 0.95).status == NO_COMPARISON


# --- the rules --------------------------------------------------------------------------------------------------------


def test_the_rules_are_the_ones_in_the_brief():
    rules = load_rules()
    assert (rules.window, rules.level, rules.size_limit) == (4, 0.95, 0.001)
    assert rules.send_limit == 0.05
    assert (rules.drift_look, rules.drift_alert, rules.drift_min_customers) == (0.10, 0.25, 1_000)


@pytest.mark.parametrize(
    "change",
    [
        ("window: 4", "window: 0"),
        ("send_limit: 0.05", "send_limit: 5"),
        ("window: 4", "window: 4.5"),
        ("window", "windw"),
        ("window: 4", "window: 4\nwindows: 5"),
    ],
)
def test_impossible_rules_are_refused(tmp_path, change):
    from uplift_targeting.monitor.rules import DEFAULT_PATH

    path = tmp_path / "monitoring.yaml"
    path.write_text(DEFAULT_PATH.read_text().replace(*change))
    with pytest.raises(ValueError):
        load_rules(path)


def test_a_look_limit_above_the_alert_limit_is_refused():
    with pytest.raises(ValueError, match="drift_look"):
        replace(load_rules(), drift_look=0.3)
