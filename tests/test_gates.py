"""The judge's numbers (ADR 0003 §6-9, ADR 0004; D85, D109, D110), on invented campaigns."""

import json

import numpy as np
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import SEEDS, outer_folds
from uplift_targeting.evaluate import gates
from uplift_targeting.evaluate.gates import Inputs, SeedInputs, dollar_folds, measure, ranking_weights
from uplift_targeting.evaluate.judge_fits import capped_outcome_models
from uplift_targeting.evaluate.policy_value import (
    aipw_pseudo,
    auuc,
    ipw_pseudo,
    paired_bootstrap,
    policy_value,
    propensity,
    qini_coefficient,
    qini_curve,
    top_share_policy,
    uplift_policy,
)
from uplift_targeting.models import response

ECON = load_economics()
CHOICES = ("TO-G2", "S-G3", "S-G2", "S-G2", "CT-G1")


@pytest.fixture(scope="module")
def inputs():
    from conftest import make_buying_campaign

    df = make_buying_campaign(3_000)
    seeds = {}
    for seed in SEEDS:
        folds = outer_folds(df, seed)
        tau = np.random.default_rng(1000 + seed).normal(0, 0.05, len(df))
        seeds[seed] = SeedInputs(folds, tau, response.cross_fit(df, folds, seed, ECON))
    capped = capped_outcome_models(df, seeds[0].folds, seeds[0].response.logs, ECON)
    no_discount = np.random.default_rng(7).normal(0.01, 0.05, len(df))
    return Inputs(df, ECON, seeds, CHOICES, no_discount, capped)


@pytest.fixture(scope="module")
def results(inputs):
    return measure(inputs, n_boot=200)


def by_hand(inputs, outcome="profit", estimator="AIPW", budget=0.3, seed=0, tau=None):
    df, run = inputs.df, inputs.seeds[seed]
    emailed = df["emailed"].to_numpy()
    e, y = propensity(emailed), response.outcomes(df, ECON)[outcome]
    gamma = aipw_pseudo(y, emailed, e, *run.response.mu[outcome]) if estimator == "AIPW" else ipw_pseudo(y, emailed, e)
    tau = run.tau if tau is None else tau
    up = uplift_policy(tau, budget, run.folds)
    resp = top_share_policy(run.response.response, budget, run.folds)
    return policy_value(up, gamma), policy_value(resp, gamma), budget * gamma.mean(), gamma.mean(), up.mean()


def check(block, expected):
    up, resp, random, everyone, share = expected
    values, differences = block["values"], block["differences"]
    assert np.allclose(
        [values[name][0] for name in ("uplift", "response", "random", "everyone")], [up, resp, random, everyone]
    )
    assert np.allclose(
        [differences[name][0] for name in ("response", "random", "everyone")], [up - resp, up - random, up - everyone]
    )
    assert block["share_emailed"]["uplift"] == pytest.approx(share)
    for estimate, low, high in [*values.values(), *differences.values()]:
        assert low <= estimate <= high


def test_every_gate_is_the_right_policy_on_the_right_outcome(inputs, results):
    check(results["main"]["profit"]["AIPW"], by_hand(inputs))
    check(results["main"]["profit"]["IPW"], by_hand(inputs, estimator="IPW"))
    check(results["main"]["conversion"]["AIPW"], by_hand(inputs, "conversion"))
    assert list(results["budgets"]) == ["10%", "20%", "50%"]
    for name, budget in {"10%": 0.1, "20%": 0.2, "50%": 0.5}.items():
        check(results["budgets"][name]["profit"], by_hand(inputs, budget=budget))
        check(results["budgets"][name]["conversion"], by_hand(inputs, "conversion", budget=budget))
    zero = inputs.tau_no_discount
    check(results["no_discount"]["profit"], by_hand(inputs, "profit_no_discount", tau=zero))
    check(results["no_discount"]["conversion"], by_hand(inputs, "conversion", tau=zero))
    assert list(results["seeds"]) == ["0", "1", "2", "3", "4"]
    for seed in SEEDS:
        check(results["seeds"][str(seed)], by_hand(inputs, seed=seed))


def test_the_bootstrap_seeds_change_the_interval_only(results):
    main = results["main"]["profit"]["AIPW"]
    assert list(results["bootstrap_seeds"]) == ["1", "2", "3", "4"]
    for block in results["bootstrap_seeds"].values():
        assert block["differences"]["response"][0] == main["differences"]["response"][0]
        assert block["differences"]["response"][1:] != main["differences"]["response"][1:]


