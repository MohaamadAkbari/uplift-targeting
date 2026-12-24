"""The optimiser: who gets which email, within a budget and any limits per email (D122). Scores are invented."""

import itertools
import time

import numpy as np
import pytest

from uplift_targeting.policy.optimise import (
    MENS,
    NO_EMAIL,
    WOMENS,
    best_email,
    greedy_with_limits,
    rank_policy,
    solve,
    total_score,
)


def invented(n, seed=0, tied=False):
    scores = np.random.default_rng(seed).normal(0, 1, (n, 2))
    return scores.round(0) if tied else scores


def brute_force(scores, emails, limits):
    best = 0.0
    for decisions in itertools.product((NO_EMAIL, MENS, WOMENS), repeat=len(scores)):
        d = np.array(decisions)
        if (d != NO_EMAIL).sum() <= emails and (d == MENS).sum() <= limits[0] and (d == WOMENS).sum() <= limits[1]:
            best = max(best, total_score(scores, d))
    return best


def test_the_best_email_is_the_higher_score_and_a_tie_goes_to_the_mens():
    email, score = best_email(np.array([[1.0, 2.0], [3.0, 2.0], [1.0, 1.0], [-2.0, -1.0]]))
    assert email.tolist() == [WOMENS, MENS, MENS, WOMENS]
    assert score.tolist() == [2.0, 3.0, 1.0, -1.0]


@pytest.mark.parametrize("tied", [False, True])
@pytest.mark.parametrize("budget", [0.0, 0.1, 0.3, 1.0])
def test_ranking_and_the_solver_agree_without_limits(budget, tied):
    scores = invented(400, tied=tied)
    ranked = rank_policy(scores, budget)
    solved = solve(scores, int(400 * budget))
    assert total_score(scores, ranked) == pytest.approx(total_score(scores, solved), abs=1e-9)


@pytest.mark.parametrize("seed", range(12))
def test_the_solver_matches_a_search_of_every_possibility(seed):
    rng = np.random.default_rng(seed)
    scores = invented(7, seed, tied=seed % 2 == 0)
    emails, limits = int(rng.integers(0, 7)), tuple(int(v) for v in rng.integers(0, 5, 2))
    assert total_score(scores, solve(scores, emails, limits)) == pytest.approx(brute_force(scores, emails, limits))


@pytest.mark.parametrize("tied", [False, True])
@pytest.mark.parametrize("limits", [(30, 30), (0, 50), (5, 200), (0, 0)])
def test_every_rule_holds(limits, tied):
    scores = invented(300, 3, tied)
    for decisions in (solve(scores, 60, limits), greedy_with_limits(scores, 60, limits)):
        assert decisions.shape == (300,)  # one decision each, so never two emails
        assert set(np.unique(decisions)) <= {NO_EMAIL, MENS, WOMENS}
        assert (decisions != NO_EMAIL).sum() <= 60
        assert (decisions == MENS).sum() <= limits[0] and (decisions == WOMENS).sum() <= limits[1]
        sent = decisions != NO_EMAIL
        assert (scores[sent, decisions[sent] - 1] > 0).all()


def test_nobody_at_or_below_zero_is_emailed():
    scores = np.array([[0.0, -1.0], [-1.0, 0.0], [-2.0, -3.0]])
    assert rank_policy(scores, 1.0).tolist() == solve(scores, 3).tolist() == [NO_EMAIL] * 3


def test_the_solver_is_never_offered_an_email_at_or_below_zero(monkeypatch):
    from uplift_targeting.policy import optimise

    real, offered = optimise.linprog, []
    monkeypatch.setattr(optimise, "linprog", lambda c, **k: offered.append(-c) or real(c, **k))
    scores = invented(200, 5, tied=True)
    solve(scores, 50)
    assert (scores == 0).any() and (offered[0] > 0).all() and offered[0].size == (scores > 0).sum()


def test_greedy_can_lose_to_the_solver():
    """Customer 0 takes the only men's email, although customer 1 has no use for a women's."""
    scores = np.array([[10.0, 9.0], [9.0, -1.0]])
    assert total_score(scores, greedy_with_limits(scores, 2, (1, 1))) == 10
    assert total_score(scores, solve(scores, 2, (1, 1))) == 18


def test_ranking_applies_the_budget_inside_each_fold():
    scores = np.array([[9.0, 0], [8, 0], [2, 0], [1, 0]])
    assert (rank_policy(scores, 0.5, np.array([0, 0, 1, 1])) != NO_EMAIL).tolist() == [True, False, True, False]


@pytest.mark.parametrize("bad", [np.ones(4), np.ones((4, 3)), np.array([[1.0, np.nan]])])
def test_bad_scores_are_refused(bad):
    for function in (lambda s: rank_policy(s, 0.5), lambda s: solve(s, 1), lambda s: greedy_with_limits(s, 1, (1, 1))):
        with pytest.raises(ValueError):
            function(bad)


def test_an_answer_with_a_fraction_of_an_email_is_refused(monkeypatch):
    from uplift_targeting.policy import optimise

    real = optimise.linprog

    def split(*args, **kwargs):
        result = real(*args, **kwargs)
        result.x = result.x * 0.5
        return result

    monkeypatch.setattr(optimise, "linprog", split)
    with pytest.raises(RuntimeError, match="whole"):
        solve(invented(10), 5)


def test_a_solver_that_fails_is_not_trusted(monkeypatch):
    from uplift_targeting.policy import optimise

    real = optimise.linprog

    def failed(*args, **kwargs):
        result = real(*args, **kwargs)
        result.status, result.message = 1, "time limit"
        return result

    monkeypatch.setattr(optimise, "linprog", failed)
    with pytest.raises(RuntimeError, match="time limit"):
        solve(invented(10), 5)


@pytest.mark.slow
def test_a_full_campaign_is_solved_within_a_minute():
    rng = np.random.default_rng(0)
    base = rng.normal(0, 0.2, 64_000)
    scores = np.column_stack([base + rng.normal(0.03, 0.1, 64_000), base + rng.normal(0, 0.1, 64_000)])
    start = time.perf_counter()
    decisions = solve(scores, 19_200, (9_600, 9_600))
    assert time.perf_counter() - start < 60
    assert total_score(scores, decisions) > total_score(scores, greedy_with_limits(scores, 19_200, (9_600, 9_600)))
