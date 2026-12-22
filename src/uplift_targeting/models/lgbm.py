"""The LightGBM settings every model in this project shares (ADR 0003 §4; D49, D74).

The grid and the common settings are frozen with the protocol: change them only with a new ADR. Every LightGBM model is
built by `regressor` or `classifier`, so no model can run on other settings by accident.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from lightgbm import LGBMClassifier, LGBMRegressor


def _row(num_leaves: int, min_child_samples: int, n_estimators: int) -> Mapping[str, int]:
    return MappingProxyType(
        {"num_leaves": num_leaves, "min_child_samples": min_child_samples, "n_estimators": n_estimators}
    )


# Simplest first: among rows within one standard error of the best, the first one is chosen (ADR 0003 §3)
GRID: Mapping[str, Mapping[str, int]] = MappingProxyType(
    {
        "G1": _row(7, 200, 100),
        "G2": _row(7, 200, 300),
        "G3": _row(15, 200, 200),
        "G4": _row(15, 800, 200),
        "G5": _row(31, 400, 100),
        "G6": _row(31, 400, 300),
    }
)
COMMON = MappingProxyType(
    {
        "learning_rate": 0.05,
        "subsample": 0.8,
        "subsample_freq": 1,
        "colsample_bytree": 0.8,
        "deterministic": True,
    }
)
# How a fit runs, not what it learns: one thread and one histogram method, so a rerun gives the same numbers (D74)
RUN = MappingProxyType({"n_jobs": 1, "force_row_wise": True, "verbose": -1})


def settings(row: str, seed: int) -> dict:
    """Every setting of one grid row, as a new dict. `seed` is the outer fold seed (ADR 0003 §4)."""
    if row not in GRID:
        raise ValueError(f"unknown grid row {row!r}: ADR 0003 fixes {list(GRID)}")
    return {**GRID[row], **COMMON, **RUN, "random_state": seed}


def regressor(row: str, seed: int) -> LGBMRegressor:
    return LGBMRegressor(**settings(row, seed))


def classifier(row: str, seed: int) -> LGBMClassifier:
    return LGBMClassifier(**settings(row, seed))
