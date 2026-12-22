"""Fit a model on named rows, and keep what the fit used (D82).

Every model of the project is fitted through `fit`. It closes three gaps that a selection log can't show: the order of
the rows (LightGBM samples them by position), outcomes that aren't numbers, and columns in another order at prediction.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier, LGBMRegressor


@dataclass(frozen=True)
class Fitted:
    model: LGBMRegressor | LGBMClassifier
    rows: np.ndarray  # the file row numbers passed to the fit, sorted: what the selection log records
    columns: tuple

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        """One prediction per row of X: the outcome for a regressor, P(outcome = 1) for a classifier."""
        if tuple(X.columns) != self.columns:
            raise ValueError(f"X must have the columns the model was fitted on, in that order: {list(self.columns)}")
        if isinstance(self.model, LGBMClassifier):
            return self.model.predict_proba(X)[:, 1]
        return self.model.predict(X)


def check_rows(rows, n: int) -> np.ndarray:
    """The row numbers, sorted. Refuses a mask, fractions, repeats and rows that don't exist."""
    rows = np.asarray(rows)
    if rows.ndim != 1 or not np.issubdtype(rows.dtype, np.integer):
        raise ValueError("rows must be a list of row numbers, not a mask or fractions")
    if rows.size and (rows.min() < 0 or rows.max() >= n):
        raise ValueError(f"rows has a row number outside 0-{n - 1}")
    if np.unique(rows).size != rows.size:
        raise ValueError("rows lists a customer more than once")
    return np.sort(rows)


def fit(model: LGBMRegressor | LGBMClassifier, X: pd.DataFrame, y, rows) -> Fitted:
    """Fit `model` on the customers in `rows`: file row numbers, so positions in X and y, not index labels."""
    y = np.asarray(y)
    if y.shape != (len(X),):
        raise ValueError("y must have one value per customer in X")
    rows = check_rows(rows, len(X))
    target = y[rows]
    if not np.isfinite(target).all():
        raise ValueError("every outcome in rows must be a finite number")
    if isinstance(model, LGBMClassifier) and np.unique(target).tolist() != [0, 1]:
        raise ValueError("a classifier's outcomes must be 0 or 1, with both among the customers in rows")
    return Fitted(model.fit(X.iloc[rows], target), rows, tuple(X.columns))
