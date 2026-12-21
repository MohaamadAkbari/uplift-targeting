"""Phase 2 data checks. Each planted fault must fail its own randomisation test and leave the other two alone (D66)."""

import inspect
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from conftest import make_campaign
from scipy import stats

from uplift_targeting.data import checks, hillstrom
from uplift_targeting.data.checks import ANY_VS_NONE, MENS, MENS_VS_WOMENS, P_MIN, WOMENS
from uplift_targeting.data.hillstrom import CONTROL
from uplift_targeting.features.build import build_features

# --- the contract -----------------------------------------------------------------------------------------------


def test_a_clean_campaign_meets_the_contract(campaign):
    checks.check_contract(campaign, n_rows=len(campaign))


def first(df, condition):
    return df.index[condition][0]


def break_rows(df):
    return df.iloc[1:]


def break_missing(df):
    df.loc[0, "history"] = np.nan


def break_recency(df):
    df.loc[0, "recency"] = 13


def break_history(df):
    df.loc[0, "history"] = 0.0


def break_infinite_history(df):
    df.loc[0, "history"] = np.inf


def break_infinite_spend(df):
    df.loc[first(df, df.conversion == 1), "spend"] = np.inf


def break_flag(df):
    df.loc[0, "newbie"] = 2


def break_merchandise(df):
    df.loc[0, ["mens", "womens"]] = 0


def break_category(df):
    df.loc[0, "channel"] = "App"


def break_arm(df):
    df.loc[first(df, df.emailed), "arm"] = "SMS"


def break_emailed(df):
    df.loc[0, "emailed"] = not df.loc[0, "emailed"]


def break_negative_spend(df):
    df.loc[first(df, df.conversion == 0), "spend"] = -5.0


def break_free_purchase(df):
    df.loc[first(df, df.conversion == 1), "spend"] = 0.0


def break_spend_without_purchase(df):
    df.loc[first(df, df.conversion == 0), "spend"] = 50.0


def break_purchase_without_visit(df):
    df.loc[first(df, df.conversion == 1), "visit"] = 0


@pytest.mark.parametrize(
    "damage, rule",
    [
        (break_infinite_history, "history and spend are finite"),
        (break_infinite_spend, "history and spend are finite"),
        (break_rows, "3,000 rows"),
        (break_missing, "no missing values"),
        (break_recency, "recency is a whole number from 1 to 12"),
        (break_history, "history is above 0"),
        (break_flag, "newbie is 0 or 1"),
        (break_merchandise, "every customer bought men's or women's merchandise"),
        (break_category, "channel has only known categories"),
        (break_arm, "only the three known arms"),
        (break_emailed, "emailed is true exactly outside the no-email arm"),
        (break_negative_spend, "spend is never negative"),
        (break_free_purchase, "spend is above 0 exactly when conversion is 1"),
        (break_spend_without_purchase, "spend is above 0 exactly when conversion is 1"),
        (break_purchase_without_visit, "every buyer visited"),
    ],
)
def test_each_broken_rule_is_named(campaign, damage, rule):
    damaged = damage(campaign)
    with pytest.raises(checks.ContractError, match=rule):
        checks.check_contract(campaign if damaged is None else damaged, n_rows=3_000)


def test_missing_columns_are_named(campaign):
    with pytest.raises(checks.ContractError, match=r"missing columns: \['recency', 'spend'\]"):
        checks.check_contract(campaign.drop(columns=["recency", "spend"]), n_rows=3_000)


# --- the randomisation gate (D60, D66, D69) ---------------------------------------------------------------------

# Hand-made shuffles that every AUC passes. They switch the fourth test off, so a planted fault shows which of the
# other three tests catches it. The fourth test has its own tests further down.
NEUTRAL = np.ones(200)


def p_values(result):
    return {
        "sizes": result.sizes.test.p_value,
        "any": result.balance.tests[ANY_VS_NONE].p_value,
        "emails": result.balance.tests[MENS_VS_WOMENS].p_value,
    }


def gate(df, shuffles=NEUTRAL):
    result = checks.check_randomisation(build_features(df), df["arm"], n_permutations=0)
    return replace(result, propensity=checks.Propensity(result.propensity.auc, shuffles))


def pick(df, rng, arm, newbie, n):
    return rng.choice(df.index[(df.arm == arm) & (df.newbie == newbie)], n, replace=False)


