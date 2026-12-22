"""The paired one-standard-error rule (ADR 0003 §3; D45, D53, D76)."""

import numpy as np
import pytest

from uplift_targeting.evaluate.selection import one_standard_error


def test_a_clear_winner_is_chosen_wherever_it_stands():
    clear = [0.90, 0.91, 0.92]
    poor = [[0.10, 0.12, 0.11], [0.20, 0.19, 0.21]]
    for place in range(3):
        scores = poor[:place] + [clear] + poor[place:]
        assert one_standard_error(scores, higher_is_better=True).choice == place


def test_a_simpler_candidate_within_one_standard_error_beats_the_best():
    # Row 0 minus row 1 is (+1, -3, 0): mean -0.667, sd 2.082, standard error 1.202
    picked = one_standard_error([[11, 7, 10], [10, 10, 10]], higher_is_better=True)
    assert (picked.best, picked.choice) == (1, 0)


def test_the_simplest_of_several_that_qualify_is_chosen():
    scores = [[0, 0, 0], [11, 7, 10], [10, 7, 11], [10, 10, 10]]
    assert one_standard_error(scores, higher_is_better=True).choice == 1


def test_a_more_complex_candidate_never_replaces_the_best():
    picked = one_standard_error([[10, 10, 10], [11, 7, 10]], higher_is_better=True)
    assert (picked.best, picked.choice) == (0, 0)


def test_equal_means_go_to_the_simplest():
    picked = one_standard_error([[1, 2, 3], [3, 2, 1], [2, 2, 2]], higher_is_better=True)
    assert (picked.best, picked.choice) == (0, 0)


def test_the_standard_deviation_is_the_samples():
    """Worked by hand. Differences (-1, -2, -6): mean -3, squares 4 + 1 + 9 = 14.
    ddof=1: sqrt(14/2)/sqrt(3) = 1.5275. ddof=0 would give sqrt(14/3)/sqrt(3) = 1.2472."""
    picked = one_standard_error([[9, 8, 4], [10, 10, 10]], higher_is_better=True)
    assert picked.mean_difference.tolist() == [-3.0, 0.0]
    assert picked.standard_error == pytest.approx([1.5275252, 0.0])


def test_the_choice_depends_on_the_samples_standard_deviation():
    # Differences (+1, -3, -2.6): mean -1.533, standard error 1.272 with ddof=1: refused.
    assert one_standard_error([[11, 7, 7.4], [10, 10, 10]], higher_is_better=True).choice == 1
    # Differences (+1, -3, -1.2): mean -1.067, standard error 1.157 with ddof=1 and 0.944 with ddof=0: ddof decides.
    assert one_standard_error([[11, 7, 8.8], [10, 10, 10]], higher_is_better=True).choice == 0


@pytest.mark.parametrize("gap", [3.0, 0.1, 0.022, 0.038, 0.044])
def test_exactly_one_standard_error_qualifies(gap):
    """Losing one fold and tying the other two is always exactly one standard error, so rounding must not decide.
    Without the tolerance, the last three gaps are refused in both directions."""
    assert one_standard_error([[1, 1, 1 - gap], [1, 1, 1]], higher_is_better=True).choice == 0
    assert one_standard_error([[1, 1, 1 + gap], [1, 1, 1]], higher_is_better=False).choice == 0


def test_the_swing_that_every_candidate_shares_cancels():
    """D53: paired differences. Unpaired, a swing this size would hide row 0's steady loss and choose it."""
    swing = np.array([0.0, 50.0, 100.0])
    assert one_standard_error([swing, swing + [1.0, 1.1, 0.9]], higher_is_better=True).choice == 1


def test_a_loss_and_its_negative_give_the_same_choice():
    """D76: a wrong sign for log-loss would pick the worst row."""
    rng = np.random.default_rng(0)
    choices = set()
    for _ in range(300):
        loss = rng.normal(0.06, 0.002, 3) + rng.normal(0, 0.001, (6, 3))
        low = one_standard_error(loss, higher_is_better=False)
        high = one_standard_error(-loss, higher_is_better=True)
        assert (low.choice, low.best) == (high.choice, high.best)
        assert low.best == loss.mean(axis=1).argmin()
        np.testing.assert_array_equal(low.standard_error, high.standard_error)
        np.testing.assert_array_equal(low.mean_difference, -high.mean_difference)
        choices.add(low.choice)
    assert len(choices) > 3  # the comparison covered more than one outcome


def test_differences_are_in_the_scores_own_units():
    """What the selection log records: the candidate's score minus the best one's (ADR 0003 §3.6)."""
    assert one_standard_error([[3, 3, 3], [1, 1, 1]], higher_is_better=False).mean_difference.tolist() == [2, 0]
    assert one_standard_error([[1, 1, 1], [3, 3, 3]], higher_is_better=True).mean_difference.tolist() == [-2, 0]


@pytest.mark.parametrize(
    "scores", [[[1.0, 2.0, np.nan], [1, 1, 1]], [[1, 1, np.inf], [1, 1, 1]], [[1], [2]], [1, 2, 3], np.empty((0, 3))]
)
def test_scores_that_can_not_be_compared_are_refused(scores):
    with pytest.raises(ValueError, match="scores"):
        one_standard_error(scores, higher_is_better=True)


def test_the_direction_must_be_named():
    with pytest.raises(TypeError):
        one_standard_error([[1, 1, 1]])
