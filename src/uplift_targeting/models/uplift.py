"""The seven uplift learners of the protocol (ADR 0003 §4; D49, D90).

Each one learns tau(x), what an email changes for a customer like x, from the training customers it is given. All but
one score it in dollars of profit. Class transformation scores the change in the purchase rate.

`fit_learner` is the only way in. It returns a model that scores any customers, and reports the rows its fits used, so
the selection log records what happened. Nothing here values a policy or compares learners: that is nested selection.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import NamedTuple, Protocol

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from uplift_targeting.evaluate.policy_value import aipw_pseudo, propensity
from uplift_targeting.models.fitting import Fitted, check_rows, fit
from uplift_targeting.models.forest import FOREST_GRID, fit_forest
from uplift_targeting.models.lgbm import GRID, classifier, regressor
from uplift_targeting.models.outcome import OutcomeModels, fit_outcome_models

TREATMENT = "emailed"  # the S-learner's extra column
N_NESTED = 2  # the DR-learner's folds inside the training customers


class Uplift(Protocol):
    """What every learner returns."""

    @property
    def rows(self) -> np.ndarray:
        """The file row numbers its fits used, sorted: what the selection log records."""

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        """The predicted uplift of every customer in X."""


class Training(NamedTuple):
    """The checked inputs: every customer in file order, and the rows a learner may use."""

    X: pd.DataFrame
    profit: np.ndarray
    bought: np.ndarray
    emailed: np.ndarray
    rows: np.ndarray
    e: float  # the known propensity: the share emailed in the whole file (D40)
    seed: int

    def group(self, emailed: bool) -> np.ndarray:
        return self.rows[self.emailed[self.rows] == emailed]


def _union(*parts: np.ndarray) -> np.ndarray:
    return np.unique(np.concatenate(parts))


# --- S, T and X ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SLearner:
    """One model of profit, with the email as a feature: tau(x) = f(x, emailed) - f(x, not emailed)."""

    model: Fitted

    @property
    def rows(self) -> np.ndarray:
        return self.model.rows

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return self.model.predict(X.assign(**{TREATMENT: 1.0})) - self.model.predict(X.assign(**{TREATMENT: 0.0}))


def _fit_s(t: Training, row: str) -> SLearner:
    X = t.X.assign(**{TREATMENT: t.emailed.astype(float)})
    return SLearner(fit(regressor(row, t.seed), X, t.profit, t.rows))


def _fit_arms(t: Training, row: str) -> OutcomeModels:
    """One model of profit per group, on the same grid row."""
    return OutcomeModels(*(fit(regressor(row, t.seed), t.X, t.profit, t.group(emailed)) for emailed in (False, True)))


@dataclass(frozen=True)
class TLearner:
    """One model of profit per group: tau(x) = mu1(x) - mu0(x)."""

    arms: OutcomeModels

    @property
    def rows(self) -> np.ndarray:
        return self.arms.rows

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        mu0, mu1 = self.arms.predict(X)
        return mu1 - mu0


def _fit_t(t: Training, row: str) -> TLearner:
    return TLearner(_fit_arms(t, row))


@dataclass(frozen=True)
class XLearner:
    """Künzel et al.: impute each customer's effect from the other group's model, learn it per group, then mix.

    tau(x) = e * tau0(x) + (1 - e) * tau1(x). tau0 is learned from customers who weren't emailed. It gets the weight e
    because it rests on mu1, and with most customers emailed, mu1 is the better model.
    """

    arms: OutcomeModels
    effect0: Fitted
    effect1: Fitted
    e: float

    @property
    def rows(self) -> np.ndarray:
        return _union(self.arms.rows, self.effect0.rows, self.effect1.rows)

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return self.e * self.effect0.predict(X) + (1 - self.e) * self.effect1.predict(X)


def _fit_x(t: Training, row: str) -> XLearner:
    arms = _fit_arms(t, row)  # the same fits as the T-learner's on this row
    quiet, mailed = t.group(False), t.group(True)
    imputed = np.full(len(t.X), np.nan)  # stays missing outside the rows, so `fit` would refuse a stray customer
    imputed[quiet] = arms.mu1.predict(t.X.iloc[quiet]) - t.profit[quiet]
    imputed[mailed] = t.profit[mailed] - arms.mu0.predict(t.X.iloc[mailed])
    effect0, effect1 = (fit(regressor(row, t.seed), t.X, imputed, group) for group in (quiet, mailed))
    return XLearner(arms, effect0, effect1, t.e)


# --- learners that turn the problem into one regression or classification ---------------------------------------------


@dataclass(frozen=True)
class PseudoOutcomeLearner:
    """One regression on a value built so that its average, among customers like x, is tau(x)."""

    model: Fitted
    rows: np.ndarray

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return self.model.predict(X)


def _fit_transformed_outcome(t: Training, row: str) -> PseudoOutcomeLearner:
    z = t.profit * np.where(t.emailed, 1 / t.e, -1 / (1 - t.e))
    model = fit(regressor(row, t.seed), t.X, z, t.rows)
    return PseudoOutcomeLearner(model, model.rows)


@dataclass(frozen=True)
class ClassTransformation:
    """Classify "emailed and bought, or not emailed and didn't buy": tau(x) = 2 P(Z = 1 | x) - 1, on purchases."""

    model: Fitted

    @property
    def rows(self) -> np.ndarray:
        return self.model.rows

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return 2 * self.model.predict(X) - 1


def _fit_class_transformation(t: Training, row: str) -> ClassTransformation:
    z = (t.emailed == (t.bought == 1)).astype(int)
    # The method assumes half the customers are emailed: these weights make both groups count the same
    weight = np.where(t.emailed, 1 / (2 * t.e), 1 / (2 * (1 - t.e)))
    return ClassTransformation(fit(classifier(row, t.seed), t.X, z, t.rows, sample_weight=weight))


class Nested(NamedTuple):
    mu0: np.ndarray  # one value per customer, missing outside the training rows
    mu1: np.ndarray
    rows: np.ndarray


def _nested(t: Training) -> Nested:
    mu0, mu1 = np.full(len(t.X), np.nan), np.full(len(t.X), np.nan)
    groups = 2 * t.emailed[t.rows] + t.bought[t.rows]
    used = []
    splitter = StratifiedKFold(N_NESTED, shuffle=True, random_state=t.seed)
    for one, other in splitter.split(groups, groups):
        models = fit_outcome_models(t.X, t.profit, t.emailed, t.rows[one], "profit", t.seed)
        scored = t.rows[other]
        mu0[scored], mu1[scored] = models.predict(t.X.iloc[scored])
        used.append(models.rows)
    return Nested(mu0, mu1, _union(*used))


def nested_outcome_predictions(X, profit, bought, emailed, rows, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """The DR-learner's mu0 and mu1: for each customer in `rows`, from models that never saw that customer."""
    nested = _nested(_check(X, profit, bought, emailed, rows, seed))
    return nested.mu0, nested.mu1


