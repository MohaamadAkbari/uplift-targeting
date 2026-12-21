"""Data checks for the Hillstrom file (Phase 2): the contract, the randomisation gate, the spend profile, duplicates.

Rule for this module (D26, L5): nothing here relates an outcome to a feature. That would steer the models before they
are judged, and there is no untouched test set. The signatures enforce it: the balance functions take the features and
the arm, and the spend profile takes spend alone. Only the contract sees the whole frame, and it returns nothing.

The randomisation gate is four tests, each needing p >= 0.01 (D60, D69): the arm sizes, two joint F-tests that compare
averages, and a shuffle test that also sees patterns the averages hide. An AUC above 0.55 or a standardised difference
above 0.1 stops the project too, but those limits miss real faults on their own.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold

from uplift_targeting.data.hillstrom import CONTROL, EMAILS, N_ROWS, OUTCOMES
from uplift_targeting.features.build import CATEGORIES, FEATURES, FLAGS, REFERENCE_COLUMNS

P_MIN = 0.01  # each randomisation test (D60)
AUC_STOP = 0.55
SMD_STOP = 0.10
N_PERMUTATIONS = 200
SEED = 0

SPEND_CAP = 362.20  # USD: the 95th percentile of all buyers' spend, fixed by ADR 0004 (D61) and never recomputed

ARMS = (CONTROL, *EMAILS)
MENS, WOMENS = EMAILS
ANY_VS_NONE = "Any email vs none"
MENS_VS_WOMENS = "Men's vs women's email"
# Contrast -> (the arms in the first group, the arms in the second)
CONTRASTS = {
    ANY_VS_NONE: (EMAILS, (CONTROL,)),
    "Men's email vs none": ((MENS,), (CONTROL,)),
    "Women's email vs none": ((WOMENS,), (CONTROL,)),
    MENS_VS_WOMENS: ((MENS,), (WOMENS,)),
}
GATED_CONTRASTS = (ANY_VS_NONE, MENS_VS_WOMENS)  # these two cover every difference between the three arms


# --- the contract -----------------------------------------------------------------------------------------------


class ContractError(ValueError):
    """The data isn't what the protocol was written for."""


def check_contract(df: pd.DataFrame, n_rows: int = N_ROWS) -> None:
    """Raise ContractError, listing every broken rule, unless the frame is what the formulation describes (§2, §4)."""
    absent = [name for name in (*FEATURES, "arm", "emailed", *OUTCOMES) if name not in df.columns]
    if absent:
        raise ContractError(f"missing columns: {absent}")
    rules = {
        f"{n_rows:,} rows": len(df) == n_rows,
        "no missing values": not df.isna().any(axis=None),
        "recency is a whole number from 1 to 12": df["recency"].isin(range(1, 13)).all(),
        "history is above 0": (df["history"] > 0).all(),
        "history and spend are finite": np.isfinite(df[["history", "spend"]].to_numpy(dtype=float)).all(),
        "every customer bought men's or women's merchandise": ((df["mens"] == 1) | (df["womens"] == 1)).all(),
        "only the three known arms": df["arm"].isin(ARMS).all(),
        "emailed is true exactly outside the no-email arm": (df["emailed"] == (df["arm"] != CONTROL)).all(),
        "spend is never negative": (df["spend"] >= 0).all(),
        "spend is above 0 exactly when conversion is 1": ((df["spend"] > 0) == (df["conversion"] == 1)).all(),
        "every buyer visited": (df.loc[df["conversion"] == 1, "visit"] == 1).all(),
    }
    for name in (*FLAGS, "visit", "conversion"):
        rules[f"{name} is 0 or 1"] = df[name].isin((0, 1)).all()
    for name, levels in CATEGORIES.items():
        rules[f"{name} has only known categories"] = df[name].isin(levels).all()
    broken = [rule for rule, holds in rules.items() if not holds]
    if broken:
        raise ContractError(f"broken data rules: {'; '.join(broken)}")


# --- randomisation ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Test:
    statistic: float
    p_value: float

    __test__ = False  # a result, not a pytest class

    @property
    def passed(self) -> bool:
        return self.p_value >= P_MIN  # False for NaN: a test that can't be computed doesn't pass


@dataclass(frozen=True)
class ArmSizes:
    counts: dict[str, int]
    test: Test


@dataclass(frozen=True)
class Balance:
    differences: pd.DataFrame  # standardised mean differences: feature columns x contrasts
    tests: dict[str, Test]  # the joint F-tests of GATED_CONTRASTS

    def largest(self, contrast: str) -> float:
        return float(self.differences[contrast].abs().max())


