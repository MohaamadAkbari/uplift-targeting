"""Which email to send: scores, values and comparisons (ADR 0005 §2-4), on invented campaigns."""

import numpy as np
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import outer_folds
from uplift_targeting.data.hillstrom import CONTROL, EMAILS
from uplift_targeting.evaluate.policy_value import policy_value, top_share_policy
from uplift_targeting.models.response import outcomes
from uplift_targeting.models.uplift import fit_learner
from uplift_targeting.policy import per_email
from uplift_targeting.policy.optimise import MENS, NO_EMAIL, WOMENS, rank_policy
from uplift_targeting.policy.per_email import (
    CANDIDATE,
    PerEmail,
    arm_groups,
    emails_look_alike,
    fit_per_email,
    pseudo_outcomes,
    value_per_email,
)

ECON = load_economics()
N = 12_000  # row G4 needs 800 customers in a leaf, so a small campaign gives everyone the same score


@pytest.fixture(scope="module")
def df():
    from conftest import make_buying_campaign

    return make_buying_campaign(N)


@pytest.fixture(scope="module")
def folds(df):
    return outer_folds(df, 0)


@pytest.fixture(scope="module")
def fitted(df, folds):
    return fit_per_email(df, folds, ECON)


def test_the_scores_are_adr_0005s(df, folds, fitted):
    """Each email against none, S-learner on row G4, on the training folds only."""
    assert CANDIDATE == ("S", "G4")
    from uplift_targeting.features.build import build_features

    X, y, arm = build_features(df), outcomes(df, ECON), df["arm"].to_numpy()
    held = np.flatnonzero(folds == 2)
    for column, email in enumerate(EMAILS):
        rows = np.flatnonzero((folds != 2) & np.isin(arm, [CONTROL, email]))
        model = fit_learner("S", "G4", X, y["profit"], y["conversion"], arm == email, rows, 0)
        assert (fitted.scores[held, column] == model.predict(X.iloc[held])).all()
    assert fitted.scores.shape == (N, 2) and fitted.mu.shape == (N, 3)
    assert np.isfinite(fitted.scores).all() and np.isfinite(fitted.mu).all()


@pytest.mark.parametrize("k", range(5))
def test_a_folds_outcomes_do_not_reach_its_own_predictions(df, folds, fitted, k):
    held = np.flatnonzero(folds == k)
    scrambled = df.copy()
    rows = np.random.default_rng(1).permutation(held)
    for name in ("visit", "conversion", "spend"):
        values = scrambled[name].to_numpy().copy()
        values[held] = values[rows]
        scrambled[name] = values
    again = fit_per_email(scrambled, folds, ECON)
    assert again.scores[held].tobytes() == fitted.scores[held].tobytes()
    assert again.mu[held].tobytes() == fitted.mu[held].tobytes()
    others = folds != k
    assert (again.scores[others] != fitted.scores[others]).any()


