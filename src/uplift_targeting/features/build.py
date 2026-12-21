"""The feature matrix: seven features in 11 fixed columns (docs/02_ml_formulation.md §4; D39, D63).

An allow-list. Columns are picked by name, so the treatment and the outcomes can't reach a model, whatever else the
frame holds. Categories are written here, not learned from the data, so every fold and every production batch gets the
same columns in the same order.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

NUMERIC = ("recency", "history")
FLAGS = ("mens", "womens", "newbie")  # mens and womens are past purchases, not the two emails
CATEGORIES = {
    "zip_code": ("Rural", "Surburban", "Urban"),  # "Surburban" is the publisher's spelling
    "channel": ("Multichannel", "Phone", "Web"),
}
FEATURES = (*NUMERIC, *FLAGS, *CATEGORIES)
COLUMNS = (*NUMERIC, *FLAGS, *(f"{name}_{level}" for name, levels in CATEGORIES.items() for level in levels))
# One level per category, to leave out where a linear model needs a matrix of full rank
REFERENCE_COLUMNS = tuple(f"{name}_{levels[0]}" for name, levels in CATEGORIES.items())


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """The 11 model columns, as floats, in the order of COLUMNS and with the index of `df`.

    `df` needs only the seven FEATURES; any other column is ignored. Raises on a missing column, a missing value, a
    flag that isn't 0/1 or a category that isn't in CATEGORIES.
    """
    absent = [name for name in FEATURES if name not in df.columns]
    if absent:
        raise ValueError(f"missing feature columns: {absent}")
    empty = [name for name in FEATURES if df[name].isna().any()]
    if empty:
        raise ValueError(f"missing values in: {empty}")

    out = {name: df[name].to_numpy(dtype=float) for name in NUMERIC}
    for name in FLAGS:
        values = df[name].to_numpy(dtype=float)
        if not np.isin(values, (0, 1)).all():
            raise ValueError(f"{name} must be 0 or 1")
        out[name] = values
    for name, levels in CATEGORIES.items():
        unknown = sorted(set(df[name].unique()) - set(levels), key=str)
        if unknown:
            raise ValueError(f"unknown {name} categories: {unknown}")
        for level in levels:
            out[f"{name}_{level}"] = (df[name] == level).to_numpy(dtype=float)
    return pd.DataFrame(out, index=df.index, columns=list(COLUMNS))
