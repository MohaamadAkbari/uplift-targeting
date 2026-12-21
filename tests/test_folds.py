"""The cross-fitting folds (ADR 0003 §2-3): stratified, repeatable, and always in file row numbers."""

import re

import numpy as np
import pandas as pd
import pytest
import yaml
from sklearn.model_selection import StratifiedKFold

from uplift_targeting.data import folds as fm
from uplift_targeting.data import hillstrom


@pytest.fixture(scope="module")
def outer(full_campaign):
    return fm.outer_folds(full_campaign, seed=0)


def labels(df):
    """The strata written independently of the module: text, not codes."""
    return (df["arm"] + "|" + df["conversion"].astype(str)).to_numpy()


def assert_even(names, fold_of):
    """Every stratum is spread over the folds with counts at most one apart."""
    table = pd.crosstab(names, fold_of)
    assert len(table) == 6
    assert (table.max(axis=1) - table.min(axis=1)).max() <= 1


# --- outer folds ------------------------------------------------------------------------------------------------


def test_outer_folds_are_the_adrs_split(full_campaign, outer):
    """The sentence in ADR 0003 §2, written out."""
    splitter = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    for k, (_, held_out) in enumerate(splitter.split(full_campaign, labels(full_campaign))):
        assert np.array_equal(np.flatnonzero(outer == k), held_out)


def test_every_customer_is_in_one_stratified_outer_fold(full_campaign, outer):
    assert outer.dtype == np.int8 and set(outer) == {0, 1, 2, 3, 4}
    assert_even(labels(full_campaign), outer)


def test_outer_folds_repeat_and_depend_on_the_seed(full_campaign, outer):
    assert np.array_equal(fm.outer_folds(full_campaign, seed=0), outer)
    assert not np.array_equal(fm.outer_folds(full_campaign, seed=1), outer)


def test_folds_use_file_order_not_index_labels(full_campaign, outer):
    relabelled = full_campaign.set_axis(np.arange(len(full_campaign))[::-1] + 500)
    assert np.array_equal(fm.outer_folds(relabelled, seed=0), outer)


def test_unknown_arms_are_refused(campaign):
    campaign.loc[0, "arm"] = "SMS"
    with pytest.raises(ValueError, match="unknown or missing arms"):
        fm.outer_folds(campaign, seed=0)


# --- inner folds ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("k", range(5))
def test_inner_folds_never_touch_the_held_out_fold(full_campaign, outer, k):
    training = np.flatnonzero(outer != k)
    splits = fm.inner_folds(full_campaign, outer, k, seed=0)
    assert len(splits) == 3
    for split in splits:
        assert not (outer[split.fit] == k).any() and not (outer[split.validation] == k).any()
        assert np.array_equal(np.sort(np.concatenate(split)), training)  # both parts, no overlap, nobody missing
    validated = np.concatenate([split.validation for split in splits])
    assert np.array_equal(np.sort(validated), training)  # each training customer is validated exactly once


def test_inner_folds_are_file_row_numbers(full_campaign, outer):
    """Positions within the training subset stop near 51,200; file rows run to 63,999 (H5)."""
    split = fm.inner_folds(full_campaign, outer, 0, seed=0)[0]
    assert np.concatenate(split).max() > (outer != 0).sum()


def test_inner_folds_are_stratified(full_campaign, outer):
    where = np.full(len(full_campaign), -1)
    for j, split in enumerate(fm.inner_folds(full_campaign, outer, 2, seed=0)):
        where[split.validation] = j
    used = where >= 0
    assert_even(labels(full_campaign)[used], where[used])


@pytest.mark.parametrize("seed, k, state", [(0, 3, 3), (2, 1, 201)])
def test_inner_folds_use_the_adrs_random_state(full_campaign, seed, k, state):
    """ADR 0003 §3: random_state = 100 x seed + k."""
    outer = fm.outer_folds(full_campaign, seed)
    rows = np.flatnonzero(outer != k)
    splitter = StratifiedKFold(n_splits=3, shuffle=True, random_state=state)
    expected = [rows[v] for _, v in splitter.split(rows, labels(full_campaign)[rows])]
    found = fm.inner_folds(full_campaign, outer, k, seed)
    assert all(np.array_equal(e, f.validation) for e, f in zip(expected, found, strict=True))


def test_inner_folds_refuse_bad_input(full_campaign, outer):
    with pytest.raises(ValueError, match="fold 5 doesn't exist"):
        fm.inner_folds(full_campaign, outer, 5, seed=0)
    with pytest.raises(ValueError, match="one row per customer"):
        fm.inner_folds(full_campaign, outer[:-1], 0, seed=0)


