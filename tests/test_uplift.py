"""The seven uplift learners (ADR 0003 §4, D90), on an invented campaign where the true uplift is known."""

import subprocess
import sys
from typing import NamedTuple

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.evaluate.policy_value import aipw_pseudo
from uplift_targeting.models.fitting import fit
from uplift_targeting.models.forest import FOREST_GRID, causal_forest, fit_forest
from uplift_targeting.models.lgbm import regressor
from uplift_targeting.models.outcome import fit_outcome_models
from uplift_targeting.models.uplift import GRIDS, LEARNERS, fit_learner, nested_outcome_predictions

N = 12_000  # the smallest size at which every learner's simplest grid row can still split
SEED = 3  # not 0, so a learner that ignores the seed shows
BASKET, EMAIL_COST = 20.0, 0.1

# Typed here from ADR 0003 §4 and D90, not imported: the order breaks ties, so it matters
ADR_LEARNERS = ["S", "T", "TO", "CT", "X", "DR", "CF"]
ADR_FOREST = {
    "F1": (400, 0.2),
    "F2": (400, 0.45),
    "F3": (100, 0.2),
    "F4": (100, 0.45),
    "F5": (20, 0.2),
    "F6": (20, 0.45),
}


class Campaign(NamedTuple):
    X: pd.DataFrame
    profit: np.ndarray
    bought: np.ndarray
    emailed: np.ndarray
    rows: np.ndarray  # the training customers, in no order
    responds: np.ndarray  # the email raises their purchase rate from 5% to 50%
    sure: np.ndarray  # they buy at 50% with or without it: a response model likes them, an uplift model must not


