"""The budget simulator (ADR 0005 §5, D123): measured values of the judged policy, on invented campaigns."""

import copy

import numpy as np
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import SEEDS, outer_folds
from uplift_targeting.evaluate.gates import Inputs, SeedInputs, measure
from uplift_targeting.evaluate.judge_fits import capped_outcome_models
from uplift_targeting.evaluate.policy_value import aipw_pseudo, policy_value, propensity, uplift_policy
from uplift_targeting.models import response
from uplift_targeting.policy.simulator import BUDGETS, SimulatorError, check_known, simulate

ECON = load_economics()


@pytest.fixture(scope="module")
def inputs():
    from conftest import make_buying_campaign

    df = make_buying_campaign(3_000)
    folds = outer_folds(df, 0)
    rng = np.random.default_rng(1)
    run = response.cross_fit(df, folds, 0, ECON)
    main = SeedInputs(folds, rng.normal(-0.01, 0.05, len(df)), run)
    capped = capped_outcome_models(df, folds, run.logs, ECON)
    return Inputs(df, ECON, dict.fromkeys(SEEDS, main), ["S-G1"] * 5, rng.normal(0.01, 0.05, len(df)), capped)


@pytest.fixture(scope="module")
def simulated(inputs):
    return simulate(inputs.df, inputs.seeds[0], inputs.tau_no_discount, ECON, n_boot=20)


@pytest.fixture(scope="module")
def evaluation(inputs):
    return measure(inputs, n_boot=20)


def test_the_budgets_are_adr_0005s(simulated):
    assert [f"{b:.0%}" for b in BUDGETS] == [f"{b}%" for b in range(5, 65, 5)]
    assert list(simulated) == ["10%", "0%"]
    for table in simulated.values():
        assert list(table["budgets"]) == [f"{b}%" for b in range(5, 65, 5)]


def test_each_value_is_the_right_policy_on_the_right_profit(inputs, simulated):
    df, run = inputs.df, inputs.seeds[0]
    emailed = df["emailed"].to_numpy()
    y = response.outcomes(df, ECON)
    cases = {"10%": ("profit", run.tau), "0%": ("profit_no_discount", inputs.tau_no_discount)}
    for discount, (outcome, tau) in cases.items():
        gamma = aipw_pseudo(y[outcome], emailed, propensity(emailed), *run.response.mu[outcome])
        value = {}
        for budget in BUDGETS:
            row = simulated[discount]["budgets"][f"{budget:.0%}"]
            policy = uplift_policy(tau, budget, run.folds)
            value[budget] = policy_value(policy, gamma)
            assert row["share_emailed"] == policy.mean()
            assert row["uplift"][0] == pytest.approx(value[budget], abs=1e-12)
            assert row["random"][0] == pytest.approx(budget * gamma.mean(), abs=1e-12)
        steps = simulated[discount]["steps"]
        assert len(steps) == 12
        assert steps["30% to 60%"][0] == pytest.approx(value[0.6] - value[0.3], abs=1e-12)
        assert steps["5% to 10%"][0] == pytest.approx(value[0.1] - value[0.05], abs=1e-12)


def test_the_guardrail_can_stop_the_policy_below_its_budget(simulated):
    shares = [row["share_emailed"] for row in simulated["10%"]["budgets"].values()]
    assert shares == sorted(shares) and shares[-1] < 0.5


def test_it_gives_the_judges_numbers_again(simulated, evaluation):
    check_known(simulated, evaluation)


@pytest.mark.parametrize("bound", [0, 1, 2])
@pytest.mark.parametrize("who", ["uplift", "random"])
@pytest.mark.parametrize(("discount", "budget"), [("10%", b) for b in ("10%", "20%", "30%", "50%")] + [("0%", "30%")])
def test_any_known_number_that_moves_is_refused(simulated, evaluation, discount, budget, who, bound):
    changed = copy.deepcopy(simulated)
    changed[discount]["budgets"][budget][who][bound] += 1e-8
    with pytest.raises(SimulatorError, match=f"{budget} budget, {discount} discount"):
        check_known(changed, evaluation)


def test_a_share_that_moves_or_a_missing_number_is_refused(simulated, evaluation):
    changed = copy.deepcopy(simulated)
    changed["10%"]["budgets"]["20%"]["share_emailed"] += 0.001
    with pytest.raises(SimulatorError):
        check_known(changed, evaluation)
    changed["10%"]["budgets"]["20%"]["share_emailed"] = float("nan")
    with pytest.raises(SimulatorError):
        check_known(changed, evaluation)


def test_only_the_known_budgets_can_be_run_first(inputs, evaluation):
    known = simulate(inputs.df, inputs.seeds[0], inputs.tau_no_discount, ECON, n_boot=20, known_only=True)
    assert list(known["10%"]["budgets"]) == ["10%", "20%", "30%", "50%"]
    assert list(known["0%"]["budgets"]) == ["30%"]
    check_known(known, evaluation)
