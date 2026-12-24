"""Policy value, policies, Qini and the paired bootstrap (ADR 0003 §6-8). Synthetic data only, except one slow test."""

from pathlib import Path

import numpy as np
import pytest

from uplift_targeting.evaluate.policy_value import (
    aipw_pseudo,
    auuc,
    budget_count,
    ipw_pseudo,
    paired_bootstrap,
    policy_value,
    propensity,
    qini_coefficient,
    qini_curve,
    rank_order,
    top_share_policy,
    uplift_policy,
)


def simulate(n=60_000, e=2 / 3, seed=0):
    """A randomised trial with a known uplift tau(x) = x: half the customers gain, half lose."""
    rng = np.random.default_rng(seed)
    x = rng.uniform(-1, 1, n)
    t = (rng.random(n) < e).astype(int)
    mu0 = 1.0 + 0.5 * x
    tau = x
    y = mu0 + t * tau + rng.normal(0, 1, n)
    return x, t, y, mu0, mu0 + tau, tau


# --- pseudo-outcomes --------------------------------------------------------------------------------------------


def test_propensity_is_the_observed_share():
    assert propensity([1, 1, 0, 1]) == 0.75
    with pytest.raises(ValueError):
        propensity([1, 1, 1])
    with pytest.raises(ValueError):
        propensity([0, 2, 1])


def test_ipw_for_everyone_is_the_difference_in_means_exactly():
    """D40: with e the observed share, the IPW value of 'email everyone' is the difference in arm means."""
    _, t, y, *_ = simulate(5_000)
    e = propensity(t)
    expected = y[t == 1].mean() - y[t == 0].mean()
    assert policy_value(np.ones_like(y), ipw_pseudo(y, t, e)) == pytest.approx(expected, abs=1e-12)


def test_aipw_with_zero_outcome_models_is_ipw():
    _, t, y, *_ = simulate(2_000)
    e = propensity(t)
    zeros = np.zeros_like(y)
    np.testing.assert_allclose(aipw_pseudo(y, t, e, zeros, zeros), ipw_pseudo(y, t, e))


def test_aipw_with_true_outcome_models_is_tau_plus_centred_noise():
    """With exact mu, Gamma - tau is pure noise with mean zero: the estimator is unbiased per customer."""
    _, t, y, mu0, mu1, tau = simulate()
    gamma = aipw_pseudo(y, t, propensity(t), mu0, mu1)
    assert abs((gamma - tau).mean()) < 0.03


def test_aipw_rejects_bad_inputs():
    with pytest.raises(ValueError):
        aipw_pseudo([1.0, 2.0], [1, 0], 1.0, [0, 0], [0, 0])
    with pytest.raises(ValueError):
        aipw_pseudo([1.0, 2.0], [1, 0], 0.5, [0], [0, 0])


@pytest.mark.parametrize("pseudo", ["ipw", "aipw"])
def test_both_estimators_recover_a_known_policy_value(pseudo):
    """The oracle policy (email when tau > 0) is worth E[max(tau, 0)] = 0.25 for tau ~ U(-1, 1)."""
    x, t, y, mu0, mu1, tau = simulate()
    e = propensity(t)
    gamma = ipw_pseudo(y, t, e) if pseudo == "ipw" else aipw_pseudo(y, t, e, mu0, mu1)
    pi = (x > 0).astype(float)
    values, _ = paired_bootstrap(gamma, {"oracle": pi}, t, n_boot=400)
    iv = values["oracle"]
    assert iv.low < 0.25 < iv.high
    assert iv.estimate == pytest.approx(policy_value(pi, gamma))


def test_aipw_has_lower_variance_than_ipw_with_good_outcome_models():
    _, t, y, mu0, mu1, _ = simulate()
    e = propensity(t)
    assert aipw_pseudo(y, t, e, mu0, mu1).var() < ipw_pseudo(y, t, e).var()


# --- policies ---------------------------------------------------------------------------------------------------


def test_budget_count_is_robust_to_float_error():
    assert budget_count(0.3, 12_800) == 3_840
    assert budget_count(0.1, 64_000) == 6_400
    assert budget_count(0.0, 100) == 0
    assert budget_count(1.0, 7) == 7
    with pytest.raises(ValueError):
        budget_count(1.2, 10)


def test_budget_applies_within_each_fold():
    """D47: every fold emails floor(b * n_k), even when one fold's scores are all higher."""
    rng = np.random.default_rng(0)
    folds = np.repeat(np.arange(5), [100, 200, 300, 400, 500])
    scores = rng.normal(size=folds.size) + folds * 10  # fold 4 dominates a pooled ranking
    chosen = top_share_policy(scores, 0.3, folds)
    for k, n_k in enumerate([100, 200, 300, 400, 500]):
        assert chosen[folds == k].sum() == budget_count(0.3, n_k)
        top = np.sort(scores[folds == k])[::-1][: budget_count(0.3, n_k)]
        assert set(scores[(folds == k) & chosen]) == set(top)


