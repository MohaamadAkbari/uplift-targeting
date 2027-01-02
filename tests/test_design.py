"""The next campaign's design and its rule (Phase 10 brief, step 1; D161-D166)."""

from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest
from conftest import make_buying_campaign
from scipy.stats import binom

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate import design, design_report
from uplift_targeting.evaluate.design import (
    DROP,
    KEEP,
    NOT_SETTLED,
    REFERENCE,
    Facts,
    break_even,
    campaigns_until_alert,
    compare,
    customers_per_group,
    decide_discount,
    discount_chances,
    discount_interval,
    group_sizes,
    lift_chances,
    make_design,
    numbers,
    read_facts,
)
from uplift_targeting.evaluate.design_report import DesignError, build_report
from uplift_targeting.monitor.lift import newcombe
from uplift_targeting.monitor.rules import load_rules
from uplift_targeting.serve.assign import in_control

ECON, ROOT = load_economics(), Path(__file__).resolve().parents[1]
# The 2008 campaign's groups, as `read_facts` gives them, so that these tests need no data
FACTS = Facts(
    rate_none=122 / 21_306,
    rate_emailed=456 / 42_694,
    rate_mens=267 / 21_307,
    rate_womens=189 / 21_387,
    spend_none=0.65278937,
    spend_emailed=1.24958542,
    variance_none=12.085206,
    variance_discount=10.871603,
    variance_full=24.461108,
)


@pytest.fixture(scope="module")
def made():
    return make_design(FACTS, ECON)


# --- the brief's numbers ----------------------------------------------------------------------------------------------


def test_every_number_matches_the_brief(made):
    assert compare(numbers(made)) == []


@pytest.mark.parametrize("name", REFERENCE)
def test_a_number_outside_its_tolerance_is_named(made, name):
    expected, tolerance = REFERENCE[name]
    for wrong in (expected - 1.01 * tolerance, expected + 1.01 * tolerance, float("nan")):
        (problem,) = compare({**numbers(made), name: wrong})
        assert problem.startswith(name)


def test_the_reports_other_numbers_by_hand(made):
    """They aren't in the brief's table, so nothing else would notice a mistake."""
    small, today, large = made.controls
    assert (small.campaigns_for_profit, today.campaigns_for_profit, large.campaigns_for_profit) == (42, 22, 13)
    # 10% more of 19,200 customers lose the average effect
    assert large.purchases_given_up == pytest.approx(0.10 * 19_200 * FACTS.effect) == pytest.approx(9.5, abs=0.05)
    assert today.purchases_given_up == 0 and small.purchases_given_up < 0
    # A useless discount costs 10% of $1.25, against a standard error of $0.0607: 2.06 standard errors
    assert made.profit_settles == pytest.approx(0.540, abs=0.001)
    assert made.email_shown == pytest.approx(lift_chances(9_600, FACTS.rate_emailed, 44_800, FACTS.rate_none)[0])
    assert made.email_shown > 0.99
    # 30% of $0.5968 more spend, less the email; sqrt(24.46/9,600 + 12.09/44,800) = $0.0531, times 2.80
    assert made.email_profit == pytest.approx(0.0790, abs=1e-4)
    assert made.email_profit_seen == pytest.approx(0.1487, abs=1e-4)
    assert made.email_profit_campaigns == 4
    assert made.budget_per_group == 0.30 * 57_600 / 2 == 8_640
    assert made.budget_drops == pytest.approx(0.773, abs=0.001)
    assert made.mens_shown == pytest.approx(0.702, abs=0.001)


def test_a_missing_number_is_refused(made):
    found = numbers(made)
    del found["Discount changes nothing: drop it"]
    with pytest.raises(ValueError, match="Discount changes nothing"):
        compare(found)


def test_a_rule_without_the_break_even_factor_doesnt_match(monkeypatch):
    """Asking only whether the discount brings more purchases is the easy mistake: it must bring 1.5 times as many."""
    monkeypatch.setattr(design, "break_even", lambda econ: 1.0)
    problems = " ".join(compare(numbers(make_design(FACTS, ECON))))
    assert "changes nothing" in problems and "doubles" in problems and "just pays" in problems


def test_the_window_and_the_level_are_the_monitors():
    rules = load_rules()
    assert (rules.window, rules.level) == (design.WINDOW, design.LEVEL)


# --- sample sizes and groups ------------------------------------------------------------------------------------------


def test_the_sample_size_agrees_with_the_textbook():
    """Half a standard deviation, 80% power, 5% two-sided: 63 in each group (Cohen; 64 with the t distribution)."""
    assert np.ceil(customers_per_group(0.5, 1.0)) == 63
    assert customers_per_group(0.25, 1.0) == pytest.approx(4 * customers_per_group(0.5, 1.0))