def make_campaign() -> Campaign:
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(size=(N, 3)), columns=["a", "b", "c"])
    responds = (X["a"] > 0).to_numpy()
    sure = ~responds & (X["b"] > 0).to_numpy()
    emailed = rng.random(N) < 2 / 3
    bought = (rng.random(N) < np.where(sure | (responds & emailed), 0.5, 0.05)).astype(int)
    profit = BASKET * bought - EMAIL_COST * emailed
    return Campaign(X, profit, bought, emailed, rng.permutation(N)[: 5 * N // 6], responds, sure)


@pytest.fixture(scope="module")
def campaign() -> Campaign:
    return make_campaign()


def simplest(learner: str) -> str:
    return next(iter(GRIDS[learner]))


def run(learner: str, c: Campaign, **changes):
    c = c._replace(**changes)
    return fit_learner(learner, simplest(learner), c.X, c.profit, c.bought, c.emailed, c.rows, SEED)


@pytest.fixture(scope="module")
def fitted(campaign):
    """Each learner fitted once, on its simplest grid row."""
    return {learner: run(learner, campaign) for learner in LEARNERS}


# --- all seven learners -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_customers_who_respond_score_higher_and_swapping_the_groups_reverses_it(learner, campaign, fitted):
    c = campaign
    held = np.setdiff1d(np.arange(N), c.rows)
    tau = fitted[learner].predict(c.X.iloc[held])
    responds = c.responds[held]
    assert np.quantile(tau[responds], 0.1) > np.quantile(tau[~responds], 0.9)

    # The other group is now "emailed", so the same customers show the opposite effect, and e becomes 1 - e
    reversed_tau = run(learner, c, emailed=~c.emailed).predict(c.X.iloc[held])
    assert np.quantile(reversed_tau[responds], 0.9) < np.quantile(reversed_tau[~responds], 0.1)


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_the_scores_are_the_right_size(learner, campaign, fitted):
    """Dollars per customer, except for class transformation, which scores the change in the purchase rate."""
    c = campaign
    held = np.setdiff1d(np.arange(N), c.rows)
    tau = fitted[learner].predict(c.X.iloc[held])
    unit, cost = (1.0, 0.0) if learner == "CT" else (BASKET, EMAIL_COST)
    assert tau[c.responds[held]].mean() == pytest.approx(0.45 * unit - cost, abs=0.09 * unit)
    assert tau[c.sure[held]].mean() == pytest.approx(-cost, abs=0.09 * unit)


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_the_order_of_the_rows_changes_nothing(learner, campaign, fitted):
    again = run(learner, campaign, rows=campaign.rows[::-1])
    assert again.predict(campaign.X).tobytes() == fitted[learner].predict(campaign.X).tobytes()


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_two_runs_are_identical(learner, campaign, fitted):
    again = run(learner, campaign)
    assert again.predict(campaign.X).tobytes() == fitted[learner].predict(campaign.X).tobytes()


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_outcomes_outside_the_rows_change_nothing(learner, campaign, fitted):
    """The behaviour the leak guard's log only claims."""
    c = campaign
    outside = np.setdiff1d(np.arange(N), c.rows)
    bought, profit = c.bought.copy(), c.profit.copy()
    bought[outside] = 1 - bought[outside]
    profit[outside] = -99 * profit[outside] + 7
    again = run(learner, c, bought=bought, profit=profit)
    assert again.predict(c.X).tobytes() == fitted[learner].predict(c.X).tobytes()


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_the_rows_it_reports_are_the_rows_it_was_given(learner, campaign, fitted):
    assert fitted[learner].rows.tolist() == sorted(campaign.rows.tolist())


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_other_columns_are_refused(learner, campaign, fitted):
    with pytest.raises(ValueError, match="columns"):
        fitted[learner].predict(campaign.X[["b", "a", "c"]])


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_the_seed_reaches_the_model(learner, campaign, fitted):
    """Seeds 1-4 measure how much the result moves (ADR 0003 §9), so no learner may quietly keep one seed."""
    c = campaign
    other = fit_learner(learner, simplest(learner), c.X, c.profit, c.bought, c.emailed, c.rows, SEED + 1)
    assert not np.array_equal(other.predict(c.X), fitted[learner].predict(c.X))


# --- one learner at a time --------------------------------------------------------------------------------------


def test_s_learner_adds_the_treatment_as_the_last_column(campaign, fitted):
    assert fitted["S"].model.columns == ("a", "b", "c", "emailed")
    assert list(campaign.X.columns) == ["a", "b", "c"]  # the caller's matrix is untouched


def test_x_learner_starts_from_the_t_learners_models(campaign, fitted):
    x, t = (fitted[name].arms.predict(campaign.X) for name in ("X", "T"))
    assert [mu.tobytes() for mu in x] == [mu.tobytes() for mu in t]


def test_x_learner_puts_weight_e_on_the_effect_learned_from_customers_not_emailed(campaign, fitted):
    c, x = campaign, fitted["X"]
    e = c.emailed.mean()
    mu0, mu1 = x.arms.predict(c.X)
    quiet, mailed = (np.sort(c.rows[c.emailed[c.rows] == group]) for group in (False, True))
    tau0 = fit(regressor("G1", SEED), c.X, mu1 - c.profit, quiet).predict(c.X)
    tau1 = fit(regressor("G1", SEED), c.X, c.profit - mu0, mailed).predict(c.X)
    np.testing.assert_allclose(x.predict(c.X), e * tau0 + (1 - e) * tau1, rtol=1e-12)


def test_dr_learners_nested_predictions_never_use_the_customers_own_profit(campaign):
    c = campaign
    before = nested_outcome_predictions(c.X, c.profit, c.bought, c.emailed, c.rows, SEED)
    for customer in c.rows[:3]:
        profit = c.profit.copy()
        profit[customer] += 1_000  # the purchase stays the same, because it sets the nested folds
        after = nested_outcome_predictions(c.X, profit, c.bought, c.emailed, c.rows, SEED)
        assert [mu[customer] for mu in after] == [mu[customer] for mu in before]
        assert any(not np.array_equal(b, a, equal_nan=True) for b, a in zip(before, after, strict=True))


def test_dr_learner_regresses_the_aipw_pseudo_outcome(campaign, fitted):
    """Rebuilt here from ADR 0003 §4: two nested folds, G3 outcome models, then the grid row on the pseudo-outcome."""
    from sklearn.model_selection import StratifiedKFold

    c = campaign
    rows = np.sort(c.rows)
    gamma = np.full(N, np.nan)
    groups = 2 * c.emailed[rows] + c.bought[rows]
    for one, other in StratifiedKFold(2, shuffle=True, random_state=SEED).split(rows, groups):
        mu0, mu1 = fit_outcome_models(c.X, c.profit, c.emailed, rows[one], "profit", SEED).predict(c.X)
        gamma[rows[other]] = aipw_pseudo(c.profit, c.emailed, c.emailed.mean(), mu0, mu1)[rows[other]]
    expected = fit(regressor("G1", SEED), c.X, gamma, rows).predict(c.X)
    np.testing.assert_allclose(fitted["DR"].predict(c.X), expected, rtol=1e-9)


# --- settings ---------------------------------------------------------------------------------------------------


def test_the_learners_and_grids_are_the_protocols_simplest_first():
    assert list(LEARNERS) == ADR_LEARNERS
    assert {row: tuple(values.values()) for row, values in FOREST_GRID.items()} == ADR_FOREST
    assert list(FOREST_GRID) == list(ADR_FOREST)
    assert {learner: list(grid) for learner, grid in GRIDS.items()} == {
        **{learner: ["G1", "G2", "G3", "G4", "G5", "G6"] for learner in ADR_LEARNERS[:-1]},
        "CF": list(ADR_FOREST),
    }


@pytest.mark.parametrize("row", ADR_FOREST)
def test_the_forests_settings(row):
    forest = causal_forest(row, e=0.6671, seed=7)
    assert (forest.min_samples_leaf, forest.max_samples) == ADR_FOREST[row]
    assert (forest.n_estimators, forest.random_state, forest.n_jobs) == (500, 7, 1)  # one thread (D91)
    assert forest.discrete_treatment and forest.cv == 2 and forest.honest
    assert forest.model_y.get_params() == regressor("G3", 7).get_params()


def test_the_forest_is_given_the_known_propensity(campaign, fitted):
    models = [model for repeat in fitted["CF"].forest.models_t for model in repeat]
    assert len(models) == 2  # one per internal fold
    for model in models:
        assert np.unique(model.predict_proba(campaign.X.to_numpy()), axis=0).tolist() == [
            [1 - campaign.emailed.mean(), campaign.emailed.mean()]
        ]


def test_the_forest_sorts_its_own_rows(campaign, fitted):
    c = campaign
    forest = fit_forest("F1", c.X, c.profit, c.emailed, np.sort(c.rows)[::-1], c.emailed.mean(), SEED)
    assert forest.rows.tolist() == sorted(c.rows.tolist())
    assert forest.predict(c.X).tobytes() == fitted["CF"].predict(c.X).tobytes()


def test_only_the_forest_needs_econml():
    """EconML is an extra (D89): if another learner wins, scoring must work without it."""
    code = "import sys, uplift_targeting.models.uplift; sys.exit('econml' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_every_learner_uses_the_grid_row_it_is_given(campaign):
    c = campaign
    for learner in ADR_LEARNERS[:-1]:
        one, other = (
            fit_learner(learner, row, c.X, c.profit, c.bought, c.emailed, c.rows, SEED).predict(c.X[:50])
            for row in ("G1", "G5")
        )
        assert not np.array_equal(one, other)


# --- refusals ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("learner", ADR_LEARNERS)
def test_a_missing_profit_among_the_rows_is_refused(learner, campaign):
    profit = campaign.profit.copy()
    profit[campaign.rows[0]] = np.nan
    with pytest.raises(ValueError, match="finite"):
        run(learner, campaign, profit=profit)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"emailed": np.ones(N, dtype=bool)}, "both"),
        ({"emailed": np.full(N, 0.5)}, "emailed"),
        ({"bought": np.full(N, 2)}, "0 or 1"),
        ({"bought": np.zeros(N - 1)}, "one value per customer"),
        ({"profit": np.zeros(N - 1)}, "one value per customer"),
        ({"rows": np.ones(N, dtype=bool)}, "row numbers"),
        ({"rows": np.array([1, 1, 2])}, "more than once"),
    ],
)
def test_bad_input_is_refused(changes, message, campaign):
    with pytest.raises(ValueError, match=message):
        run("S", campaign, **changes)


def test_a_feature_named_emailed_is_refused(campaign):
    with pytest.raises(ValueError, match="treatment"):
        run("T", campaign, X=campaign.X.assign(emailed=campaign.emailed))


@pytest.mark.parametrize(("learner", "row"), [("R", "G1"), ("S", "F1"), ("CF", "G1")])
def test_an_unknown_learner_or_row_is_refused(learner, row, campaign):
    c = campaign
    with pytest.raises(ValueError, match="unknown"):
        fit_learner(learner, row, c.X, c.profit, c.bought, c.emailed, c.rows, SEED)
