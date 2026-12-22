"""The AIPW outcome models (ADR 0003 §5, D50): one fixed configuration, one model per group, only the rows given."""

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.features.build import build_features
from uplift_targeting.models.lgbm import classifier, regressor
from uplift_targeting.models.outcome import fit_outcome_models


@pytest.fixture(scope="module")
def data():
    """X, a money outcome, a 0/1 outcome, who was emailed, and the training rows (four fifths, in no order)."""
    rng = np.random.default_rng(0)
    n = 4_000
    X = pd.DataFrame(rng.normal(size=(n, 3)), columns=["a", "b", "c"])
    treated = rng.random(n) < 2 / 3
    money = X["a"].to_numpy() + 10 * treated + rng.normal(size=n)
    bought = (rng.random(n) < np.where(treated, 0.4, 0.1)).astype(int)
    return X, money, bought, treated, rng.permutation(n)[: 4 * n // 5]


def test_each_group_gets_its_own_model(data):
    X, money, bought, treated, rows = data
    mu0, mu1 = fit_outcome_models(X, money, treated, rows, "profit", seed=0).predict(X)
    assert mu0.mean() == pytest.approx(0, abs=0.2)
    assert mu1.mean() == pytest.approx(10, abs=0.2)
    mu0, mu1 = fit_outcome_models(X, bought, treated, rows, "conversion", seed=0).predict(X)
    assert mu0.mean() == pytest.approx(0.1, abs=0.03)
    assert mu1.mean() == pytest.approx(0.4, abs=0.03)


@pytest.mark.parametrize("kind", ["profit", "conversion"])
def test_the_models_are_row_g3_of_the_right_type(data, kind):
    X, money, bought, treated, rows = data
    y = money if kind == "profit" else bought
    fitted = fit_outcome_models(X, y, treated, rows, kind, seed=2).predict(X)
    for group, mu in enumerate(fitted):
        used = np.sort(rows[treated[rows] == group])
        if kind == "profit":
            expected = regressor("G3", 2).fit(X.iloc[used], y[used]).predict(X)
        else:
            expected = classifier("G3", 2).fit(X.iloc[used], y[used]).predict_proba(X)[:, 1]
        np.testing.assert_array_equal(mu, expected)


@pytest.mark.parametrize("kind", ["profit", "conversion"])
def test_outcomes_outside_the_rows_change_nothing(data, kind):
    """The behaviour the leak guard's log only claims."""
    X, money, bought, treated, rows = data
    y = money if kind == "profit" else bought
    outside = np.setdiff1d(np.arange(len(y)), rows)
    changed = y.copy()
    changed[outside] = 1 - changed[outside]
    before = fit_outcome_models(X, y, treated, rows, kind, seed=0).predict(X)
    after = fit_outcome_models(X, changed, treated, rows, kind, seed=0).predict(X)
    assert [mu.tobytes() for mu in before] == [mu.tobytes() for mu in after]


def test_one_groups_outcomes_do_not_touch_the_other_groups_model(data):
    X, money, _, treated, rows = data
    before = fit_outcome_models(X, money, treated, rows, "profit", seed=0).predict(X)
    after = fit_outcome_models(X, np.where(treated, -money, money), treated, rows, "profit", seed=0).predict(X)
    assert before[0].tobytes() == after[0].tobytes()
    assert before[1].tobytes() != after[1].tobytes()


def test_the_rows_it_reports_are_the_rows_it_was_given(data):
    X, money, _, treated, rows = data
    models = fit_outcome_models(X, money, treated, rows, "profit", seed=0)
    assert models.rows.tolist() == sorted(rows.tolist())


def test_the_order_of_the_rows_changes_nothing(data):
    """LightGBM samples rows by position, and the log is sorted, so it would hide a different order (D82)."""
    X, money, _, treated, rows = data
    before = fit_outcome_models(X, money, treated, rows, "profit", seed=0).predict(X)
    after = fit_outcome_models(X, money, treated, rows[::-1], "profit", seed=0).predict(X)
    assert [mu.tobytes() for mu in before] == [mu.tobytes() for mu in after]


@pytest.mark.parametrize("columns", [["c", "b", "a"], ["a", "b"], ["a", "b", "z"]])
def test_other_columns_than_it_was_fitted_on_are_refused(data, columns):
    X, money, _, treated, rows = data
    models = fit_outcome_models(X, money, treated, rows, "profit", seed=0)
    with pytest.raises(ValueError, match="columns"):
        models.predict(X.rename(columns={"c": "z"} if "z" in columns else {})[columns])


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_a_missing_or_infinite_outcome_is_refused(data, bad):
    X, money, _, treated, rows = data
    broken = money.copy()
    broken[rows[7]] = bad
    with pytest.raises(ValueError, match="finite"):
        fit_outcome_models(X, broken, treated, rows, "profit", seed=0)


def test_rows_are_positions_not_index_labels(data):
    X, money, _, treated, rows = data
    relabelled = X.set_axis(X.index[::-1])
    before = fit_outcome_models(X, money, treated, rows, "profit", seed=0).predict(X)
    after = fit_outcome_models(relabelled, money, treated, rows, "profit", seed=0).predict(relabelled)
    assert [mu.tobytes() for mu in before] == [mu.tobytes() for mu in after]


def test_it_fits_the_projects_features(campaign):
    X = build_features(campaign)
    models = fit_outcome_models(X, campaign["conversion"], campaign["emailed"], np.arange(2_400), "conversion", seed=0)
    for mu in models.predict(X.iloc[2_400:]):
        assert mu.shape == (600,)
        assert ((mu >= 0) & (mu <= 1)).all()


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (np.ones(4_000, dtype=bool), "row numbers"),
        ([0.0, 1.0, 2.0], "row numbers"),
        ([0, 1, 1, 2], "more than once"),
        ([-1, 0, 1], "outside"),
        ([0, 4_000], "outside"),
    ],
)
def test_bad_rows_are_refused(data, rows, message):
    X, money, _, treated, _ = data
    with pytest.raises(ValueError, match=message):
        fit_outcome_models(X, money, treated, rows, "profit", seed=0)


def test_inputs_that_would_fit_the_wrong_thing_are_refused(data):
    X, money, bought, treated, rows = data
    with pytest.raises(ValueError, match="kind"):
        fit_outcome_models(X, money, treated, rows, "spend", seed=0)
    with pytest.raises(ValueError, match="0 or 1"):
        fit_outcome_models(X, money, treated, rows, "conversion", seed=0)
    with pytest.raises(ValueError, match="one value per customer"):
        fit_outcome_models(X, money[rows], treated, rows, "profit", seed=0)
    with pytest.raises(ValueError, match="treated"):
        fit_outcome_models(X, money, treated + 1, rows, "profit", seed=0)
    with pytest.raises(ValueError, match="not emailed"):
        fit_outcome_models(X, money, treated, rows[treated[rows]], "profit", seed=0)
    with pytest.raises(ValueError, match="emailed.*both"):
        fit_outcome_models(X, np.where(treated, 0, bought), treated, rows, "conversion", seed=0)
