import numpy as np
import pandas as pd
import pytest

from uplift_targeting.data import hillstrom
from uplift_targeting.features.build import CATEGORIES, COLUMNS, FEATURES, REFERENCE_COLUMNS, build_features

EXPECTED_COLUMNS = [
    "recency",
    "history",
    "mens",
    "womens",
    "newbie",
    "zip_code_Rural",
    "zip_code_Surburban",
    "zip_code_Urban",
    "channel_Multichannel",
    "channel_Phone",
    "channel_Web",
]
NEVER_FEATURES = ["arm", "emailed", "segment", "history_segment", "visit", "conversion", "spend", "profit"]


def test_the_matrix_has_the_11_columns_in_order(campaign):
    X = build_features(campaign)
    assert list(X.columns) == EXPECTED_COLUMNS == list(COLUMNS)
    assert X.shape == (len(campaign), 11)
    assert set(X.dtypes) == {np.dtype(float)}


def test_values_match_the_source(campaign):
    X = build_features(campaign)
    for name in ("recency", "history", "mens", "womens", "newbie"):
        assert (X[name] == campaign[name]).all()
    for name, levels in CATEGORIES.items():
        dummies = X[[f"{name}_{level}" for level in levels]]
        assert (dummies.sum(axis=1) == 1).all()
        assert (dummies.idxmax(axis=1) == f"{name}_" + campaign[name]).all()


# --- leakage (D63) ----------------------------------------------------------------------------------------------


def test_no_treatment_or_outcome_column_is_a_feature(campaign):
    X = build_features(campaign.assign(segment=campaign["arm"], profit=campaign["spend"] * 0.3))
    for name in NEVER_FEATURES:
        assert name not in FEATURES
        assert not [c for c in X.columns if c == name or c.startswith(f"{name}_")]


def test_scrambling_the_arm_and_every_outcome_changes_nothing(campaign):
    scrambled = campaign.copy()
    rng = np.random.default_rng(1)
    for name in ("arm", "emailed", "visit", "conversion", "spend"):
        scrambled[name] = rng.permutation(scrambled[name].to_numpy())
    assert not scrambled["arm"].equals(campaign["arm"])  # the scramble did something
    assert build_features(scrambled).to_numpy().tobytes() == build_features(campaign).to_numpy().tobytes()


def test_only_the_seven_features_are_needed(campaign):
    """A scoring batch has no arm and no outcomes."""
    pd.testing.assert_frame_equal(build_features(campaign[list(FEATURES)]), build_features(campaign))


# --- fixed categories -------------------------------------------------------------------------------------------


def test_a_batch_with_one_category_still_gives_every_column(campaign):
    batch = campaign[(campaign.zip_code == "Urban") & (campaign.channel == "Web")]
    X = build_features(batch)
    assert list(X.columns) == EXPECTED_COLUMNS
    assert (X["zip_code_Urban"] == 1).all() and (X["zip_code_Rural"] == 0).all()


def test_a_customers_row_does_not_depend_on_the_rest_of_the_batch(campaign):
    subset = campaign.iloc[[2_000, 5, 77]]
    pd.testing.assert_frame_equal(build_features(subset), build_features(campaign).loc[subset.index])


@pytest.mark.parametrize("name, value", [("zip_code", "Suburban"), ("channel", "App")])
def test_an_unknown_category_is_refused(campaign, name, value):
    campaign.loc[3, name] = value
    with pytest.raises(ValueError, match=f"unknown {name} categories.*{value}"):
        build_features(campaign)


@pytest.mark.parametrize("name", ["history", "zip_code"])
def test_a_missing_value_is_refused(campaign, name):
    campaign.loc[3, name] = None
    with pytest.raises(ValueError, match=f"missing values in.*{name}"):
        build_features(campaign)


def test_a_missing_column_is_refused(campaign):
    with pytest.raises(ValueError, match="missing feature columns.*newbie"):
        build_features(campaign.drop(columns="newbie"))


def test_a_flag_must_be_0_or_1(campaign):
    campaign.loc[3, "mens"] = 2
    with pytest.raises(ValueError, match="mens must be 0 or 1"):
        build_features(campaign)


def test_dropping_the_reference_columns_gives_full_rank(campaign):
    X = build_features(campaign).drop(columns=list(REFERENCE_COLUMNS)).to_numpy()
    with_constant = np.column_stack([np.ones(len(X)), X])
    assert np.linalg.matrix_rank(with_constant) == with_constant.shape[1] == 10


@pytest.mark.slow
def test_the_real_file_builds():
    path = hillstrom.DEFAULT_DIR / hillstrom.FILENAME
    if not path.exists():
        pytest.skip("run `make data` first")
    X = build_features(hillstrom.load(path))
    assert X.shape == (64_000, 11)
    assert X["zip_code_Surburban"].sum() == 28_776 and X["channel_Phone"].sum() == 28_021
