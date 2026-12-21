"""The cross-fitting folds (ADR 0003 §2 and §3; D64).

A customer is identified by its row number in the file, from 0 to 63,999, because the file has no customer ID. Every
function here takes and returns **file row numbers**, never positions inside a subset: the leak guard compares row
numbers, so a position in the wrong place would raise false alarms or hide a real leak.

`python -m uplift_targeting.data.folds` (or `make folds`) writes outputs/folds_seed{0-4}.parquet. The outputs folder is
not committed, so configs/folds.yaml holds each seed's SHA-256, and `check_folds` rebuilds the folds and compares.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
import yaml
from sklearn.model_selection import StratifiedKFold

from uplift_targeting.data.hillstrom import CONTROL, EMAILS

N_OUTER = 5
N_INNER = 3
SEEDS = (0, 1, 2, 3, 4)  # 0 gives the verdict; 1-4 are for the stability report only

ROOT = Path(__file__).resolve().parents[3]
HASHES = ROOT / "configs" / "folds.yaml"
HASHES_KEY = "outer_folds_sha256"
OUTPUTS = ROOT / "outputs"


class FoldError(RuntimeError):
    """The folds aren't the ones the protocol fixes."""


class InnerSplit(NamedTuple):
    fit: np.ndarray  # file row numbers to fit on
    validation: np.ndarray  # file row numbers to score


def strata(df: pd.DataFrame) -> np.ndarray:
    """The six strata, arm x conversion, as 0-5 in file order."""
    arm = df["arm"].map({CONTROL: 0, EMAILS[0]: 1, EMAILS[1]: 2})
    if arm.isna().any():
        raise ValueError("unknown or missing arms")
    return 2 * arm.to_numpy(dtype=int) + df["conversion"].to_numpy(dtype=int)


def outer_folds(df: pd.DataFrame, seed: int) -> np.ndarray:
    """The outer fold (0-4) of every customer, in file order. `df` must be the whole file, in its own order."""
    groups = strata(df)
    folds = np.full(groups.size, -1, dtype=np.int8)
    splitter = StratifiedKFold(n_splits=N_OUTER, shuffle=True, random_state=seed)
    for k, (_, held_out) in enumerate(splitter.split(groups, groups)):
        folds[held_out] = k
    return folds


def inner_folds(df: pd.DataFrame, folds: np.ndarray, k: int, seed: int) -> list[InnerSplit]:
    """The three inner splits of outer fold k's training customers, as file row numbers."""
    folds = np.asarray(folds)
    if folds.size != len(df):
        raise ValueError("folds and df must have one row per customer")
    if k not in range(N_OUTER):
        raise ValueError(f"outer fold {k} doesn't exist")
    rows = np.flatnonzero(folds != k)
    groups = strata(df)[rows]
    splitter = StratifiedKFold(n_splits=N_INNER, shuffle=True, random_state=100 * seed + k)
    # split() returns positions within `rows`; indexing `rows` turns them back into file row numbers
    return [InnerSplit(rows[fit], rows[validation]) for fit, validation in splitter.split(groups, groups)]


# --- saving and checking ----------------------------------------------------------------------------------------


def fold_sha256(folds: np.ndarray) -> str:
    return hashlib.sha256(np.asarray(folds).astype(np.int8).tobytes()).hexdigest()


def fold_path(seed: int, directory: str | Path = OUTPUTS) -> Path:
    return Path(directory) / f"folds_seed{seed}.parquet"


def save_folds(folds: np.ndarray, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"row": np.arange(len(folds)), "fold": folds}).to_parquet(path, index=False)
    return path


def load_folds(path: str | Path) -> np.ndarray:
    table = pd.read_parquet(path)
    if not np.array_equal(table["row"].to_numpy(), np.arange(len(table))):
        raise FoldError(f"{path}: the rows are not 0 to n-1 in order")
    return table["fold"].to_numpy()


def recorded_sha256(seed: int, hashes: str | Path = HASHES) -> str:
    recorded = (yaml.safe_load(Path(hashes).read_text()) or {}).get(HASHES_KEY) or {}
    if seed not in recorded:
        raise FoldError(f"no recorded folds for seed {seed} in {hashes}")
    return recorded[seed]


def check_folds(folds: np.ndarray, df: pd.DataFrame, seed: int, hashes: str | Path = HASHES) -> str:
    """Refuse unless `folds` are the seed's folds, rebuilt now, and match the recorded SHA-256. Returns it.

    The folds depend on the arm, the conversion and the row order only, so this says nothing about the other columns.
    """
    recorded = recorded_sha256(seed, hashes)
    rebuilt = outer_folds(df, seed)
    found = fold_sha256(rebuilt)
    if found != recorded:
        raise FoldError(
            f"seed {seed}: the folds rebuilt from the data don't match {hashes} ({found[:12]} != {recorded[:12]}). "
            "The arms, conversions or row order of the data, or scikit-learn's split, have changed"
        )
    folds = np.asarray(folds)
    if folds.shape != rebuilt.shape:
        raise FoldError(f"seed {seed}: {folds.size} customers have a fold, expected {rebuilt.size}")
    wrong = np.flatnonzero(folds != rebuilt)
    if wrong.size:
        raise FoldError(f"seed {seed}: {wrong.size} row(s) in the wrong fold, first row {wrong[0]}")
    return recorded


def main() -> None:
    from uplift_targeting.data.checks import check_contract
    from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME, load, verify

    df = load(verify(DEFAULT_DIR / FILENAME))
    check_contract(df)
    built = {seed: outer_folds(df, seed) for seed in SEEDS}
    for seed, folds in built.items():
        check_folds(folds, df, seed)  # every seed is checked before anything is written
    for seed, folds in built.items():
        path = save_folds(folds, fold_path(seed))
        print(f"{path}: {folds.size:,} customers in {N_OUTER} folds, SHA-256 matches configs/folds.yaml")


if __name__ == "__main__":
    main()
