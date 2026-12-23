"""Nested selection and cross-fitting of the uplift learners (ADR 0003 §3; D83, D90, D91, D94).

Written before the code. The leak guard checks what a run says it did; these tests check what it did.
"""

import dataclasses
import json

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.config import customer_profit, load_economics
from uplift_targeting.data.folds import inner_folds, outer_folds
from uplift_targeting.evaluate.judge_guard import LeakError, check_no_leak, load_selection_logs
from uplift_targeting.evaluate.policy_value import aipw_pseudo, qini_coefficient
from uplift_targeting.evaluate.selection import one_standard_error
from uplift_targeting.features.build import build_features
from uplift_targeting.models import nested
from uplift_targeting.models.nested import CANDIDATES, cross_fit, fit_fold, load_scores, save_logs, save_scores
from uplift_targeting.models.outcome import fit_outcome_models
from uplift_targeting.models.uplift import fit_learner

ECON = load_economics()
SEED = 0
SIMPLEST = [("S", "G1"), ("T", "G1"), ("TO", "G1"), ("CT", "G1"), ("X", "G1"), ("DR", "G1"), ("CF", "F1")]
QUICK = (("S", "G1"), ("T", "G1"), ("TO", "G2"), ("CT", "G1"))  # enough to choose from, and fast
NAMES = ["-".join(candidate) for candidate in QUICK]


@pytest.fixture(scope="module")
def df():
    """The email raises the purchase rate of new customers from 5% to 40%. Recent customers buy either way."""
    from conftest import make_campaign

    frame = make_campaign(12_000)  # the forest's simplest row needs this many to split at all
    rng = np.random.default_rng(1)
    persuaded = (frame["newbie"] == 1) & frame["emailed"]
    buys = rng.random(len(frame)) < np.where(persuaded | (frame["recency"] <= 2), 0.4, 0.05)
    frame["conversion"] = buys.astype(int)
    frame["visit"] = np.maximum(frame["visit"], frame["conversion"])
    frame["spend"] = np.where(buys, (29.99 + rng.exponential(90, len(frame))).round(2), 0.0)
    return frame


@pytest.fixture(scope="module")
def folds(df):
    return outer_folds(df, SEED)


@pytest.fixture(scope="module")
def run(df, folds):
    return cross_fit(df, folds, SEED, ECON, candidates=QUICK)


def scramble(df, rows, seed=9):
    """New outcomes for `rows`: every purchase flipped, with new spend."""
    out = df.copy()
    flipped = 1 - df["conversion"].to_numpy()[rows]
    out.iloc[rows, out.columns.get_loc("conversion")] = flipped
    out.iloc[rows, out.columns.get_loc("visit")] = 1
    spend = np.random.default_rng(seed).uniform(30, 499, len(rows)).round(2)
    out.iloc[rows, out.columns.get_loc("spend")] = np.where(flipped == 1, spend, 0.0)
    return out


def untimed(log):
    return {key: value for key, value in log.items() if key != "seconds"}


def parts(df):
    """X, profit, bought, emailed: rebuilt here, not taken from the code under test."""
    spend, emailed = df["spend"].to_numpy(), df["emailed"].to_numpy()
    return build_features(df), customer_profit(spend, emailed, ECON), df["conversion"].to_numpy(), emailed


# --- leaks ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("candidate", SIMPLEST, ids="-".join)
def test_a_folds_own_outcomes_change_none_of_its_scores(df, folds, candidate):
    """The most important test here: if any model of fold k saw a customer of fold k, these bytes would differ."""
    k = 2
    before = fit_fold(df, folds, k, SEED, ECON, candidates=[candidate])
    after = fit_fold(scramble(df, np.flatnonzero(folds == k)), folds, k, SEED, ECON, candidates=[candidate])
    assert np.unique(before.tau).size > 1  # a learner that scores everyone the same would prove nothing
    assert before.tau.tobytes() == after.tau.tobytes()
    assert untimed(before.log) == untimed(after.log)


@pytest.mark.parametrize("k", range(5))
def test_a_folds_own_outcomes_do_not_change_its_choice(df, folds, run, k):
    after = fit_fold(scramble(df, np.flatnonzero(folds == k)), folds, k, SEED, ECON, candidates=QUICK)
    assert untimed(after.log) == untimed(run.logs[k])
    assert after.tau.tobytes() == run.tau[folds == k].tobytes()


