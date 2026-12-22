"""The outcome models behind AIPW: mu0(x) for customers not emailed, mu1(x) for emailed ones (ADR 0003 §5, D50).

One fixed configuration, grid row G3, never tuned. A poor model can't bias AIPW here, because the propensity is known;
it can only make it noisier. What matters is that no model sees a customer it predicts for, so the caller names the
training rows and the fitted pair reports the ones it used.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier, LGBMRegressor

from uplift_targeting.models.lgbm import classifier, regressor

ROW = "G3"
KINDS = ("profit", "conversion")


class OutcomeModels(NamedTuple):
    mu0: LGBMRegressor | LGBMClassifier
    mu1: LGBMRegressor | LGBMClassifier
    rows: np.ndarray  # the file row numbers passed to the two fits, sorted: what the selection log records

    def predict(self, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """(mu0, mu1) for every row of X: dollars for profit, a probability for conversion."""
        return _predict(self.mu0, X), _predict(self.mu1, X)


def _predict(model, X: pd.DataFrame) -> np.ndarray:
    return model.predict_proba(X)[:, 1] if isinstance(model, LGBMClassifier) else model.predict(X)


def _check_rows(rows, n: int) -> np.ndarray:
    rows = np.asarray(rows)
    if rows.ndim != 1 or not np.issubdtype(rows.dtype, np.integer):
        raise ValueError("rows must be a list of row numbers, not a mask or fractions")
    if rows.size and (rows.min() < 0 or rows.max() >= n):
        raise ValueError(f"rows has a row number outside 0-{n - 1}")
    if np.unique(rows).size != rows.size:
        raise ValueError("rows lists a customer more than once")
    return rows


def fit_outcome_models(X: pd.DataFrame, y, treated, rows, kind: str, seed: int) -> OutcomeModels:
    """Fit mu0 and mu1 on the customers in `rows`, each on its own group.

    X, y, treated: every customer, in file order.
    rows: the training customers, as file row numbers (positions in X, not index labels).
    kind: "profit" fits regressors, "conversion" fits classifiers.
    seed: the outer fold seed (ADR 0003 §4).
    """
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}: use one of {KINDS}")
    y = np.asarray(y)
    treated = np.asarray(treated)
    if not y.shape == treated.shape == (len(X),):
        raise ValueError("y and treated must have one value per customer in X")
    if not np.isin(treated, (0, 1)).all():
        raise ValueError("treated must be True or False (or 1 or 0) for every customer")
    if kind == "conversion" and not np.isin(y, (0, 1)).all():
        raise ValueError("a conversion outcome must be 0 or 1")
    rows = _check_rows(rows, len(X))

    make = regressor if kind == "profit" else classifier
    models, used = [], []
    for group, name in ((0, "not emailed"), (1, "emailed")):
        group_rows = rows[treated[rows] == group]
        if group_rows.size == 0:
            raise ValueError(f"rows has no customers who were {name}")
        if kind == "conversion" and np.unique(y[group_rows]).size < 2:
            raise ValueError(f"the {name} customers in rows must include both buyers and non-buyers")
        models.append(make(ROW, seed).fit(X.iloc[group_rows], y[group_rows]))
        used.append(group_rows)
    return OutcomeModels(models[0], models[1], np.sort(np.concatenate(used)))
