"""The cross-fitted response model, its sensitivity, and the outer outcome models (ADR 0003 §3 and §5; D36, D77, D83).

Written before the code. The leak guard checks what a run says it did; these tests check what it did.
"""

import json

import numpy as np
import pytest
from lightgbm import LGBMClassifier, LGBMRegressor
from sklearn.metrics import log_loss

from uplift_targeting.config import customer_profit, load_economics
from uplift_targeting.data.folds import inner_folds, outer_folds
from uplift_targeting.evaluate.judge_guard import LeakError, check_no_leak, load_selection_logs
from uplift_targeting.evaluate.selection import Selection
from uplift_targeting.features.build import build_features
from uplift_targeting.models import response
from uplift_targeting.models.lgbm import settings
from uplift_targeting.models.outcome import fit_outcome_models
from uplift_targeting.models.response import OUTCOMES, cross_fit, fit_fold, outcomes, save_logs

ECON = load_economics()
SEED = 0
GRID_ROWS = ["G1", "G2", "G3", "G4", "G5", "G6"]


@pytest.fixture(scope="module")
def df():
    """A campaign where one customer in ten buys, more often with recent activity, so the models have a signal."""
    from conftest import make_campaign

    frame = make_campaign(3_000)
    rng = np.random.default_rng(1)
    buys = rng.random(len(frame)) < np.where(frame["recency"] <= 4, 0.25, 0.04)
    frame["conversion"] = buys.astype(int)
    frame["visit"] = np.maximum(frame["visit"], frame["conversion"])
    frame["spend"] = np.where(buys, (29.99 + rng.exponential(90, len(frame))).round(2), 0.0)
    return frame


@pytest.fixture(scope="module")
def folds(df):
    return outer_folds(df, SEED)


@pytest.fixture(scope="module")
def run(df, folds):
    return cross_fit(df, folds, SEED, ECON)


def fold_bytes(result):
    """Everything fold k's models produced, as bytes."""
    return [result.response.tobytes(), result.spend.tobytes(), *(mu.tobytes() for o in OUTCOMES for mu in result.mu[o])]


def scramble(df, rows, seed=9):
    """New outcomes for `rows`: every purchase flipped, with new spend."""
    out = df.copy()
    flipped = 1 - df["conversion"].to_numpy()[rows]
    out.iloc[rows, out.columns.get_loc("conversion")] = flipped
    out.iloc[rows, out.columns.get_loc("visit")] = 1
    spend = np.random.default_rng(seed).uniform(30, 499, len(rows)).round(2)
    out.iloc[rows, out.columns.get_loc("spend")] = np.where(flipped == 1, spend, 0.0)
    return out


# --- leaks ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("k", range(5))
def test_a_folds_own_outcomes_change_none_of_its_scores(df, folds, k):
    """The most important test here: if any model of fold k saw a customer of fold k, these bytes would differ."""
    held = np.flatnonzero(folds == k)
    before = fit_fold(df, folds, k, SEED, ECON)
    after = fit_fold(scramble(df, held), folds, k, SEED, ECON)
    assert fold_bytes(before) == fold_bytes(after)
    assert before.log == after.log


def test_the_training_outcomes_do_change_the_scores(df, folds):
    """So the test above can fail: every output reacts to the outcomes it is allowed to learn from."""
    before = fit_fold(df, folds, 0, SEED, ECON)
    after = fit_fold(scramble(df, np.flatnonzero(folds == 1)), folds, 0, SEED, ECON)
    assert all(a != b for a, b in zip(fold_bytes(before), fold_bytes(after), strict=True))


def test_customers_who_were_not_emailed_teach_the_response_model_nothing(df, folds, monkeypatch):
    """The inner folds are stratified on every customer's purchases, so they are held fixed here."""
    splits = inner_folds(df, folds, 0, SEED)
    monkeypatch.setattr(response, "inner_folds", lambda *_: splits)
    before = fit_fold(df, folds, 0, SEED, ECON)
    after = fit_fold(scramble(df, np.flatnonzero(~df["emailed"].to_numpy())), folds, 0, SEED, ECON)
    assert before.response.tobytes() == after.response.tobytes()
    assert before.spend.tobytes() == after.spend.tobytes()
    assert before.log == after.log
    for outcome in OUTCOMES:
        assert before.mu[outcome][0].tobytes() != after.mu[outcome][0].tobytes()
        assert before.mu[outcome][1].tobytes() == after.mu[outcome][1].tobytes()


