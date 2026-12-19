"""Bootstrap confidence intervals for differences in means between two randomised groups."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Interval:
    estimate: float
    low: float
    high: float

    def excludes_zero(self) -> bool:
        return self.low > 0 or self.high < 0


def diff_in_means(
    treated, control, n_boot: int = 2000, seed: int = 0, level: float = 0.95, batch: int = 200
) -> Interval:
    """Mean(treated) - mean(control), with a percentile bootstrap interval.

    Each group is resampled with replacement on its own, as the arms were randomised separately.
    """
    treated = np.asarray(treated, dtype=float)
    control = np.asarray(control, dtype=float)
    if treated.size == 0 or control.size == 0:
        raise ValueError("both groups need at least one value")
    # One stream per group, so the result depends on the seed only, never on the batch size
    rng_t, rng_c = (np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(2))
    diffs = np.empty(n_boot)
    for start in range(0, n_boot, batch):  # batches keep memory small on large groups
        k = min(batch, n_boot - start)
        t = treated[rng_t.integers(0, treated.size, size=(k, treated.size))].mean(axis=1)
        c = control[rng_c.integers(0, control.size, size=(k, control.size))].mean(axis=1)
        diffs[start : start + k] = t - c
    tail = (1 - level) / 2 * 100
    low, high = np.percentile(diffs, [tail, 100 - tail])
    return Interval(float(treated.mean() - control.mean()), float(low), float(high))