def test_the_group_sizes_by_hand():
    assert group_sizes(0.10, ECON) == (17_280, 1_920)
    assert group_sizes(0.20, ECON) == (15_360, 3_840)


def test_a_larger_control_group_contains_the_smaller_one():
    ids = [str(i) for i in range(20_000)]
    small, today, large = (in_control(ids, share) for share in design.SHARES)
    assert (small <= today).all() and (today <= large).all()
    assert small.sum() < today.sum() < large.sum()


def test_facts_are_averages_and_spreads_of_whole_groups():
    frame = make_buying_campaign(3_000)
    facts = read_facts(frame, ECON)
    emailed = frame[frame["emailed"]]
    assert facts.rate_emailed == pytest.approx(emailed["conversion"].mean())
    assert facts.rate_none == pytest.approx(frame.loc[~frame["emailed"], "conversion"].mean())
    assert facts.rate_mens == pytest.approx(frame.loc[frame["arm"] == "Mens E-Mail", "conversion"].mean())
    assert facts.rate_womens == pytest.approx(frame.loc[frame["arm"] == "Womens E-Mail", "conversion"].mean())
    assert facts.spend_none == pytest.approx(frame.loc[~frame["emailed"], "spend"].mean())
    assert facts.spend_emailed == pytest.approx(emailed["spend"].mean())
    assert facts.variance_discount == pytest.approx((0.2 * emailed["spend"]).var(ddof=0))
    assert facts.variance_full == pytest.approx((0.3 * emailed["spend"]).var(ddof=0))
    assert facts.variance_none == pytest.approx((0.3 * frame.loc[~frame["emailed"], "spend"]).var(ddof=0))
    shuffled = read_facts(frame.sample(frac=1, random_state=0), ECON)
    assert asdict(shuffled) == pytest.approx(asdict(facts))


# --- exact chances ----------------------------------------------------------------------------------------------------


def test_the_chances_agree_with_adding_up_every_case():
    """Small enough to go through all 31 x 21 outcomes one by one."""
    clear = below = 0.0
    for a in range(31):
        for b in range(21):
            likely = binom.pmf(a, 30, 0.6) * binom.pmf(b, 20, 0.2)
            _, low, high = newcombe(a, 30, b, 20, 0.95)
            clear += likely * (low > 0)
            below += likely * (high < 0.5)
    assert lift_chances(30, 0.6, 20, 0.2, expected=0.5) == pytest.approx((clear, below), abs=1e-9)


def test_a_larger_control_group_makes_the_alert_for_a_halved_effect_later():
    halved = FACTS.rate_none + FACTS.effect / 2
    today, larger = (campaigns_until_alert(*pair) for pair in _halved_groups(halved))
    assert today < larger


def _halved_groups(halved):
    for share in (0.10, 0.20):
        listed, compared = group_sizes(share, ECON)
        yield listed, halved, compared, FACTS.rate_none


def test_an_alert_that_hardly_ever_comes_is_refused():
    with pytest.raises(ValueError, match="too unlikely"):
        campaigns_until_alert(15_000, 0.02, 4_000, 0.005)


# --- the discount's rule ----------------------------------------------------------------------------------------------


def test_the_break_even_point_makes_the_two_emails_earn_the_same():
    basket, rate = 116.36, 0.01
    times = break_even(ECON)
    assert times == pytest.approx(1.5)
    with_discount = (ECON.margin_rate - ECON.discount_rate) * basket * rate * times - ECON.cost_per_contact
    without = ECON.margin_rate * basket * rate - ECON.cost_per_contact
    assert with_discount == pytest.approx(without)
    assert break_even(ECON.with_discount(0.15)) == pytest.approx(2.0)


@pytest.mark.parametrize(
    "counts",
    [
        (300, 200, 100, 9_600),  # more buyers than customers
        (100, 9_600, 300, 200),
        (-5, 9_600, 100, 9_600),
        (100, 9_600, -5, 9_600),
        (0, 0, 100, 9_600),  # an empty group
        (100, 9_600, 0, 0),
        (0.0125, 9_600, 100, 9_600),  # a rate instead of a count
        (float("nan"), 9_600, 100, 9_600),
    ],
)
def test_impossible_counts_are_refused(counts):
    with pytest.raises(ValueError, match="whole numbers"):
        decide_discount(*counts, ECON)