def test_a_clean_campaign_passes_the_gate(full_campaign):
    result = gate(full_campaign)
    assert min(p_values(result).values()) >= P_MIN
    assert result.passed and result.problems == []


def test_missing_rows_fail_only_the_arm_size_test(full_campaign):
    rng = np.random.default_rng(1)
    lost = rng.choice(full_campaign.index[full_campaign.arm == CONTROL], 1_000, replace=False)
    result = gate(full_campaign.drop(index=lost))
    p = p_values(result)
    assert p["sizes"] < P_MIN <= min(p["any"], p["emails"])
    assert len(result.problems) == 1 and "arm sizes" in result.problems[0]


def test_new_customers_moved_into_the_emails_fail_only_emailed_vs_none(full_campaign):
    df, rng = full_campaign.copy(), np.random.default_rng(1)
    new = pick(df, rng, CONTROL, 1, 500)
    old_mens, old_womens = pick(df, rng, MENS, 0, 250), pick(df, rng, WOMENS, 0, 250)
    df.loc[new[:250], "arm"], df.loc[new[250:], "arm"] = MENS, WOMENS
    df.loc[np.concatenate([old_mens, old_womens]), "arm"] = CONTROL
    assert df.arm.value_counts().equals(full_campaign.arm.value_counts())  # the sizes give nothing away
    result = gate(df)
    p = p_values(result)
    assert p["any"] < P_MIN <= min(p["sizes"], p["emails"])
    assert len(result.problems) == 1 and ANY_VS_NONE in result.problems[0]


def test_new_customers_moved_between_the_emails_fail_only_mens_vs_womens(full_campaign):
    df, rng = full_campaign.copy(), np.random.default_rng(1)
    new, old = pick(df, rng, MENS, 1, 500), pick(df, rng, WOMENS, 0, 500)
    df.loc[new, "arm"], df.loc[old, "arm"] = WOMENS, MENS
    result = gate(df)
    p = p_values(result)
    assert p["emails"] < P_MIN <= min(p["sizes"], p["any"])
    assert len(result.problems) == 1 and MENS_VS_WOMENS in result.problems[0]


def test_a_gross_fault_also_trips_the_auc_and_difference_limits(campaign):
    """Emails sent mostly to recent buyers."""
    campaign["arm"] = np.where(campaign.recency > 6, CONTROL, np.where(campaign.mens == 1, MENS, WOMENS))
    problems = " | ".join(gate(campaign).problems)
    assert "propensity AUC" in problems and "standardised difference" in problems


# --- the fourth test: shuffles (D69) ---


