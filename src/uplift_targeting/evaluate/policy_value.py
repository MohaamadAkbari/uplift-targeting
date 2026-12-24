"""Policy value on randomised data: pseudo-outcomes, policies, Qini curves and the paired bootstrap.

Implements docs/02_ml_formulation.md §5-7 and ADR 0003 §6-8. Every quantity is built on one per-customer
pseudo-outcome Gamma_i, whose mean over the customers a policy emails is that policy's incremental value against
emailing no one:

    dV(pi) = (1/n) * sum_i pi_i * Gamma_i

The propensity e is known by design: the observed share of customers emailed (D40). Decisions pi_i may be
fractional (a probability of emailing), so the random policy at budget b is simply pi = b for everyone.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from uplift_targeting.evaluate.bootstrap import Interval

TIE_SEED = 0  # ties in a score are broken by a fixed random permutation, never by file order (ADR 0003 §6)


# ---------------------------------------------------------------------------------------------------------------
# Pseudo-outcomes
# ---------------------------------------------------------------------------------------------------------------


def _as_treatment(treated) -> np.ndarray:
    t = np.asarray(treated)
    if not np.isin(t, (0, 1)).all():
        raise ValueError("treated must be 0/1 or boolean")
    return t.astype(float)


def propensity(treated) -> float:
    """The known propensity: the observed share treated (D40)."""
    t = _as_treatment(treated)
    e = float(t.mean())
    if not 0 < e < 1:
        raise ValueError("both arms need at least one customer")
    return e


def _check_e(e: float) -> None:
    if not 0 < e < 1:
        raise ValueError("e must be in (0, 1)")


def ipw_pseudo(y, treated, e: float) -> np.ndarray:
    """Gamma_i = T*Y/e - (1-T)*Y/(1-e). With e the observed share, mean(Gamma) is the difference in arm means."""
    _check_e(e)
    y = np.asarray(y, dtype=float)
    t = _as_treatment(treated)
    return t * y / e - (1 - t) * y / (1 - e)


def aipw_pseudo(y, treated, e: float, mu0, mu1) -> np.ndarray:
    """The doubly robust pseudo-outcome (D34).

    Gamma_i = mu1 - mu0 + T*(Y - mu1)/e - (1-T)*(Y - mu0)/(1-e), where mu0 and mu1 are outcome predictions from
    models that never saw customer i. Unbiased for any mu when e is known; a good mu lowers the variance.
    """
    _check_e(e)
    y = np.asarray(y, dtype=float)
    t = _as_treatment(treated)
    mu0 = np.asarray(mu0, dtype=float)
    mu1 = np.asarray(mu1, dtype=float)
    if not (y.shape == t.shape == mu0.shape == mu1.shape):
        raise ValueError("y, treated, mu0 and mu1 must have the same shape")
    return mu1 - mu0 + t * (y - mu1) / e - (1 - t) * (y - mu0) / (1 - e)


def policy_value(decisions, gamma) -> float:
    """Incremental value per eligible customer against emailing no one: mean of pi_i * Gamma_i."""
    pi = np.asarray(decisions, dtype=float)
    gamma = np.asarray(gamma, dtype=float)
    if pi.shape != gamma.shape:
        raise ValueError("decisions and gamma must have the same shape")
    return float(np.mean(pi * gamma))


# ---------------------------------------------------------------------------------------------------------------
# Policies within folds (ADR 0003 §6, D47)
# ---------------------------------------------------------------------------------------------------------------


def _groups(n: int, folds) -> list[np.ndarray]:
    if folds is None:
        return [np.arange(n)]
    folds = np.asarray(folds)
    if folds.shape != (n,):
        raise ValueError("folds must have one entry per customer")
    return [np.flatnonzero(folds == k) for k in np.unique(folds)]


def rank_order(scores, tie_seed: int = TIE_SEED) -> np.ndarray:
    """Positions sorted by score, highest first; ties broken by a fixed random permutation of the positions."""
    scores = np.asarray(scores, dtype=float)
    if np.isnan(scores).any():
        raise ValueError("scores contain NaN")
    tie_key = np.random.default_rng(tie_seed).permutation(scores.size)
    return np.lexsort((tie_key, -scores))


def budget_count(budget: float, n: int) -> int:
    """floor(budget * n), robust to float error (0.3 * 12,800 is 3,840, not 3,839)."""
    if not 0 <= budget <= 1:
        raise ValueError("budget must be in [0, 1]")
    return int(np.floor(budget * n + 1e-9))


def top_share_policy(scores, budget: float, folds=None, guardrail: bool = False, tie_seed: int = TIE_SEED):
    """Email the top floor(budget * n_k) customers of each fold k by score.

    With guardrail=True (the uplift policy, D07), customers whose score is not above zero are never emailed, so
    fewer than the budget may be. The response policy uses guardrail=False (D36). Returns a boolean array.
    """
    scores = np.asarray(scores, dtype=float)
    chosen = np.zeros(scores.size, dtype=bool)
    for idx in _groups(scores.size, folds):
        order = idx[rank_order(scores[idx], tie_seed)]
        top = order[: budget_count(budget, idx.size)]
        if guardrail:
            top = top[scores[top] > 0]
        chosen[top] = True
    return chosen


def uplift_policy(tau_hat, budget: float, folds=None, tie_seed: int = TIE_SEED):
    """The uplift policy: the top of each fold by predicted uplift, never emailing a non-positive one (D07)."""
    return top_share_policy(tau_hat, budget, folds, guardrail=True, tie_seed=tie_seed)


# ---------------------------------------------------------------------------------------------------------------
# Qini curve and coefficient (ADR 0003 §7)
# ---------------------------------------------------------------------------------------------------------------

Q_GRID = np.linspace(0.0, 1.0, 101)


def qini_curve(scores, gamma, folds=None, grid=Q_GRID, tie_seed: int = TIE_SEED):
    """G(q): (1/n) times the sum of Gamma over the top q*n_k of each fold, summed over folds (a fold-size-weighted
    average of the per-fold curves). No guardrail: it compares rankings. Returns (grid, G)."""
    scores = np.asarray(scores, dtype=float)
    gamma = np.asarray(gamma, dtype=float)
    if scores.shape != gamma.shape:
        raise ValueError("scores and gamma must have the same shape")
    grid = np.asarray(grid, dtype=float)
    total = np.zeros(grid.size)
    for idx in _groups(scores.size, folds):
        cum = np.concatenate([[0.0], np.cumsum(gamma[idx][rank_order(scores[idx], tie_seed)])])
        counts = np.array([budget_count(q, idx.size) for q in grid])
        total += cum[counts]
    return grid, total / scores.size


def qini_coefficient(scores, gamma, folds=None, grid=Q_GRID, tie_seed: int = TIE_SEED) -> float:
    """The trapezoid area between G(q) and the random line q * G(1), in value per customer."""
    q, g = qini_curve(scores, gamma, folds, grid, tie_seed)
    diff = g - q * g[-1]
    return float(np.sum((diff[1:] + diff[:-1]) / 2 * np.diff(q)))


def auuc(scores, gamma, folds=None, grid=Q_GRID, tie_seed: int = TIE_SEED) -> float:
    """The trapezoid area under G(q) itself."""
    q, g = qini_curve(scores, gamma, folds, grid, tie_seed)
    return float(np.sum((g[1:] + g[:-1]) / 2 * np.diff(q)))


# ---------------------------------------------------------------------------------------------------------------
# Paired bootstrap (ADR 0003 §8)
# ---------------------------------------------------------------------------------------------------------------


def _interval(estimate: float, draws: np.ndarray, level: float) -> Interval:
    tail = (1 - level) / 2 * 100
    low, high = np.percentile(draws, [tail, 100 - tail])
    return Interval(float(estimate), float(low), float(high))


def paired_bootstrap(
    gamma,
    policies: Mapping[str, np.ndarray],
    treated,
    comparisons: Sequence[tuple[str, str]] = (),
    n_boot: int = 2000,
    seed: int = 0,
    level: float = 0.95,
    batch: int = 50,
    groups: Sequence[np.ndarray] | None = None,
) -> tuple[dict[str, Interval], dict[tuple[str, str], Interval]]:
    """Intervals for every policy's value and for each difference (a - b), on the same resamples.

    Each arm is resampled on its own, with one random stream per arm spawned from the seed (D18), so the arm sizes
    stay fixed. Decisions and Gamma are fixed: nothing is refit or re-ranked, and both policies of a comparison see
    the same resampled customers. A resample is drawn as multinomial counts, which is the same distribution as
    drawing customers with replacement and keeps memory small. The result is the same for any batch size.

    groups: optionally, the row numbers of each group to resample on its own, instead of the two that `treated` gives.
        The per-email analysis has three: no email, men's and women's (D57).
    """
    gamma = np.asarray(gamma, dtype=float)
    if groups is None:
        t = _as_treatment(treated).astype(bool)
        if t.size != gamma.size:
            raise ValueError("policies, gamma and treated must have one entry per customer")
        groups = [np.flatnonzero(~t), np.flatnonzero(t)]
    elif not all(len(g) for g in groups) or not np.array_equal(np.sort(np.concatenate(groups)), np.arange(gamma.size)):
        raise ValueError("the groups must hold every customer exactly once, and none may be empty")
    names = list(policies)
    for a, b in comparisons:
        if a not in policies or b not in policies:
            raise KeyError(f"unknown policy in comparison {(a, b)}")
    contrib = np.vstack([np.asarray(policies[p], dtype=float) * gamma for p in names])  # (P, n)
    if contrib.shape[1] != gamma.size:
        raise ValueError("policies, gamma and treated must have one entry per customer")
    n = gamma.size
    streams = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(len(groups))]

    draws = np.zeros((n_boot, len(names)))
    for arm, rng in zip(groups, streams, strict=True):
        c = contrib[:, arm]
        probs = np.full(arm.size, 1.0 / arm.size)
        for start in range(0, n_boot, batch):
            k = min(batch, n_boot - start)
            counts = rng.multinomial(arm.size, probs, size=k)  # (k, n_arm)
            # One product per resample, always of the same shape. A batched product lets the maths library add in
            # an order that depends on the batch size and thread count, which changes the last digit (D18)
            for i in range(k):
                draws[start + i] += c @ counts[i]
    draws /= n

    estimates = contrib.mean(axis=1)
    values = {p: _interval(estimates[i], draws[:, i], level) for i, p in enumerate(names)}
    diffs = {}
    for a, b in comparisons:
        i, j = names.index(a), names.index(b)
        diffs[(a, b)] = _interval(estimates[i] - estimates[j], draws[:, i] - draws[:, j], level)
    return values, diffs