@dataclass(frozen=True)
class Propensity:
    auc: float
    null: np.ndarray  # the AUC after each shuffle of `emailed`; empty if none were run

    @property
    def p_value(self) -> float:
        """How often a shuffle scores at least as high as the real assignment (D69).

        NaN if there are too few shuffles for the test ever to fail: the smallest p-value is 1 / (1 + shuffles).
        """
        smallest = 1 / (1 + self.null.size)
        if smallest >= P_MIN:
            return float("nan")
        return float(smallest * (1 + (self.null >= self.auc).sum()))

    @property
    def passed(self) -> bool:
        return self.p_value >= P_MIN  # False for NaN

    def null_interval(self) -> tuple[float, float] | None:
        """The central 95% of the shuffled AUCs."""
        if self.null.size == 0:
            return None
        low, high = np.percentile(self.null, [2.5, 97.5])
        return float(low), float(high)


def arm_sizes(arm) -> ArmSizes:
    """Chi-squared test of the three arm sizes against equal thirds (a sample-ratio mismatch check)."""
    arm = pd.Series(np.asarray(arm))
    counts = {name: int((arm == name).sum()) for name in ARMS}
    if sum(counts.values()) != arm.size:
        raise ValueError("unknown or missing arms")
    result = stats.chisquare(list(counts.values()))
    return ArmSizes(counts, Test(float(result.statistic), float(result.pvalue)))


def standardised_differences(first: pd.DataFrame, second: pd.DataFrame) -> pd.Series:
    """(mean of first - mean of second) / sqrt(the average of the two variances), per column.

    A column that doesn't vary inside either group gives 0 if the groups agree, and infinity if they don't.
    """
    spread = np.sqrt((first.var() + second.var()) / 2)
    gap = first.mean() - second.mean()
    # The mean of a constant like 29.99 is off by a rounding error, so compare with a tolerance, not with zero
    rounding = 1e-9 * (first.abs().max() + second.abs().max())
    separated = (np.sign(gap) * np.inf).where(gap.abs() > rounding, 0.0)
    return (gap / spread).where(spread > rounding, separated)


def joint_f_test(X: pd.DataFrame, group) -> Test:
    """Do the features, together, predict which group a customer is in? The overall F-test of a linear regression.

    It pools many small differences into one p-value, which no single standardised difference does.
    """
    y = np.asarray(group, dtype=float)
    A = X.drop(columns=[c for c in REFERENCE_COLUMNS if c in X.columns]).to_numpy(dtype=float)
    A = A - A.mean(axis=0)
    scale = A.std(axis=0)
    A = A[:, scale > 0] / scale[scale > 0]
    y = y - y.mean()
    beta, _, rank, _ = np.linalg.lstsq(A, y, rcond=None)
    fitted = A @ beta
    residual = y - fitted
    df_residual = y.size - rank - 1
    f = (fitted @ fitted / rank) / (residual @ residual / df_residual)
    return Test(float(f), float(stats.f.sf(f, rank, df_residual)))


def balance(X: pd.DataFrame, arm) -> Balance:
    """Standardised differences for every contrast, and the joint F-test for the two gated ones (D60)."""
    arm = np.asarray(arm)
    if len(X) != arm.size:
        raise ValueError("X and arm must have one row per customer")
    differences, tests = {}, {}
    for contrast, (first, second) in CONTRASTS.items():
        in_first, in_second = np.isin(arm, first), np.isin(arm, second)
        differences[contrast] = standardised_differences(X[in_first], X[in_second])
        if contrast in GATED_CONTRASTS:
            either = in_first | in_second
            tests[contrast] = joint_f_test(X[either], in_first[either])
    return Balance(pd.DataFrame(differences), tests)


def _cross_fitted_auc(X: np.ndarray, y: np.ndarray, seed: int) -> float:
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    aucs = []
    for train, test in folds.split(X, y):
        model = HistGradientBoostingClassifier(
            max_iter=100,
            max_leaf_nodes=7,
            min_samples_leaf=200,
            learning_rate=0.05,
            early_stopping=False,
            random_state=seed,
        )
        model.fit(X[train], y[train])
        aucs.append(roc_auc_score(y[test], model.predict_proba(X[test])[:, 1]))
    return float(np.mean(aucs))