@pytest.mark.parametrize(("seed", "k"), [(0, 0), (0, 3), (1, 0)])
def test_the_inner_scores_match_an_independent_calculation(df, folds, seed, k):
    """D83: the guard can't see a row scored on its own inner training customers. This would."""
    X = build_features(df)
    bought, emailed = df["conversion"].to_numpy(), df["emailed"].to_numpy()
    log = fit_fold(df, folds, k, seed, ECON).log
    seen = []
    for j, split in enumerate(inner_folds(df, folds, k, seed)):
        assert not set(split.fit) & set(split.validation)
        fit_rows, val_rows = split.fit[emailed[split.fit]], split.validation[emailed[split.validation]]
        seen.extend(val_rows.tolist())
        for row in GRID_ROWS:
            model = LGBMClassifier(**settings(row, seed)).fit(X.iloc[fit_rows], bought[fit_rows])
            expected = log_loss(bought[val_rows], model.predict_proba(X.iloc[val_rows])[:, 1])
            assert log["inner_scores"][row][j] == pytest.approx(expected, abs=1e-12)
        rate = np.full(val_rows.size, bought[fit_rows].mean())
        assert log["constant_scores"][j] == pytest.approx(log_loss(bought[val_rows], rate), abs=1e-12)
    assert sorted(seen) == log["indices"]["selection"]  # every emailed training customer validates exactly once


# --- the log ----------------------------------------------------------------------------------------------------


def test_the_guard_accepts_the_saved_logs(df, folds, run, tmp_path):
    paths = save_logs(run.logs, tmp_path)
    assert [p.name for p in paths] == [f"seed0_fold{k}.json" for k in range(5)]
    logs = load_selection_logs(tmp_path, SEED)
    assert logs == run.logs  # nothing is lost in the file
    check_no_leak(folds, logs, seed=SEED, score_model=run.model_id, eligible=df["emailed"].to_numpy())


def test_the_guard_refuses_the_logs_as_uplift_logs(folds, run):
    with pytest.raises(LeakError):
        check_no_leak(folds, run.logs, seed=SEED)


def test_the_log_records_the_choice_and_how_it_was_made(run):
    for k, log in enumerate(run.logs):
        assert (log["seed"], log["outer_fold"], log["criterion"]) == (SEED, k, "log_loss")
        assert list(log["inner_scores"]) == GRID_ROWS
        means = {row: np.mean(scores) for row, scores in log["inner_scores"].items()}
        best = min(means, key=means.get)
        assert log["best"] == best
        for row in GRID_ROWS:
            assert log["mean_difference"][row] == pytest.approx(means[row] - means[best], abs=1e-12)
        within = [r for r in GRID_ROWS if log["mean_difference"][r] <= log["standard_error"][r] + 1e-12]
        assert log["choice"] == within[0]
        assert log["model_id"] == f"response-seed0-fold{k}-{log['choice']}"


def test_the_logged_rows_are_the_rows_the_models_were_given(df, folds, monkeypatch):
    """The log must come from the fits themselves: a fit on other rows has to show up in it."""
    real_fit, given = response.fit, []

    def spy(model, X, y, rows):
        given.append(sorted(int(i) for i in rows))
        return real_fit(model, X, y, rows)

    monkeypatch.setattr(response, "fit", spy)
    log = fit_fold(df, folds, 2, SEED, ECON).log
    assert len(given) == 20  # 3 inner folds x 6 grid rows, the refit, and the expected-spend regressor
    assert log["indices"]["inner_fit"] == sorted(set().union(*given[:18]))
    assert log["indices"]["refit"] == sorted(set().union(*given[18:]))

    held = int(np.flatnonzero((folds == 2) & df["emailed"].to_numpy())[0])
    monkeypatch.setattr(response, "fit", lambda model, X, y, rows: real_fit(model, X, y, np.append(rows, held)))
    leaky = fit_fold(df, folds, 2, SEED, ECON).log
    assert held in leaky["indices"]["inner_fit"]
    assert held in leaky["indices"]["refit"]