def test_the_training_outcomes_do_change_the_scores(df, folds):
    """So the tests above can fail."""
    before = fit_fold(df, folds, 0, SEED, ECON, candidates=[("T", "G1")])
    after = fit_fold(scramble(df, np.flatnonzero(folds == 1)), folds, 0, SEED, ECON, candidates=[("T", "G1")])
    assert before.tau.tobytes() != after.tau.tobytes()
    assert before.log["inner_scores"] != after.log["inner_scores"]


def test_a_validation_parts_outcomes_do_not_change_the_predictions_for_it(df, folds):
    """The leak guard can't see this one (D83). The inner splits are held fixed: they depend on the purchases."""
    split = inner_folds(df, folds, 0, SEED)[1]
    taus = []
    for frame in (df, scramble(df, split.validation)):
        fitted = nested.fit_candidates(nested.prepare(frame, ECON), split, SEED, SIMPLEST)
        taus.append([tau.tobytes() for tau in fitted.tau])
        assert fitted.tau.shape == (len(SIMPLEST), split.validation.size)
    assert taus[0] == taus[1]


def test_outcomes_a_fit_may_not_see_are_blanked(df):
    data = nested.prepare(df, ECON)
    rows = np.arange(0, len(df), 3)
    outside = np.setdiff1d(np.arange(len(df)), rows)
    seen = data.visible(rows)
    assert np.isnan(seen.profit[outside]).all() and (seen.bought[outside] == 0).all()
    assert seen.profit[rows].tolist() == data.profit[rows].tolist()
    assert seen.bought[rows].tolist() == data.bought[rows].tolist()
    assert np.isfinite(data.profit).all()  # the original is untouched


# --- selection --------------------------------------------------------------------------------------------------


def test_the_candidates_are_the_protocols_42_simplest_first():
    grid = ["G1", "G2", "G3", "G4", "G5", "G6"]
    expected = [(learner, row) for learner in ("S", "T", "TO", "CT", "X", "DR") for row in grid]
    assert list(CANDIDATES) == expected + [("CF", f"F{i}") for i in range(1, 7)]


@pytest.mark.parametrize(("seed", "k"), [(0, 0), (0, 3), (1, 0)])
def test_the_inner_scores_match_an_independent_calculation(df, folds, seed, k):
    X, profit, bought, emailed = parts(df)
    log = fit_fold(df, folds, k, seed, ECON, candidates=QUICK).log
    for j, split in enumerate(inner_folds(df, folds, k, seed)):
        mu0, mu1 = fit_outcome_models(X, profit, emailed, split.fit, "profit", seed).predict(X)
        gamma = aipw_pseudo(profit, emailed, emailed.mean(), mu0, mu1)[split.validation]
        for (learner, row), name in zip(QUICK, NAMES, strict=True):
            tau = fit_learner(learner, row, X, profit, bought, emailed, split.fit, seed).predict(X)[split.validation]
            assert log["inner_scores"][name][j] == pytest.approx(qini_coefficient(tau, gamma), abs=1e-12)


def test_the_choice_follows_the_one_standard_error_rule(run):
    for log in run.logs:
        picked = one_standard_error([log["inner_scores"][name] for name in NAMES], higher_is_better=True)
        assert (log["choice"], log["best"]) == (NAMES[picked.choice], NAMES[picked.best])
        assert list(log["mean_difference"].values()) == picked.mean_difference.tolist()
        assert list(log["standard_error"].values()) == picked.standard_error.tolist()


def test_a_higher_qini_wins(df, folds, monkeypatch):
    """A wrong sign would pick the worst learner, and would look like any other result."""
    monkeypatch.setattr(nested, "qini_coefficient", lambda tau, gamma: float(np.mean(tau)))
    monkeypatch.setattr(nested, "fit_candidates", _pretend_scores([1.0, 5.0, 2.0, 0.0]))
    log = fit_fold(df, folds, 0, SEED, ECON, candidates=QUICK).log
    assert (log["choice"], log["best"]) == ("T-G1", "T-G1")


def _pretend_scores(values):
    real = nested.fit_candidates

    def pretend(data, split, seed, candidates):
        fitted = real(data, split, seed, candidates)
        noise = 1e-3 * split.validation[0]
        return fitted._replace(tau=np.array([np.full(split.validation.size, v + noise) for v in values]))

    return pretend


