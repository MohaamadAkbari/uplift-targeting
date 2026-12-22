"""Every model is fitted on named rows, in one order, on numbers, and predicts on the columns it was fitted on (D82)."""

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.models.fitting import fit
from uplift_targeting.models.lgbm import classifier, regressor

RNG = np.random.default_rng(0)
N = 2_000
X = pd.DataFrame(RNG.normal(size=(N, 3)), columns=["a", "b", "c"])
MONEY = X["a"].to_numpy() + RNG.normal(size=N)
BOUGHT = (MONEY > 1).astype(int)
ROWS = RNG.permutation(N)[:1_500]


@pytest.mark.parametrize(("make", "y"), [(regressor, MONEY), (classifier, BOUGHT)])
def test_the_order_of_the_rows_changes_nothing(make, y):
    one, other = (fit(make("G1", 0), X, y, rows) for rows in (ROWS, ROWS[::-1]))
    assert one.predict(X).tobytes() == other.predict(X).tobytes()
    assert one.rows.tolist() == other.rows.tolist() == sorted(ROWS.tolist())


def test_a_classifier_predicts_the_probability_of_buying():
    p = fit(classifier("G1", 0), X, BOUGHT, ROWS).predict(X)
    assert ((p > 0) & (p < 1)).all()
    assert p[BOUGHT == 1].mean() > p[BOUGHT == 0].mean()


@pytest.mark.parametrize("columns", [["b", "a", "c"], ["a", "b"]])
def test_other_columns_are_refused(columns):
    with pytest.raises(ValueError, match="columns"):
        fit(regressor("G1", 0), X, MONEY, ROWS).predict(X[columns])


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_only_the_outcomes_in_rows_must_be_finite(bad):
    y = MONEY.copy()
    y[np.setdiff1d(np.arange(N), ROWS)] = bad
    fit(regressor("G1", 0), X, y, ROWS)
    y[ROWS[0]] = bad
    with pytest.raises(ValueError, match="finite"):
        fit(regressor("G1", 0), X, y, ROWS)


@pytest.mark.parametrize("y", [MONEY, np.zeros(N), 2 * BOUGHT])
def test_a_classifier_needs_buyers_and_non_buyers(y):
    with pytest.raises(ValueError, match="0 or 1"):
        fit(classifier("G1", 0), X, y, ROWS)