def propensity_auc(X: pd.DataFrame, emailed, n_permutations: int = N_PERMUTATIONS, seed: int = SEED) -> Propensity:
    """Can a model tell who was emailed? Mean held-out AUC over 5 folds, with `emailed` real and shuffled (D62, D69).

    A diagnostic only: the policy-value estimators use the known propensity (D40), never this model.
    """
    values = X.to_numpy(dtype=float)
    y = np.asarray(emailed).astype(int)
    rng = np.random.default_rng(seed)
    null = [_cross_fitted_auc(values, rng.permutation(y), seed) for _ in range(n_permutations)]
    return Propensity(_cross_fitted_auc(values, y, seed), np.array(null))


@dataclass(frozen=True)
class Randomisation:
    sizes: ArmSizes
    balance: Balance
    propensity: Propensity

    @property
    def problems(self) -> list[str]:
        """Every reason to stop the project (D60, D69). Empty when the randomisation holds up."""
        found = []
        if not self.sizes.test.passed:
            found.append(f"arm sizes: p = {self.sizes.test.p_value:.2g}")
        for contrast, test in self.balance.tests.items():
            if not test.passed:
                found.append(f"joint balance, {contrast}: p = {test.p_value:.2g}")
        shuffles, p = self.propensity.null.size, self.propensity.p_value
        if np.isnan(p):
            found.append(f"shuffle test: {shuffles} shuffles are too few for it to fail")
        elif not self.propensity.passed:
            found.append(f"shuffle test, AUC {self.propensity.auc:.3f}: p = {p:.2g}")
        if not self.propensity.auc <= AUC_STOP:
            found.append(f"propensity AUC {self.propensity.auc:.3f} is above {AUC_STOP}")
        for contrast in CONTRASTS:
            largest = self.balance.largest(contrast)
            if not largest <= SMD_STOP:
                found.append(f"standardised difference {largest:.3f}, {contrast}, is above {SMD_STOP}")
        return found

    @property
    def passed(self) -> bool:
        return not self.problems


def check_randomisation(X: pd.DataFrame, arm, n_permutations: int = N_PERMUTATIONS, seed: int = SEED) -> Randomisation:
    """The whole gate, from the features and the arm alone."""
    sizes = arm_sizes(arm)
    emailed = np.asarray(arm) != CONTROL
    return Randomisation(sizes, balance(X, arm), propensity_auc(X, emailed, n_permutations, seed))


# --- spend and duplicates ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SpendProfile:
    buyers: int
    median: float
    p90: float
    p95: float
    p99: float
    maximum: float
    at_maximum: int  # buyers whose spend is exactly the maximum
    top_share: float  # the share of all spend held by the top 1% of buyers
    top_buyers: int  # how many buyers that is
    cap: float
    capped: int  # buyers above the cap
    removed_share: float  # the share of all spend the cap removes


def spend_profile(spend, cap: float = SPEND_CAP) -> SpendProfile:
    """The distribution of spend among all buyers, and what the ADR 0004 cap does to it.

    Pooled over the arms on purpose. The cap's effect by arm would reveal the capped uplift, which ADR 0004 allows only
    inside `make judge`.
    """
    spend = np.asarray(spend, dtype=float)
    bought = np.sort(spend[spend > 0])[::-1]
    if bought.size == 0:
        raise ValueError("nobody bought")
    p50, p90, p95, p99 = np.percentile(bought, [50, 90, 95, 99])
    top = int(np.ceil(0.01 * bought.size))
    total = bought.sum()
    return SpendProfile(
        buyers=bought.size,
        median=float(p50),
        p90=float(p90),
        p95=float(p95),
        p99=float(p99),
        maximum=float(bought[0]),
        at_maximum=int((bought == bought[0]).sum()),
        top_share=float(bought[:top].sum() / total),
        top_buyers=top,
        cap=cap,
        capped=int((bought > cap).sum()),
        removed_share=float(np.clip(bought - cap, 0, None).sum() / total),
    )


@dataclass(frozen=True)
class Duplicates:
    sharing: int  # customers whose feature row is identical to at least one other customer's
    minimum_history: float
    sharing_at_minimum: int  # of those, the ones at the minimum past-year spend


def duplicates(X: pd.DataFrame) -> Duplicates:
    """Customers with identical features. The file has no customer ID, so a copied row can't be told from two people."""
    sharing = X.duplicated(keep=False)
    minimum = X["history"].min()
    return Duplicates(int(sharing.sum()), float(minimum), int((sharing & (X["history"] == minimum)).sum()))
