"""The outcome models behind AIPW: mu0(x) for customers not emailed, mu1(x) for emailed ones (ADR 0003 §5, D50).

One fixed configuration, grid row G3, never tuned. A poor model can't bias AIPW here, because the propensity is known;
it can only make it noisier. What matters is that no model sees a customer it predicts for, so the caller names the
training rows and the fitted pair reports the ones it used.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd

from uplift_targeting.models.fitting import Fitted, check_rows, fit
from uplift_targeting.models.lgbm import classifier, regressor

ROW = "G3"
KINDS = ("profit", "conversion")


class OutcomeModels(NamedTuple):
    mu0: Fitted
    mu1: Fitted

    @property
    def rows(self) -> np.ndarray:
        """The file row numbers passed to the two fits, sorted: what the selection log records."""
        return np.sort(np.concatenate([self.mu0.rows, self.mu1.rows]))

    def predict(self, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """(mu0, mu1) for every row of X: dollars for profit, a probability for conversion."""
        return self.mu0.predict(X), self.mu1.predict(X)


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
    rows = check_rows(rows, len(X))

    make = regressor if kind == "profit" else classifier
    models = []
    for group, name in ((0, "not emailed"), (1, "emailed")):
        group_rows = rows[treated[rows] == group]
        if group_rows.size == 0:
            raise ValueError(f"rows has no customers who were {name}")
        if kind == "conversion" and np.unique(y[group_rows]).size < 2:
            raise ValueError(f"the {name} customers in rows must include both buyers and non-buyers")
        models.append(fit(make(ROW, seed), X, y, group_rows))
    return OutcomeModels(*models)