@pytest.mark.parametrize(("counts", "answer"), [((0, 9_600, 0, 9_600), NOT_SETTLED), ((50, 50, 0, 50), KEEP)])
def test_the_extreme_counts_that_can_happen_are_read(counts, answer):
    assert decide_discount(*counts, ECON) == answer


def test_the_rule_by_hand():
    """1.2% against 1.5 x 1.0%: a difference of -0.3 points, with a standard error of 0.1884 points."""
    difference, low, high = discount_interval(120, 10_000, 100, 10_000, 1.5)
    error = np.sqrt(0.012 * 0.988 / 10_000 + 2.25 * 0.01 * 0.99 / 10_000)
    assert difference == pytest.approx(-0.003)
    assert (low, high) == pytest.approx((-0.003 - 1.959964 * error, -0.003 + 1.959964 * error))


@pytest.mark.parametrize(
    ("bought_with", "answer"),
    [(100, DROP), (110, DROP), (150, NOT_SETTLED), (170, NOT_SETTLED), (220, KEEP)],
)
def test_the_three_answers(bought_with, answer):
    assert decide_discount(bought_with, 9_600, 100, 9_600, ECON) == answer


def test_more_purchases_alone_dont_keep_the_discount():
    """A third more purchases is clearly more, and still doesn't pay for the discount."""
    assert newcombe(1_333, 96_000, 1_000, 96_000, 0.95)[1] > 0
    assert decide_discount(1_333, 96_000, 1_000, 96_000, ECON) == DROP


def test_at_break_even_the_rule_is_wrong_as_rarely_as_it_should_be():
    found = discount_chances(9_600, FACTS.rate_emailed, 1.5, ECON)
    assert 0.02 < found[DROP] < 0.03 and 0.02 < found[KEEP] < 0.03
    assert sum(found.values()) == pytest.approx(1)


# --- the report -------------------------------------------------------------------------------------------------------


def test_the_report_says_first_that_nothing_was_run(made):
    first = build_report(made, ECON).splitlines()[0]
    assert "Nobody has run this campaign" in first and "no discount" in first


def test_the_committed_report_is_the_one_these_figures_give(made):
    assert (ROOT / "reports" / "test_design.md").read_text() == build_report(made, ECON)


def test_the_iteration_plan_says_what_the_design_found(made):
    """Its numbers are typed by hand. One that is wrong, but right somewhere else, passes test_documents.py."""
    plan = " ".join((ROOT / "docs" / "iteration_plan.md").read_text().split())
    small, today, large = made.controls
    for sentence in (
        f"with the discount, half men's and half women's | {made.per_group:,} |",
        f"In 2008 it earned ${made.email_profit:.3f} per customer",
        f"Seeing that takes about {made.email_profit_campaigns} such campaigns",
        f"drops a useless discount {made.discount[1.0][DROP]:.0%} of the time",
        f"{made.budget_per_group:,} in each group, and a {made.budget_drops:.0%} chance",
        f"doubles purchases {made.discount[2.0][KEEP]:.0%} of the time",
        f"At {design.MULTIPLES[1]} times, it settles nothing {made.discount[1.25][NOT_SETTLED]:.0%} of the time",
        f"a working email {today.missed_by_four:.1%} of the time, against {small.missed_by_four:.0%} with a 5% group",
        f"20% would need {large.campaigns_for_profit} campaigns instead of {today.campaigns_for_profit} to detect",
        f"finds a halved effect {made.weaker_halved:.0%} of the time",
        f"flags a healthy email {made.weaker_healthy:.0%} of the time",
        f"about {round(made.policy_customers, -4):,.0f} customers in each group",
        f"better on average: {made.mens_shown:.0%} likely",
    ):
        assert sentence in plan


def test_the_report_never_rounds_a_chance_to_certainty(made):
    report = build_report(made, ECON)
    assert "| 0% |" not in report and "over 99%" in report and "100%" not in report
    assert "| 1.0 (it changes nothing) | 82% | under 1% | 18% |" in report
    assert "| 1.5 (it just pays for itself) | 2% | 3% | 95% |" in report


def test_the_command_writes_nothing_if_a_number_is_off(tmp_path, monkeypatch):
    monkeypatch.setattr(design_report, "load", lambda path: None)
    monkeypatch.setattr(design_report, "read_facts", lambda df, econ: replace(FACTS, variance_none=20.0))
    with pytest.raises(DesignError, match="Stop and ask"):
        design_report.main(tmp_path / "data.csv", tmp_path / "test_design.md")
    assert not list(tmp_path.iterdir())


def test_another_control_share_is_marked_as_todays(made):
    larger = replace(ECON, control_share=0.20)
    assert "**20%** (today)" in build_report(make_design(FACTS, larger), larger)