def move_extreme_recency(df, n, seed=1):
    """Swap no-email customers of extreme recency with emailed customers of middling recency.

    Both groups average 6.5 months, so every mean stays where it was.
    """
    df, rng = df.copy(), np.random.default_rng(seed)
    extreme, middling = df.recency.isin([1, 2, 11, 12]), df.recency.isin([5, 6, 7, 8])

    def draw(arm, where, size):
        return rng.choice(df.index[(df.arm == arm) & where], size, replace=False)

    out, mens, womens = draw(CONTROL, extreme, n), draw(MENS, middling, n // 2), draw(WOMENS, middling, n - n // 2)
    df.loc[out[: n // 2], "arm"], df.loc[out[n // 2 :], "arm"] = MENS, WOMENS
    df.loc[np.concatenate([mens, womens]), "arm"] = CONTROL
    return df.assign(emailed=df.arm != CONTROL)


def test_the_shuffle_p_value_counts_shuffles_at_least_as_high():
    shuffles = np.linspace(0.49, 0.51, 200)
    assert checks.Propensity(0.60, shuffles).p_value == pytest.approx(1 / 201)
    assert checks.Propensity(0.40, shuffles).p_value == 1
    tied = np.r_[np.full(3, 0.52), np.full(197, 0.50)]
    assert checks.Propensity(0.52, tied).p_value == pytest.approx(4 / 201)


def test_an_auc_above_the_shuffles_fails_the_gate(full_campaign):
    clean = gate(full_campaign)
    auc = clean.propensity.auc
    assert replace(clean, propensity=checks.Propensity(auc, np.full(200, auc))).passed
    result = replace(clean, propensity=checks.Propensity(auc, np.full(200, auc - 0.001)))
    assert not result.passed
    assert len(result.problems) == 1 and "shuffle test" in result.problems[0]


@pytest.mark.parametrize("n", [0, 99])
def test_too_few_shuffles_to_fail_is_not_a_pass(full_campaign, n):
    """With 99 shuffles the smallest possible p-value is 0.01, so the test could never fail."""
    result = gate(full_campaign, shuffles=np.full(n, 0.5))
    assert np.isnan(result.propensity.p_value)
    assert result.problems == [f"shuffle test: {n} shuffles are too few for it to fail"]
    assert not np.isnan(checks.Propensity(0.5, np.full(100, 0.5)).p_value)


def test_the_first_three_tests_miss_a_fault_that_keeps_the_averages(full_campaign):
    """Why the fourth test exists (review 03a, R1)."""
    df = move_extreme_recency(full_campaign, 500)
    assert df.arm.value_counts().equals(full_campaign.arm.value_counts())
    result = gate(df)
    assert min(p_values(result).values()) >= P_MIN and result.passed  # with the fourth test switched off
    assert result.propensity.auc > 0.511  # above all 200 shuffles of the real file


@pytest.mark.slow
def test_the_shuffles_catch_a_fault_that_keeps_the_averages():
    """About two minutes. A smaller campaign, so 100 shuffles are affordable."""
    clean = make_campaign(12_000)
    broken = move_extreme_recency(clean, 300)
    p = [checks.propensity_auc(build_features(df), df.emailed, 100).p_value for df in (clean, broken)]
    assert p[1] < P_MIN <= p[0]


def test_a_test_that_cannot_be_computed_does_not_pass():
    assert not checks.Test(np.nan, np.nan).passed
    assert checks.Test(1.0, P_MIN).passed


def test_joint_f_test_matches_a_one_way_anova():
    """With one feature, the regression F-test is the two-group ANOVA."""
    rng = np.random.default_rng(0)
    group = rng.integers(0, 2, 500)
    x = rng.normal(size=500) + 0.2 * group
    ours = checks.joint_f_test(pd.DataFrame({"history": x}), group)
    anova = stats.f_oneway(x[group == 1], x[group == 0])
    assert ours.statistic == pytest.approx(anova.statistic)
    assert ours.p_value == pytest.approx(anova.pvalue)


def test_joint_f_test_ignores_scale_and_constant_columns(campaign):
    X = build_features(campaign)
    base = checks.joint_f_test(X, campaign.emailed)
    changed = X.assign(history=X.history * 1_000, constant=1.0)
    assert checks.joint_f_test(changed, campaign.emailed).p_value == pytest.approx(base.p_value)


def test_standardised_difference_by_hand():
    a, b = pd.DataFrame({"x": [1.0, 3.0], "same": [1.0, 1.0]}), pd.DataFrame({"x": [0.0, 2.0], "same": [1.0, 1.0]})
    d = checks.standardised_differences(a, b)
    assert d["x"] == pytest.approx(1 / np.sqrt(2)) and d["same"] == 0


def test_a_perfectly_separated_feature_has_an_infinite_difference(full_campaign):
    """It doesn't vary inside either group, which used to be reported as no difference at all (review 03a, R2)."""
    df = full_campaign.assign(newbie=full_campaign.emailed.astype(int))
    result = gate(df)
    assert result.balance.differences.loc["newbie", ANY_VS_NONE] == np.inf
    assert result.balance.differences.loc["newbie", MENS_VS_WOMENS] == 0
    assert any("standardised difference inf" in problem for problem in result.problems)


def test_a_constant_that_floats_cannot_hold_exactly_is_no_difference():
    a, b = pd.DataFrame({"x": np.full(1_000, 29.99)}), pd.DataFrame({"x": np.full(777, 29.99)})
    assert checks.standardised_differences(a, b)["x"] == 0
    assert checks.standardised_differences(a - 1, b)["x"] == -np.inf


def test_unknown_arms_are_refused():
    with pytest.raises(ValueError, match="unknown or missing arms"):
        checks.arm_sizes([CONTROL, MENS, "SMS"])


def test_propensity_null_repeats_and_surrounds_a_half(campaign):
    X = build_features(campaign)
    runs = [checks.propensity_auc(X, campaign.emailed, n_permutations=4) for _ in range(2)]
    assert runs[0].auc == runs[1].auc and (runs[0].null == runs[1].null).all()
    low, high = runs[0].null_interval()
    assert 0.40 < low <= high < 0.60
    assert checks.propensity_auc(X, campaign.emailed, n_permutations=0).null_interval() is None


# --- no outcome by feature (D26) --------------------------------------------------------------------------------


def test_the_signatures_keep_outcomes_and_features_apart():
    for function in (checks.balance, checks.check_randomisation):
        assert list(inspect.signature(function).parameters)[:2] == ["X", "arm"]
    assert list(inspect.signature(checks.propensity_auc).parameters)[:2] == ["X", "emailed"]
    assert list(inspect.signature(checks.spend_profile).parameters) == ["spend", "cap"]
    assert list(inspect.signature(checks.duplicates).parameters) == ["X"]


# --- spend and duplicates ---------------------------------------------------------------------------------------


def test_spend_profile_by_hand():
    spend = np.concatenate([np.zeros(900), np.arange(1, 101, dtype=float)])
    p = checks.spend_profile(spend, cap=98.0)
    assert p.buyers == 100 and p.median == 50.5 and p.maximum == 100 and p.at_maximum == 1
    assert p.top_buyers == 1 and p.top_share == pytest.approx(100 / 5_050)
    assert p.capped == 2 and p.removed_share == pytest.approx((1 + 2) / 5_050)


def test_a_cap_at_the_maximum_changes_nothing():
    """The completion plan's mistake (H1): a cap that can't fail."""
    p = checks.spend_profile([0, 10, 499, 499], cap=499)
    assert p.capped == 0 and p.removed_share == 0


def test_spend_profile_needs_a_buyer():
    with pytest.raises(ValueError, match="nobody bought"):
        checks.spend_profile([0, 0])


def test_duplicates_counts_every_customer_who_shares_a_row():
    X = pd.DataFrame({"history": [30.0, 30.0, 30.0, 80.0, 80.0, 90.0], "recency": [1, 1, 2, 5, 5, 5]})
    d = checks.duplicates(X)
    assert (d.sharing, d.minimum_history, d.sharing_at_minimum) == (4, 30.0, 2)


# --- the real file: the brief's expected values -----------------------------------------------------------------

DATA = hillstrom.DEFAULT_DIR / hillstrom.FILENAME
real_data = pytest.mark.skipif(not DATA.exists(), reason="needs `make data`")


@pytest.fixture(scope="module")
def real():
    return hillstrom.load(DATA)


@pytest.mark.slow
@real_data
def test_the_real_file_meets_the_contract(real):
    checks.check_contract(real)


@pytest.mark.slow
@real_data
def test_the_real_file_passes_the_gate_with_the_briefs_numbers(real):
    result = checks.check_randomisation(build_features(real), real["arm"])  # about 4 minutes on two cores
    assert result.passed
    assert list(result.sizes.counts.values()) == [21_306, 21_307, 21_387]
    assert round(result.sizes.test.p_value, 3) == 0.904
    tests = {k: (round(t.statistic, 3), round(t.p_value, 3)) for k, t in result.balance.tests.items()}
    assert tests == {ANY_VS_NONE: (0.516, 0.864), MENS_VS_WOMENS: (0.716, 0.695)}
    assert round(result.balance.largest(ANY_VS_NONE), 3) == 0.009
    assert round(result.balance.largest(MENS_VS_WOMENS), 3) == 0.017
    assert round(result.propensity.auc, 3) == 0.501
    assert [round(v, 3) for v in result.propensity.null_interval()] == [0.494, 0.506]
    # 0.368 with scikit-learn 1.10 and 0.348 with 1.5: the shuffled models differ a little between versions
    assert result.propensity.null.size == 200 and 0.30 < result.propensity.p_value < 0.40


@pytest.mark.slow
@real_data
def test_the_real_spend_and_duplicates_match_the_brief(real):
    p = checks.spend_profile(real["spend"])
    assert p.buyers == 578 and round(p.median, 2) == 80.80 and p.p99 == p.maximum == 499.0 and p.at_maximum == 12
    assert round(p.p95, 2) == checks.SPEND_CAP  # ADR 0004's fixed number is the percentile it claims to be
    assert p.capped == 28 and round(p.removed_share, 3) == 0.036
    assert p.top_buyers == 6 and round(p.top_share, 3) == 0.045
    d = checks.duplicates(build_features(real))
    assert (d.sharing, d.minimum_history, d.sharing_at_minimum) == (8_211, 29.99, 7_947)