def _fit_dr(t: Training, row: str) -> PseudoOutcomeLearner:
    nested = _nested(t)
    gamma = aipw_pseudo(t.profit, t.emailed, t.e, nested.mu0, nested.mu1)
    model = fit(regressor(row, t.seed), t.X, gamma, t.rows)
    return PseudoOutcomeLearner(model, _union(nested.rows, model.rows))


def _fit_causal_forest(t: Training, row: str) -> Uplift:
    return fit_forest(row, t.X, t.profit, t.emailed, t.rows, t.e, t.seed)


# --- the way in -----------------------------------------------------------------------------------------------------

_FITS = {
    "S": _fit_s,
    "T": _fit_t,
    "TO": _fit_transformed_outcome,
    "CT": _fit_class_transformation,
    "X": _fit_x,
    "DR": _fit_dr,
    "CF": _fit_causal_forest,
}
# Simplest first: among candidates within one standard error of the best, the first one is chosen (ADR 0003 §3)
LEARNERS = tuple(_FITS)
GRIDS: Mapping[str, Mapping[str, Mapping]] = MappingProxyType(
    {learner: FOREST_GRID if learner == "CF" else GRID for learner in LEARNERS}
)


def _check(X: pd.DataFrame, profit, bought, emailed, rows, seed: int) -> Training:
    profit, bought, emailed = (np.asarray(values) for values in (profit, bought, emailed))
    if not profit.shape == bought.shape == emailed.shape == (len(X),):
        raise ValueError("profit, bought and emailed must have one value per customer in X")
    if TREATMENT in X.columns:
        raise ValueError(f"X has a column named {TREATMENT!r}: the treatment is never a feature")
    if not np.isin(emailed, (0, 1)).all():
        raise ValueError("emailed must be True or False (or 1 or 0) for every customer")
    if not np.isin(bought, (0, 1)).all():
        raise ValueError("bought must be 0 or 1 for every customer")
    emailed = emailed.astype(bool)
    rows = check_rows(rows, len(X))
    if np.unique(emailed[rows]).size < 2:
        raise ValueError("rows must include both emailed customers and customers who weren't")
    if not np.isfinite(profit[rows]).all():
        raise ValueError("every profit in rows must be a finite number")
    return Training(X, profit, bought, emailed, rows, propensity(emailed), seed)


def fit_learner(learner: str, row: str, X: pd.DataFrame, profit, bought, emailed, rows, seed: int) -> Uplift:
    """Fit one learner, on one row of its grid, to the customers in `rows`.

    X, profit, bought, emailed: every customer, in file order. `emailed` also gives the known propensity (D40), so it
        must be the whole file. Outcomes outside `rows` are never used.
    rows: the training customers, as file row numbers (positions in X, not index labels).
    seed: the outer fold seed (ADR 0003 §4).
    """
    if learner not in _FITS:
        raise ValueError(f"unknown learner {learner!r}: ADR 0003 fixes {list(LEARNERS)}")
    if row not in GRIDS[learner]:
        raise ValueError(f"unknown grid row {row!r} for {learner}: ADR 0003 fixes {list(GRIDS[learner])}")
    return _FITS[learner](_check(X, profit, bought, emailed, rows, seed), row)
