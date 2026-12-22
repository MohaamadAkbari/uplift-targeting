"""The paired one-standard-error rule that chooses every model (ADR 0003 §3; D45, D53, D76).

The response model is chosen with it on log-loss (lower is better), the uplift learners on the Qini coefficient (higher
is better).
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

ROUNDING = 1e-12  # relative to the largest score: far below any real difference, far above floating-point error


class Selection(NamedTuple):
    choice: int  # the row chosen: the simplest candidate within one standard error of the best
    best: int  # the row with the best mean
    mean_difference: np.ndarray  # per candidate: its mean score minus the best one's, in the score's own units
    standard_error: np.ndarray  # per candidate: of that paired difference


def one_standard_error(scores, *, higher_is_better: bool) -> Selection:
    """Choose a candidate from `scores`: one row per candidate, **simplest first**, one column per inner fold.

    Every candidate is compared with the best on the same folds, so a swing that all of them share cancels out. A
    candidate qualifies if it is worse than the best by at most sd(d) / sqrt(folds), where d is its per-fold differences
    and sd is the sample standard deviation (ddof=1, D76).
    """
    scores = np.asarray(scores, dtype=float)
    if scores.ndim != 2 or scores.shape[0] < 1 or scores.shape[1] < 2:
        raise ValueError(f"scores must be candidates x folds, with at least 2 folds; got shape {scores.shape}")
    if not np.isfinite(scores).all():
        raise ValueError("scores must all be finite: a candidate that failed in a fold can't be compared")

    means = scores.mean(axis=1)
    best = int(means.argmax() if higher_is_better else means.argmin())  # on a tie, the simplest
    difference = scores - scores[best]
    mean_difference = difference.mean(axis=1)
    standard_error = difference.std(axis=1, ddof=1) / np.sqrt(scores.shape[1])

    shortfall = -mean_difference if higher_is_better else mean_difference
    qualifies = shortfall <= standard_error + ROUNDING * np.abs(scores).max()
    return Selection(int(np.flatnonzero(qualifies)[0]), best, mean_difference, standard_error)