def test_outcome_models_on_different_customers_stop_the_run(df, folds, monkeypatch):
    def fewer_for_conversion(X, y, treated, rows, kind, seed):
        return fit_outcome_models(X, y, treated, rows[1:] if kind == "conversion" else rows, kind, seed)

    monkeypatch.setattr(response, "fit_outcome_models", fewer_for_conversion)
    with pytest.raises(LeakError, match="outcome models"):
        fit_fold(df, folds, 0, SEED, ECON)


# --- the results ------------------------------------------------------------------------------------------------


def test_every_customer_gets_one_score_from_their_own_folds_model(df, folds, run):
    n = len(df)
    for values in (run.response, run.spend, *(mu for o in OUTCOMES for mu in run.mu[o])):
        assert values.shape == (n,)
        assert np.isfinite(values).all()
    assert ((run.response > 0) & (run.response < 1)).all()
    for k in range(5):
        alone = fit_fold(df, folds, k, SEED, ECON)
        held = folds == k
        assert run.response[held].tobytes() == alone.response.tobytes()
        assert run.spend[held].tobytes() == alone.spend.tobytes()
        assert set(run.model_id[held]) == {alone.log["model_id"]}
        for outcome in OUTCOMES:
            assert [mu[held].tobytes() for mu in run.mu[outcome]] == [mu.tobytes() for mu in alone.mu[outcome]]


def test_the_final_models_use_the_chosen_row_and_their_own_outcome(df, folds, monkeypatch):
    """The choice is forced to G2 with G5 as the best, so using the best row, or a fixed one, would show."""
    monkeypatch.setattr(response, "one_standard_error", lambda *_, **__: Selection(1, 4, np.zeros(6), np.zeros(6)))
    result = fit_fold(df, folds, 0, SEED, ECON)
    assert (result.log["choice"], result.log["best"]) == ("G2", "G5")
    assert result.log["model_id"] == "response-seed0-fold0-G2"

    X, held = build_features(df), folds == 0
    rows = np.flatnonzero(~held & df["emailed"].to_numpy())
    buys = LGBMClassifier(**settings("G2", SEED)).fit(X.iloc[rows], df["conversion"].iloc[rows])
    spends = LGBMRegressor(**settings("G2", SEED)).fit(X.iloc[rows], df["spend"].iloc[rows])
    np.testing.assert_array_equal(result.response, buys.predict_proba(X[held])[:, 1])
    np.testing.assert_array_equal(result.spend, spends.predict(X[held]))


def test_the_response_model_finds_the_likely_buyers(df, run):
    recent = (df["recency"] <= 4).to_numpy()
    assert run.response[recent].mean() > 2 * run.response[~recent].mean()
    assert run.spend[recent].mean() > run.spend[~recent].mean()


def test_the_outcomes_are_profit_at_each_discount_and_conversion(df):
    ys = outcomes(df, ECON)
    assert tuple(ys) == OUTCOMES == ("profit", "profit_no_discount", "conversion")
    free = ECON.with_discount(0.0)
    np.testing.assert_array_equal(ys["profit"], customer_profit(df["spend"], df["emailed"], ECON))
    np.testing.assert_array_equal(ys["profit_no_discount"], customer_profit(df["spend"], df["emailed"], free))
    np.testing.assert_array_equal(ys["conversion"], df["conversion"])


def test_the_same_seed_repeats_exactly(df, folds, run):
    again = cross_fit(df, folds, SEED, ECON)
    assert fold_bytes(run) == fold_bytes(again)
    assert json.dumps(run.logs) == json.dumps(again.logs)


def test_the_seed_reaches_the_folds_and_the_models(df, folds):
    one, other = (fit_fold(df, folds, 0, seed, ECON) for seed in (0, 1))
    assert one.log["inner_scores"] != other.log["inner_scores"]
    assert other.log["model_id"].startswith("response-seed1-fold0-")
    assert all(a != b for a, b in zip(fold_bytes(one), fold_bytes(other), strict=True))
