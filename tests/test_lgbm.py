"""The LightGBM settings are the ones ADR 0003 §4 froze, and they reach the fitted model."""

import warnings

import numpy as np
import pytest

from uplift_targeting.models.lgbm import GRID, classifier, regressor, settings

# Typed here from ADR 0003 §4, not imported, so a change in the code can't change the expectation (D49)
ADR_GRID = {
    "G1": {"num_leaves": 7, "min_child_samples": 200, "n_estimators": 100},
    "G2": {"num_leaves": 7, "min_child_samples": 200, "n_estimators": 300},
    "G3": {"num_leaves": 15, "min_child_samples": 200, "n_estimators": 200},
    "G4": {"num_leaves": 15, "min_child_samples": 800, "n_estimators": 200},
    "G5": {"num_leaves": 31, "min_child_samples": 400, "n_estimators": 100},
    "G6": {"num_leaves": 31, "min_child_samples": 400, "n_estimators": 300},
}
ADR_COMMON = {
    "learning_rate": 0.05,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "deterministic": True,
}
RUN_SETTINGS = {"n_jobs": 1, "force_row_wise": True, "verbose": -1}  # D74; verbose only silences the log


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(3_000, 4))
    return X, X[:, 0] + rng.normal(size=3_000)


def test_the_grid_is_the_adrs_six_rows_simplest_first():
    assert list(GRID) == ["G1", "G2", "G3", "G4", "G5", "G6"]  # the order breaks ties (ADR 0003 §3)
    assert {row: dict(values) for row, values in GRID.items()} == ADR_GRID


@pytest.mark.parametrize("row", ADR_GRID)
def test_settings_are_exactly_the_adrs_plus_the_run_settings(row):
    assert settings(row, seed=3) == {**ADR_GRID[row], **ADR_COMMON, **RUN_SETTINGS, "random_state": 3}


def test_an_unknown_row_is_refused():
    with pytest.raises(ValueError, match="G7"):
        settings("G7", seed=0)


def test_the_frozen_settings_can_not_be_changed_in_place():
    settings("G1", seed=0)["num_leaves"] = 99
    assert settings("G1", seed=0)["num_leaves"] == 7
    with pytest.raises(TypeError):
        GRID["G1"]["num_leaves"] = 99


@pytest.mark.parametrize("make", [regressor, classifier])
def test_the_fitted_model_uses_the_settings(make, data):
    """LightGBM renames some settings and ignores ones it doesn't know, so read them back from the model itself."""
    X, y = data
    model = make("G4", seed=3).fit(X, y > 0 if make is classifier else y)
    text = model.booster_.model_to_string()
    used = dict(line[1:-1].split(": ", 1) for line in text.splitlines() if line.startswith("[") and ": " in line)
    expected = {
        "num_leaves": 15,
        "min_data_in_leaf": 800,
        "num_iterations": 200,
        "learning_rate": 0.05,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "feature_fraction": 0.8,
        "deterministic": 1,
        "seed": 3,
        "num_threads": 1,
        "force_row_wise": 1,
    }
    assert {name: float(used[name]) for name in expected} == expected
    assert used["objective"] == ("binary" if make is classifier else "regression")


def test_the_same_seed_repeats_exactly_and_another_seed_does_not(data):
    X, y = data
    first, again, other = (regressor("G1", seed).fit(X, y).predict(X) for seed in (0, 0, 1))
    assert first.tobytes() == again.tobytes()
    assert not np.array_equal(first, other)


def test_fitting_is_quiet(data, capfd):
    X, y = data
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        regressor("G1", seed=0).fit(X, y)
    captured = capfd.readouterr()
    assert captured.out + captured.err == ""