def test_a_fit_never_receives_its_own_folds_outcomes(df, folds, monkeypatch):
    real, seen = per_email.fit, []
    monkeypatch.setattr(per_email, "fit", lambda model, X, y, rows: seen.append(y) or real(model, X, y, rows))
    fit_per_email(df, folds, ECON)
    assert len(seen) == 15  # three arms in five folds
    for i, y in enumerate(seen):
        assert (np.isnan(y) == (folds == i // 3)).all()


@pytest.fixture(scope="module")
def uneven(df):
    """The same campaign with half of the men's group missing, so the three shares differ."""
    mens = np.flatnonzero(df["arm"] == EMAILS[0])
    return df.drop(index=df.index[mens[::2]]).reset_index(drop=True)


def test_uneven_arms_get_their_own_weights(uneven):
    ipw = pseudo_outcomes(uneven, np.zeros((len(uneven), 3)), ECON)["IPW"]
    profit, arm = outcomes(uneven, ECON)["profit"], uneven["arm"].to_numpy()
    for column, email in enumerate(EMAILS):
        expected = profit[arm == email].mean() - profit[arm == CONTROL].mean()
        assert ipw[:, column].mean() == pytest.approx(expected, abs=1e-12)


def test_the_bootstrap_gets_the_three_arms_in_the_briefs_order(df, folds, fitted, monkeypatch):
    real, seen = per_email.paired_bootstrap, []
    monkeypatch.setattr(per_email, "paired_bootstrap", lambda *a, **k: seen.append(k["groups"]) or real(*a, **k))
    value_per_email(df, folds, fitted, np.zeros(len(df)), ECON, n_boot=2)
    for groups in seen:
        assert [set(df["arm"].to_numpy()[g]) for g in groups] == [{CONTROL}, {EMAILS[0]}, {EMAILS[1]}]


def test_ipw_for_everyone_is_the_difference_in_means(df, fitted):
    ipw = pseudo_outcomes(df, fitted.mu, ECON)["IPW"]
    profit, arm = outcomes(df, ECON)["profit"], df["arm"].to_numpy()
    for column, email in enumerate(EMAILS):
        expected = profit[arm == email].mean() - profit[arm == CONTROL].mean()
        assert policy_value(np.ones(len(df)), ipw[:, column]) == pytest.approx(expected, abs=1e-12)


def test_aipw_follows_the_adrs_formula(df, fitted):
    aipw = pseudo_outcomes(df, fitted.mu, ECON)["AIPW"]
    profit, arm = outcomes(df, ECON)["profit"], df["arm"].to_numpy()
    e0 = (arm == CONTROL).mean()
    for column, email in enumerate(EMAILS):
        ea = (arm == email).mean()
        for i in range(60):
            mu0, mua = fitted.mu[i, 0], fitted.mu[i, column + 1]
            expected = mua - mu0
            expected += (profit[i] - mua) / ea if arm[i] == email else 0
            expected -= (profit[i] - mu0) / e0 if arm[i] == CONTROL else 0
            assert aipw[i, column] == pytest.approx(expected)


def test_the_groups_are_none_mens_and_womens_in_that_order(df):
    arm = df["arm"].to_numpy()
    assert [set(arm[g]) for g in arm_groups(df)] == [{CONTROL}, {EMAILS[0]}, {EMAILS[1]}]


def test_every_policy_is_the_one_in_the_adr(df, folds, fitted):
    judged = np.random.default_rng(4).normal(0, 1, len(df))
    result = value_per_email(df, folds, fitted, judged, ECON, n_boot=20)
    decisions = rank_policy(fitted.scores, 0.3, folds)
    who = decisions != NO_EMAIL
    for estimator, gamma in pseudo_outcomes(df, fitted.mu, ECON).items():
        half = gamma.mean(axis=1)
        chosen = np.where(decisions == MENS, gamma[:, 0], gamma[:, 1])
        judged_policy = top_share_policy(judged, 0.3, folds, guardrail=True)
        expected = {
            "choice": (who * chosen).mean(),
            "same_random": (who * half).mean(),
            "same_mens": (who * gamma[:, 0]).mean(),
            "same_womens": (who * gamma[:, 1]).mean(),
            "random_random": 0.3 * half.mean(),
            "judged_random": (judged_policy * half).mean(),
        }
        values, differences = result[estimator]["values"], result[estimator]["differences"]
        assert list(values) == list(expected) and list(differences) == list(expected)[1:]
        for name, value in expected.items():
            assert values[name][0] == pytest.approx(value, abs=1e-12)
            if name != "choice":
                assert differences[name][0] == pytest.approx(expected["choice"] - value, abs=1e-12)
    assert result["share_emailed"] == who.mean()
    assert result["share_mens"] == (decisions[who] == MENS).mean()
    assert result["share_judged"] == judged_policy.mean()


@pytest.fixture(scope="module")
def planted():
    """New customers buy only after the men's email, the others only after the women's."""
    from conftest import make_campaign

    df = make_campaign(N)
    new, arm = df["newbie"].to_numpy() == 1, df["arm"].to_numpy()
    works = np.where(new, arm == EMAILS[0], arm == EMAILS[1])
    buys = works & (np.random.default_rng(5).random(len(df)) < 0.5)
    return df.assign(conversion=buys.astype(int), visit=buys.astype(int), spend=np.where(buys, 100.0, 0.0))


def test_choosing_helps_when_each_email_works_on_its_own_group(planted):
    folds = outer_folds(planted, 0)
    fitted = fit_per_email(planted, folds, ECON)
    new = planted["newbie"].to_numpy() == 1
    assert ((fitted.scores[:, 0] > fitted.scores[:, 1]) == new).mean() > 0.95
    judged = np.zeros(len(planted))
    good = value_per_email(planted, folds, fitted, judged, ECON, n_boot=200)
    assert good["AIPW"]["differences"]["same_random"][1] > 0
    assert good["IPW"]["differences"]["same_random"][1] > 0
    swapped = PerEmail(fitted.scores[:, ::-1], fitted.mu)
    bad = value_per_email(planted, folds, swapped, judged, ECON, n_boot=200)
    assert bad["AIPW"]["differences"]["same_random"][2] < 0


def test_the_shuffle_test_sees_groups_that_differ():
    from conftest import make_campaign

    df = make_campaign(3_000)
    # Give the men's email mostly to recent customers, with the group sizes unchanged
    faulty = df.copy()
    emailed = np.flatnonzero(df["emailed"])
    order = emailed[np.argsort(df["recency"].to_numpy()[emailed] + np.random.default_rng(0).normal(0, 3, emailed.size))]
    arm = df["arm"].to_numpy().copy()
    arm[order[: emailed.size // 2]], arm[order[emailed.size // 2 :]] = EMAILS
    assert not emails_look_alike(faulty.assign(arm=arm), n_permutations=100).passed
    assert not emails_look_alike(df, n_permutations=0).passed  # no evidence isn't a pass


def test_decision_codes_match_the_score_columns():
    assert (MENS - 1, WOMENS - 1) == (0, 1)
    assert EMAILS[0].startswith("Mens") and EMAILS[1].startswith("Womens")
