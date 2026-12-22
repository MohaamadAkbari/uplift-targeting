"""The causal forest (ADR 0003 §4; D90, D91), from EconML's `CausalForestDML`.

It predicts profit and the chance of an email from x, takes both predictions away, and grows trees on what is left.
Here the chance of an email is known, so it is given, not estimated. Every setting not named here is EconML's default,
which is why its version is pinned (D89).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin

from uplift_targeting.models.fitting import check_rows
from uplift_targeting.models.lgbm import regressor
from uplift_targeting.models.outcome import ROW

if TYPE_CHECKING:
    from econml.dml import CausalForestDML

N_TREES = 500


def _row(min_samples_leaf: int, max_samples: float) -> Mapping[str, float]:
    return MappingProxyType({"min_samples_leaf": min_samples_leaf, "max_samples": max_samples})


# Simplest first, like the LightGBM grid. The first three are D55's shorter grid
FOREST_GRID: Mapping[str, Mapping[str, float]] = MappingProxyType(
    {
        "F1": _row(400, 0.2),
        "F2": _row(400, 0.45),
        "F3": _row(100, 0.2),
        "F4": _row(100, 0.45),
        "F5": _row(20, 0.2),
        "F6": _row(20, 0.45),
    }
)


class KnownPropensity(ClassifierMixin, BaseEstimator):
    """A classifier that gives every customer the same known chance of an email, whatever it is fitted on (D40)."""

    def __init__(self, e: float = 0.5):
        self.e = e

    def fit(self, X, y, sample_weight=None):
        self.classes_ = np.unique(y)
        return self

    def predict_proba(self, X) -> np.ndarray:
        return np.tile([1 - self.e, self.e], (len(X), 1))

    def predict(self, X) -> np.ndarray:
        return self.classes_[self.predict_proba(X).argmax(axis=1)]


def causal_forest(row: str, e: float, seed: int) -> CausalForestDML:
    """The unfitted forest for one grid row."""
    if row not in FOREST_GRID:
        raise ValueError(f"unknown forest row {row!r}: ADR 0003 fixes {list(FOREST_GRID)}")
    from econml.dml import CausalForestDML  # here, so that the other learners work without EconML (D89)

    return CausalForestDML(
        model_y=regressor(ROW, seed),  # profit given x, for both groups together
        model_t=KnownPropensity(e),
        discrete_treatment=True,
        n_estimators=N_TREES,
        random_state=seed,
        n_jobs=1,  # on more threads, two identical runs differ in the last digit (D91)
        **FOREST_GRID[row],
    )


@dataclass(frozen=True)
class FittedForest:
    forest: CausalForestDML
    rows: np.ndarray  # the file row numbers passed to the fit, sorted
    columns: tuple

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        if tuple(X.columns) != self.columns:
            raise ValueError(f"X must have the columns the forest was fitted on, in that order: {list(self.columns)}")
        return self.forest.effect(X.to_numpy()).ravel()


def fit_forest(row: str, X: pd.DataFrame, profit, emailed, rows, e: float, seed: int) -> FittedForest:
    """Fit the forest on the customers in `rows`, under the same rules as `fitting.fit` (D82)."""
    rows = check_rows(rows, len(X))
    target = np.asarray(profit)[rows]
    if not np.isfinite(target).all():
        raise ValueError("every profit in rows must be a finite number")
    forest = causal_forest(row, e, seed)
    forest.fit(target, np.asarray(emailed)[rows].astype(int), X=X.iloc[rows].to_numpy())
    return FittedForest(forest, rows, tuple(X.columns))
