"""The fits the judge makes itself: the response models, the 0% discount scores and the capped outcome models (D103)."""

import copy

import numpy as np
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import outer_folds
from uplift_targeting.evaluate import judge_fits
from uplift_targeting.evaluate.judge_fits import CAP, capped_outcome_models, capped_profit, fit_no_discount
from uplift_targeting.evaluate.judge_guard import LeakError, check_no_leak
from uplift_targeting.models import response
from uplift_targeting.models.nested import cross_fit

ECON = load_economics()
CHOICES = [("TO", "G1"), ("S", "G2"), ("S", "G1"), ("T", "G1"), ("CT", "G1")]


@pytest.fixture(scope="module")
def df():
    from conftest import make_buying_campaign

    return make_buying_campaign(1_500)


@pytest.fixture(scope="module")
def folds(df):
    return outer_folds(df, 0)


@pytest.fixture(scope="module")
def official_logs(df, folds):
    """Honest logs whose choices are CHOICES: each comes from a run with that one candidate."""
    return [cross_fit(df, folds, 0, ECON, candidates=[c]).logs[k] for k, c in enumerate(CHOICES)]


@pytest.fixture(scope="module")
def response_logs(df, folds):
    return response.cross_fit(df, folds, 0, ECON).logs


def test_the_no_discount_scores_are_the_official_choices_refitted_at_no_discount(
    df, folds, official_logs, response_logs
):
    run = fit_no_discount(df, folds, official_logs, response_logs, ECON)
    assert [log["choice"] for log in run.logs] == ["-".join(c) for c in CHOICES]
    assert run.logs[2]["model_id"] == "uplift-nodiscount-seed0-fold2-S-G1"
    for k, choice in enumerate(CHOICES):
        expected = cross_fit(df, folds, 0, ECON.with_discount(0.0), candidates=[choice]).tau
        assert (run.tau[folds == k] == expected[folds == k]).all()
    check_no_leak(folds, run.logs, seed=0, score_model=run.model_id)


def test_only_a_fold_scored_on_purchases_keeps_its_scores(df, folds, official_logs, response_logs):
    run = fit_no_discount(df, folds, official_logs, response_logs, ECON)
    for k, choice in enumerate(CHOICES):
        main = cross_fit(df, folds, 0, ECON, candidates=[choice]).tau[folds == k]
        assert np.array_equal(run.tau[folds == k], main) == (choice[0] == "CT")


@pytest.mark.parametrize("k", range(5))
def test_a_folds_own_outcomes_do_not_reach_its_no_discount_scores(df, folds, official_logs, response_logs, k):
    before = fit_no_discount(df, folds, official_logs, response_logs, ECON).tau[folds == k]
    scrambled = df.copy()
    held = np.flatnonzero(folds == k)
    rows = np.random.default_rng(3).permutation(held)
    for name in ("visit", "conversion", "spend"):
        values = scrambled[name].to_numpy().copy()
        values[held] = values[rows]
        scrambled[name] = values
    assert not scrambled["spend"].equals(df["spend"])
    after = fit_no_discount(scrambled, folds, official_logs, response_logs, ECON).tau[folds == k]
    assert after.tobytes() == before.tobytes()


def test_the_no_discount_logs_carry_the_rows_that_made_the_choice(df, folds, official_logs, response_logs):
    """D109: a leak in the official selection must still be seen in these logs."""
    leaky = copy.deepcopy(official_logs)
    leaky[1]["indices"]["selection"].append(leaky[1]["scored"][0])
    run = fit_no_discount(df, folds, leaky, response_logs, ECON)
    with pytest.raises(LeakError, match="held-out"):
        check_no_leak(folds, run.logs, seed=0, score_model=run.model_id)


def test_the_cap_is_adr_0004s_and_hits_everyone_alike(df):
    assert CAP == 362.20
    spend = np.array([0.0, 100.0, 362.20, 499.0, 499.0])
    emailed = np.array([True, True, False, True, False])
    expected = [-0.10, 0.2 * 100 - 0.10, 0.3 * 362.20, 0.2 * 362.20 - 0.10, 0.3 * 362.20]
    frame = df.iloc[:5].assign(spend=spend, emailed=emailed)
    assert np.allclose(capped_profit(frame, ECON), expected)


def test_capped_models_equal_the_main_ones_when_nobody_is_capped(df, folds, response_logs):
    low = df.assign(spend=df["spend"].clip(upper=300.0))
    main = response.cross_fit(low, folds, 0, ECON)
    mu0, mu1 = capped_outcome_models(low, folds, response_logs, ECON)
    assert (mu0 == main.mu["profit"][0]).all() and (mu1 == main.mu["profit"][1]).all()


def test_capped_models_must_use_the_same_customers_as_the_main_ones(df, folds, response_logs):
    logs = copy.deepcopy(response_logs)
    logs[3]["indices"]["mu_fit"].pop()
    with pytest.raises(LeakError, match="fold 3"):
        capped_outcome_models(df, folds, logs, ECON)


def test_response_logs_are_checked_as_they_stand_on_disk(df, folds, tmp_path, monkeypatch):
    real = response.save_logs

    def leaky(logs, directory):
        logs = copy.deepcopy(logs)
        logs[0]["indices"]["refit"].append(logs[0]["scored"][0])
        return real(logs, directory)

    monkeypatch.setattr(judge_fits, "save_logs", leaky)
    with pytest.raises(LeakError):
        judge_fits.fit_response(df, folds, 0, ECON, tmp_path)


@pytest.mark.slow
def test_the_cap_changes_28_buyers_in_the_real_file():
    from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME, load, verify

    spend = load(verify(DEFAULT_DIR / FILENAME))["spend"]
    assert int((spend > CAP).sum()) == 28


def test_a_refit_never_receives_the_outcomes_of_the_fold_it_scores(
    df, folds, official_logs, response_logs, monkeypatch
):
    """They are blanked first, so a learner that looked at them would fail and not leak."""
    real, seen = judge_fits.nested.refit, []

    def spy(data, train, held, *args):
        seen.append(np.isnan(data.profit[held]).all() and not data.bought[held].any())
        return real(data, train, held, *args)

    monkeypatch.setattr(judge_fits.nested, "refit", spy)
    fit_no_discount(df, folds, official_logs, response_logs, ECON)
    assert seen == [True] * 5