def test_the_scores_come_from_the_choice_refitted_on_every_training_customer(df, folds, run):
    X, profit, bought, emailed = parts(df)
    for k, log in enumerate(run.logs):
        held, train = np.flatnonzero(folds == k), np.flatnonzero(folds != k)
        refit = fit_learner(*log["choice"].split("-"), X, profit, bought, emailed, train, SEED)
        assert run.tau[held].tobytes() == refit.predict(X.iloc[held]).tobytes()


# --- the log and the guard --------------------------------------------------------------------------------------------


def test_the_logs_pass_the_leak_guard(folds, run):
    check_no_leak(folds, run.logs, seed=SEED, score_model=run.model_id)


def test_the_guard_refuses_a_log_with_a_held_out_customer(folds, run):
    logs = [json.loads(json.dumps(log)) for log in run.logs]
    logs[1]["indices"]["selection"].append(int(np.flatnonzero(folds == 1)[0]))
    with pytest.raises(LeakError, match="held-out"):
        check_no_leak(folds, logs, seed=SEED, score_model=run.model_id)


def test_the_logged_rows_are_the_rows_the_fits_report(df, folds, monkeypatch):
    """A learner that skips a customer must leave a log the guard refuses, not one rebuilt from the plan."""
    real = nested.fit_learner

    def skips_one(learner, row, X, profit, bought, emailed, rows, seed):
        return real(learner, row, X, profit, bought, emailed, rows[rows != 0], seed)

    monkeypatch.setattr(nested, "fit_learner", skips_one)
    k = int(folds[0] == 0)  # a fold that trains on customer 0
    log = fit_fold(df, folds, k, SEED, ECON, candidates=[("S", "G1")]).log
    assert 0 not in log["indices"]["inner_fit"]
    assert 0 not in log["indices"]["refit"]
    assert 0 in log["indices"]["mu_fit"]  # the outcome models still used it


def test_the_log_holds_what_the_report_needs(run):
    for k, log in enumerate(run.logs):
        assert log["model_id"] == f"uplift-seed0-fold{k}-{log['choice']}"
        assert (log["seed"], log["outer_fold"], log["criterion"]) == (0, k, "qini_profit")
        assert list(log["inner_scores"]) == NAMES
        assert set(log["seconds"]) == {"S", "T", "TO", "CT"}


def test_the_logs_survive_saving(run, tmp_path):
    save_logs(run.logs, tmp_path)
    assert load_selection_logs(tmp_path, SEED) == json.loads(json.dumps(run.logs))


# --- running and saving ---------------------------------------------------------------------------------------------


def test_one_process_and_three_give_identical_scores(df, folds):
    """With the forest, whose results depend on the number of threads (D91)."""
    one, three = (fit_fold(df, folds, 1, SEED, ECON, candidates=[("CF", "F1")], jobs=jobs) for jobs in (1, 3))
    assert one.tau.tobytes() == three.tau.tobytes()
    assert untimed(one.log) == untimed(three.log)


def test_the_scores_file_holds_scores_and_no_outcome(folds, run, tmp_path):
    path = save_scores(run, folds, tmp_path / "seed0.parquet")
    table = pd.read_parquet(path)
    assert list(table.columns) == ["row", "fold", "model_id", "tau"]
    tau, model_id = load_scores(path, folds)
    assert tau.tobytes() == run.tau.tobytes()
    assert model_id.tolist() == run.model_id.tolist()


def test_a_scores_file_from_other_folds_is_refused(df, folds, run, tmp_path):
    path = save_scores(run, folds, tmp_path / "seed0.parquet")
    with pytest.raises(ValueError, match="folds"):
        load_scores(path, outer_folds(df, 1))


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_a_missing_score_is_never_saved(folds, run, tmp_path, bad):
    tau = run.tau.copy()
    tau[5] = bad
    with pytest.raises(ValueError, match="1 customer"):
        save_scores(dataclasses.replace(run, tau=tau), folds, tmp_path / "seed0.parquet")
    assert not (tmp_path / "seed0.parquet").exists()


def test_a_candidate_listed_twice_is_refused(df, folds):
    """The log has one entry per name, so the second would silently replace the first."""
    with pytest.raises(ValueError, match="twice"):
        fit_fold(df, folds, 0, SEED, ECON, candidates=[("S", "G1"), ("T", "G1"), ("S", "G1")])


def test_no_candidates_or_no_processes_is_refused(df, folds):
    with pytest.raises(ValueError, match="candidate"):
        cross_fit(df, folds, SEED, ECON, candidates=[])
    with pytest.raises(ValueError, match="jobs"):
        cross_fit(df, folds, SEED, ECON, candidates=QUICK, jobs=0)
