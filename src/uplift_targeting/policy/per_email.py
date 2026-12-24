"""Which email to send: men's, women's or none (ADR 0005 §2-4; D02, D35, D120, D121).

**Descriptive only.** The data has already been judged on, so nothing here can confirm that a policy pays or change the
verdict. Two S-learners score each email against no email, on a grid row fixed before any of them was fitted. A policy
is valued with the three arms' observed shares.

Columns are always men's then women's. The outcome models have a column for no email in front.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from uplift_targeting.config import Economics
from uplift_targeting.data.checks import N_PERMUTATIONS, Propensity, propensity_auc
from uplift_targeting.data.folds import N_OUTER
from uplift_targeting.data.hillstrom import CONTROL, EMAILS
from uplift_targeting.evaluate.gates import N_BOOT
from uplift_targeting.evaluate.judge_guard import LeakError
from uplift_targeting.evaluate.policy_value import paired_bootstrap, uplift_policy
from uplift_targeting.features.build import build_features
from uplift_targeting.models.fitting import fit
from uplift_targeting.models.lgbm import regressor
from uplift_targeting.models.outcome import ROW as OUTCOME_ROW
from uplift_targeting.models.response import outcomes
from uplift_targeting.models.uplift import fit_learner
from uplift_targeting.policy.optimise import MENS, NO_EMAIL, rank_policy

CANDIDATE = ("S", "G4")  # the candidate chosen most often in Phase 5, so no result decided it (D120)
SEED = 0
ARMS = (CONTROL, *EMAILS)


class PerEmail(NamedTuple):
    scores: np.ndarray  # customers x (men's, women's): predicted profit of that email against none
    mu: np.ndarray  # customers x (none, men's, women's): predicted profit in each arm, for AIPW


def emails_look_alike(df: pd.DataFrame, n_permutations: int = N_PERMUTATIONS) -> Propensity:
    """The shuffle test: can a model tell who got which email? If it can, nothing per email is valued (D69)."""
    emailed = df["emailed"].to_numpy(dtype=bool)
    mens = (df["arm"].to_numpy() == EMAILS[0])[emailed]
    return propensity_auc(build_features(df)[emailed], mens, n_permutations, SEED)


def fit_per_email(df: pd.DataFrame, folds: np.ndarray, econ: Economics) -> PerEmail:
    """Cross-fitted scores and outcome models: no customer's own fold is ever used, and its outcomes are hidden."""
    folds = np.asarray(folds)
    X, arm, y = build_features(df), df["arm"].to_numpy(), outcomes(df, econ)
    scores, mu = np.full((len(df), len(EMAILS)), np.nan), np.full((len(df), len(ARMS)), np.nan)
    for k in range(N_OUTER):
        held, train = np.flatnonzero(folds == k), np.flatnonzero(folds != k)
        profit, bought = y["profit"].astype(float).copy(), y["conversion"].copy()
        profit[held], bought[held] = np.nan, 0
        X_held = X.iloc[held]
        with threadpool_limits(limits=1):
            for column, email in enumerate(EMAILS):
                rows = train[np.isin(arm[train], (CONTROL, email))]
                model = fit_learner(*CANDIDATE, X, profit, bought, arm == email, rows, SEED)
                if not np.array_equal(model.rows, rows):
                    raise LeakError(f"fold {k}, {email}: the model used other customers than its training rows")
                scores[held, column] = model.predict(X_held)
            for column, name in enumerate(ARMS):
                rows = train[arm[train] == name]
                mu[held, column] = fit(regressor(OUTCOME_ROW, SEED), X, profit, rows).predict(X_held)
    return PerEmail(scores, mu)


def arm_groups(df: pd.DataFrame) -> list[np.ndarray]:
    """The three arms, which the bootstrap resamples separately (D57): none, men's, women's."""
    arm = df["arm"].to_numpy()
    return [np.flatnonzero(arm == name) for name in ARMS]


def pseudo_outcomes(df: pd.DataFrame, mu: np.ndarray, econ: Economics) -> dict[str, np.ndarray]:
    """Gamma for each customer and email, by estimator: an email's value is its mean."""
    profit = outcomes(df, econ)["profit"]
    inside = [np.isin(np.arange(len(df)), rows) for rows in arm_groups(df)]
    shares = [member.mean() for member in inside]  # the observed arm shares are the known propensities (D40)

    def gamma(predicted: np.ndarray) -> np.ndarray:
        corrected = [
            predicted[:, a] + inside[a] * (profit - predicted[:, a]) / shares[a] for a in range(len(ARMS))
        ]  # each customer's estimated profit in each arm
        return np.column_stack([corrected[1] - corrected[0], corrected[2] - corrected[0]])

    return {"AIPW": gamma(np.asarray(mu, dtype=float)), "IPW": gamma(np.zeros((len(df), len(ARMS))))}


def value_per_email(
    df: pd.DataFrame,
    folds: np.ndarray,
    fitted: PerEmail,
    judged_scores: np.ndarray,
    econ: Economics,
    n_boot: int = N_BOOT,
) -> dict:
    """ADR 0005's six policies at the main budget, and *choice* minus each of the others. Intervals are plain lists."""
    budget = econ.budget_share
    decisions = rank_policy(fitted.scores, budget, folds)
    who, mens = decisions != NO_EMAIL, decisions == MENS
    judged = uplift_policy(judged_scores, budget, folds)
    result = {
        "share_emailed": float(who.mean()),
        "share_mens": float(mens[who].mean()) if who.any() else 0.0,
        "share_judged": float(judged.mean()),
    }
    for estimator, gamma in pseudo_outcomes(df, fitted.mu, econ).items():
        either = gamma.mean(axis=1)  # one of the two emails at random, 50/50
        contributions = {
            "choice": who * np.where(mens, gamma[:, 0], gamma[:, 1]),
            "same_random": who * either,
            "same_mens": who * gamma[:, 0],
            "same_womens": who * gamma[:, 1],
            "random_random": budget * either,
            "judged_random": judged * either,
        }
        pairs = [("choice", other) for other in contributions if other != "choice"]
        # Each contribution already holds its Gamma, so the bootstrap's own is 1 for everyone
        values, differences = paired_bootstrap(
            np.ones(len(df)), contributions, None, pairs, n_boot=n_boot, seed=SEED, groups=arm_groups(df)
        )
        result[estimator] = {
            "values": {name: [v.estimate, v.low, v.high] for name, v in values.items()},
            "differences": {other: [d.estimate, d.low, d.high] for (_, other), d in differences.items()},
        }
    return result