def test_guardrail_never_emails_a_non_positive_uplift():
    tau_hat = np.array([3.0, 2.0, 0.5, 0.0, -1.0, -2.0, 0.0, 1.0, -0.5, 4.0])
    chosen = uplift_policy(tau_hat, 1.0)
    assert (tau_hat[chosen] > 0).all()
    assert chosen.sum() == 5
    # Within the budget, it is the top of the ranking
    assert set(tau_hat[uplift_policy(tau_hat, 0.2)]) == {4.0, 3.0}


def test_response_policy_has_no_guardrail():
    scores = -np.arange(10, dtype=float)  # all non-positive
    assert top_share_policy(scores, 0.3).sum() == 3
    assert uplift_policy(scores, 0.3).sum() == 0


def test_ties_are_broken_by_a_fixed_permutation_not_file_order():
    scores = np.zeros(1_000)
    order = rank_order(scores)
    assert not np.array_equal(order[:100], np.arange(100))
    np.testing.assert_array_equal(order, rank_order(scores))  # fixed seed: reproducible
    chosen = top_share_policy(scores, 0.1)
    assert chosen.sum() == 100
    assert chosen[:500].sum() not in (0, 100)  # spread across the file, not the first rows


def test_ranking_rejects_nan():
    with pytest.raises(ValueError):
        rank_order([1.0, np.nan])


# --- Qini ------------------------------------------------------------------------------------------------------


def test_qini_curve_ends_at_the_value_of_emailing_everyone():
    x, t, y, mu0, mu1, _ = simulate(10_000)
    gamma = aipw_pseudo(y, t, propensity(t), mu0, mu1)
    q, g = qini_curve(x, gamma, folds=np.arange(x.size) % 5)
    assert g[0] == 0
    assert g[-1] == pytest.approx(gamma.mean())
    assert q[50] == pytest.approx(0.5)


def test_qini_matches_the_policy_value_at_each_budget():
    """Without a guardrail, G(b) is the value of emailing the top b of each fold."""
    x, t, y, mu0, mu1, _ = simulate(10_000)
    gamma = aipw_pseudo(y, t, propensity(t), mu0, mu1)
    folds = np.arange(x.size) % 5
    q, g = qini_curve(x, gamma, folds)
    for i in (10, 30, 50):
        assert g[i] == pytest.approx(policy_value(top_share_policy(x, q[i], folds), gamma))


def test_qini_coefficient_rewards_a_good_ranking():
    x, t, y, mu0, mu1, _ = simulate()
    gamma = aipw_pseudo(y, t, propensity(t), mu0, mu1)
    good = qini_coefficient(x, gamma)
    reversed_ = qini_coefficient(-x, gamma)
    noise = qini_coefficient(np.random.default_rng(5).normal(size=x.size), gamma)
    assert good > 0.1 > abs(noise)
    assert reversed_ < -0.1
    # Oracle area: E over q of [G(q) - q*G(1)] for tau ~ U(-1, 1) is 1/6
    assert good == pytest.approx(1 / 6, abs=0.02)
    assert auuc(x, gamma) == pytest.approx(good + gamma.mean() / 2, abs=1e-9)


# --- paired bootstrap -------------------------------------------------------------------------------------------


def _bootstrap_inputs(n=4_000):
    x, t, y, mu0, mu1, _ = simulate(n)
    gamma = aipw_pseudo(y, t, propensity(t), mu0, mu1)
    return x, t, gamma


def test_a_policy_compared_with_itself_has_a_zero_interval():
    x, t, gamma = _bootstrap_inputs()
    pi = (x > 0).astype(float)
    _, diffs = paired_bootstrap(gamma, {"a": pi, "b": pi.copy()}, t, [("a", "b")], n_boot=200)
    iv = diffs[("a", "b")]
    assert (iv.estimate, iv.low, iv.high) == (0.0, 0.0, 0.0)


def test_random_policy_is_a_fraction_of_email_everyone_in_every_resample():
    """pi = b for everyone: paired, so random - everyone = (b - 1) * everyone, resample by resample."""
    x, t, gamma = _bootstrap_inputs()
    pols = {"everyone": np.ones(x.size), "random": np.full(x.size, 0.3)}
    values, diffs = paired_bootstrap(gamma, pols, t, [("random", "everyone")], n_boot=300)
    ev, iv = values["everyone"], diffs[("random", "everyone")]
    assert iv.estimate == pytest.approx(-0.7 * ev.estimate)
    assert sorted([iv.low, iv.high]) == pytest.approx(sorted([-0.7 * ev.low, -0.7 * ev.high]))