def test_the_capped_gates_use_capped_profit_and_the_same_policies(inputs, results):
    from uplift_targeting.evaluate.judge_fits import capped_profit

    emailed, run = inputs.df["emailed"].to_numpy(), inputs.seeds[0]
    gamma = aipw_pseudo(capped_profit(inputs.df, ECON), emailed, propensity(emailed), *inputs.mu_capped)
    up = uplift_policy(run.tau, 0.3, run.folds)
    assert results["capped"]["AIPW"]["values"]["uplift"][0] == pytest.approx(policy_value(up, gamma))
    assert results["capped"]["AIPW"]["values"]["uplift"] != results["main"]["profit"]["AIPW"]["values"]["uplift"]
    gamma = ipw_pseudo(capped_profit(inputs.df, ECON), emailed, propensity(emailed))
    assert results["capped"]["IPW"]["values"]["uplift"][0] == pytest.approx(policy_value(up, gamma))


def test_overlap_is_the_share_of_the_response_policy_that_uplift_also_emails(inputs, results):
    run = inputs.seeds[0]
    up, resp = uplift_policy(run.tau, 0.3, run.folds), top_share_policy(run.response.response, 0.3, run.folds)
    assert results["overlap"] == pytest.approx((up & resp).sum() / resp.sum())


def test_the_qini_shortcut_gives_the_protocols_curve_and_coefficient(inputs):
    run = inputs.seeds[0]
    emailed = inputs.df["emailed"].to_numpy()
    gamma = np.random.default_rng(0).normal(0.1, 5, emailed.size)
    weights = ranking_weights(run.tau, run.folds)
    values, _ = paired_bootstrap(gamma, weights, emailed, n_boot=5)
    grid, curve = qini_curve(run.tau, gamma, run.folds)
    assert np.allclose([values[f"q{i}"].estimate for i in range(len(grid))], curve)
    assert values["qini"].estimate == pytest.approx(qini_coefficient(run.tau, gamma, run.folds), abs=1e-12)
    assert values["auuc"].estimate == pytest.approx(auuc(run.tau, gamma, run.folds), abs=1e-12)


def test_uplift_at_k_is_the_mean_per_targeted_customer(inputs, results):
    run, emailed = inputs.seeds[0], inputs.df["emailed"].to_numpy()
    y = response.outcomes(inputs.df, ECON)["profit"]
    gamma = aipw_pseudo(y, emailed, propensity(emailed), *run.response.mu["profit"])
    for k in ("10%", "20%", "30%", "50%"):
        top = top_share_policy(run.tau, float(k[:-1]) / 100, run.folds)
        assert results["curves"]["profit"]["uplift"]["at_k"][k][0] == pytest.approx(gamma[top].mean())


def test_calibration_leaves_out_the_folds_scored_on_purchases(inputs, results):
    """D110: a class transformation score is a purchase rate, so it can't be compared with dollars."""
    assert dollar_folds(CHOICES) == [0, 1, 2, 3]
    table = results["calibration"]
    assert table["folds"] == [0, 1, 2, 3]
    run, emailed = inputs.seeds[0], inputs.df["emailed"].to_numpy()
    kept = run.folds != 4
    assert sum(row["customers"] for row in table["deciles"]) == kept.sum()
    scores = [row["mean_score"] for row in table["deciles"]]
    assert len(scores) == 10 and scores == sorted(scores, reverse=True)  # decile 1 is the highest
    y = response.outcomes(inputs.df, ECON)["profit"]
    gamma = aipw_pseudo(y, emailed, propensity(emailed), *run.response.mu["profit"])
    total = sum(row["customers"] * row["value"][0] for row in table["deciles"])
    assert total == pytest.approx(gamma[kept].sum())


def test_no_calibration_when_every_fold_is_scored_on_purchases(inputs):
    table = measure(inputs._replace(choices=("CT-G1",) * 5), n_boot=5)["calibration"]
    assert table == {"folds": [], "deciles": []}


def test_the_numbers_survive_being_saved(results):
    assert json.loads(json.dumps(results)) == results


def test_the_protocols_settings_are_the_defaults(inputs, monkeypatch):
    seen = []
    real = gates.paired_bootstrap

    def spy(*args, **kwargs):
        seen.append((kwargs["n_boot"], kwargs["seed"]))
        return real(*args, **{**kwargs, "n_boot": 2})

    monkeypatch.setattr(gates, "paired_bootstrap", spy)
    measure(inputs)
    assert {n for n, _ in seen} == {2000}
    assert [seed for _, seed in seen if seed] == [1, 2, 3, 4]