# --- saving and checking (D64) ----------------------------------------------------------------------------------


@pytest.fixture
def hashes(full_campaign, tmp_path):
    """A folds.yaml for the synthetic campaign."""
    path = tmp_path / "folds.yaml"
    recorded = {seed: fm.fold_sha256(fm.outer_folds(full_campaign, seed)) for seed in (0, 1)}
    path.write_text(yaml.safe_dump({fm.HASHES_KEY: recorded}))
    return path


def test_folds_survive_saving(full_campaign, outer, hashes, tmp_path):
    path = fm.save_folds(outer, fm.fold_path(0, tmp_path / "outputs"))
    assert path.name == "folds_seed0.parquet"
    loaded = fm.load_folds(path)
    assert np.array_equal(loaded, outer)
    assert fm.check_folds(loaded, full_campaign, 0, hashes) == fm.fold_sha256(outer)


def test_a_reordered_fold_file_is_refused(outer, tmp_path):
    path = tmp_path / "folds.parquet"
    pd.DataFrame({"row": np.arange(outer.size)[::-1], "fold": outer}).to_parquet(path)
    with pytest.raises(fm.FoldError, match="rows are not 0 to n-1"):
        fm.load_folds(path)


def test_one_customer_in_the_wrong_fold_is_refused(full_campaign, outer, hashes):
    changed = outer.copy()
    changed[1234] = (changed[1234] + 1) % 5
    with pytest.raises(fm.FoldError, match=r"1 row\(s\) in the wrong fold, first row 1234"):
        fm.check_folds(changed, full_campaign, 0, hashes)


def test_folds_of_another_size_or_seed_are_refused(full_campaign, outer, hashes):
    with pytest.raises(fm.FoldError, match="63999 customers have a fold"):
        fm.check_folds(outer[:-1], full_campaign, 0, hashes)
    with pytest.raises(fm.FoldError, match="wrong fold"):
        fm.check_folds(outer, full_campaign, 1, hashes)
    with pytest.raises(fm.FoldError, match="no recorded folds for seed 9"):
        fm.check_folds(outer, full_campaign, 9, hashes)


def test_a_changed_row_order_is_refused_even_if_the_folds_agree_with_it(full_campaign, hashes):
    """The recorded SHA-256 catches what a rebuild alone can't: rows reordered before the folds were built."""
    reordered = full_campaign.iloc[::-1].reset_index(drop=True)
    with pytest.raises(fm.FoldError, match="arms, conversions or row order"):
        fm.check_folds(fm.outer_folds(reordered, 0), reordered, 0, hashes)


def test_the_fold_check_does_not_vouch_for_other_columns(full_campaign, outer, hashes):
    """A known limit: folds depend only on the arm, conversion and row order. The file's own SHA-256 covers the rest,
    and the judge will check it (D71)."""
    fm.check_folds(outer, full_campaign.assign(spend=full_campaign.spend * 2), 0, hashes)


def test_make_folds_writes_nothing_if_any_seed_is_wrong(full_campaign, tmp_path, monkeypatch):
    monkeypatch.setattr(hillstrom, "verify", lambda path: path)
    monkeypatch.setattr(hillstrom, "load", lambda path: full_campaign)
    monkeypatch.setattr(fm, "fold_path", lambda seed: tmp_path / f"folds_seed{seed}.parquet")
    with pytest.raises(fm.FoldError, match="don't match"):  # the synthetic data can't match the real hashes
        fm.main()
    assert list(tmp_path.iterdir()) == []


def test_a_sha256_is_committed_for_every_seed():
    recorded = [fm.recorded_sha256(seed) for seed in fm.SEEDS]
    assert len(set(recorded)) == 5 and all(re.fullmatch("[0-9a-f]{64}", h) for h in recorded)


DATA = hillstrom.DEFAULT_DIR / hillstrom.FILENAME


@pytest.mark.slow
@pytest.mark.skipif(not DATA.exists(), reason="needs `make data`")
def test_the_real_folds_match_the_committed_sha256():
    df = hillstrom.load(DATA)
    for seed in fm.SEEDS:
        fm.check_folds(fm.outer_folds(df, seed), df, seed)
    # The counts ADR 0003 was written around: about 24 no-email buyers per outer fold, 32 per inner validation fold
    buyers = ((df["arm"] == hillstrom.CONTROL) & (df["conversion"] == 1)).to_numpy()
    outer = fm.outer_folds(df, 0)
    assert {int(buyers[outer == k].sum()) for k in range(5)} == {24, 25}
    inner = [int(buyers[s.validation].sum()) for k in range(5) for s in fm.inner_folds(df, outer, k, 0)]
    assert min(inner) == 32 and max(inner) == 33