def test_bootstrap_depends_on_the_seed_only():
    """D18: the result must not change with the batch size."""
    x, t, gamma = _bootstrap_inputs()
    pols = {"a": (x > 0).astype(float), "b": np.ones(x.size)}
    run = [paired_bootstrap(gamma, pols, t, [("a", "b")], n_boot=150, batch=b) for b in (7, 50, 150)]
    assert run[0] == run[1] == run[2]
    other = paired_bootstrap(gamma, pols, t, [("a", "b")], n_boot=150, seed=1)
    assert other != run[0]


def test_bootstrap_rejects_unknown_comparisons():
    x, t, gamma = _bootstrap_inputs(200)
    with pytest.raises(KeyError):
        paired_bootstrap(gamma, {"a": np.ones(x.size)}, t, [("a", "zzz")], n_boot=10)


# --- the real data: reproduce the Phase 0 report ------------------------------------------------------------------

DATA = Path(__file__).resolve().parents[1] / "data" / "raw" / "hillstorm_no_indices.csv.gz"


@pytest.mark.slow
@pytest.mark.skipif(not DATA.exists(), reason="needs `make data`")
def test_email_everyone_reproduces_the_preliminary_check():
    """Under D40, the IPW value of emailing everyone is the pooled uplift in reports/preliminary_check.md."""
    from uplift_targeting.config import customer_profit, load_economics
    from uplift_targeting.data.hillstrom import load

    df = load(DATA)
    t = df["emailed"].to_numpy().astype(int)
    e = propensity(t)
    assert e == pytest.approx(42_694 / 64_000)
    econ = load_economics()
    everyone = np.ones(t.size)
    for rate, expected in ((0.10, -0.046), (0.0, 0.079)):
        profit = customer_profit(df["spend"].to_numpy(), t.astype(bool), econ.with_discount(rate))
        assert round(policy_value(everyone, ipw_pseudo(profit, t, e)), 3) == expected
    conv = policy_value(everyone, ipw_pseudo(df["conversion"].to_numpy(), t, e))
    assert round(100 * conv, 2) == 0.50


# --- the bootstrap with more than two groups (D57) --------------------------------------------------------------


def test_naming_the_two_groups_changes_nothing():
    _, t, y, *_ = simulate(3_000)
    gamma = ipw_pseudo(y, t, propensity(t))
    policies = {"all": np.ones(3_000), "half": np.arange(3_000) % 2}
    pairs = [("all", "half")]
    groups = [np.flatnonzero(t == 0), np.flatnonzero(t == 1)]
    old = paired_bootstrap(gamma, policies, t, pairs, n_boot=50)
    assert paired_bootstrap(gamma, policies, None, pairs, n_boot=50, groups=groups) == old


def test_each_group_is_resampled_on_its_own():
    """With one value per group and fixed group sizes, no resample can change the mean."""
    label = np.repeat([0, 1, 2], [50, 80, 70])
    gamma = np.array([1.0, -4.0, 9.0])[label]
    policies = {"all": np.ones(200)}
    three = [np.flatnonzero(label == g) for g in range(3)]
    values, _ = paired_bootstrap(gamma, policies, None, n_boot=100, groups=three)
    assert values["all"].high - values["all"].low < 1e-12
    two = [three[0], np.concatenate(three[1:])]
    values, _ = paired_bootstrap(gamma, policies, None, n_boot=100, groups=two)
    assert values["all"].high - values["all"].low > 0.1


def test_the_groups_do_not_share_a_random_stream():
    """Three mirrored groups: on one shared stream, every resample would cancel out exactly."""
    x = np.random.default_rng(0).normal(0, 1, 100)
    gamma = np.concatenate([x, x, -2 * x])
    groups = [np.arange(100) + 100 * g for g in range(3)]
    values, _ = paired_bootstrap(gamma, {"all": np.ones(300)}, None, n_boot=100, groups=groups)
    assert values["all"].high - values["all"].low > 0.1


@pytest.mark.parametrize("groups", [[[0, 1], [1, 2, 3]], [[0, 1], [2]], [[0, 1, 2, 3], []]])
def test_groups_must_hold_every_customer_once(groups):
    with pytest.raises(ValueError, match="group"):
        paired_bootstrap(np.ones(4), {"all": np.ones(4)}, None, n_boot=5, groups=[np.array(g, int) for g in groups])
