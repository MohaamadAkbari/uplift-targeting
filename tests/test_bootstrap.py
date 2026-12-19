import numpy as np
import pytest

from uplift_targeting.evaluate.bootstrap import Interval, diff_in_means


def test_estimate_is_the_plain_difference():
    iv = diff_in_means([3.0, 5.0], [1.0, 1.0, 1.0], n_boot=50)
    assert iv.estimate == pytest.approx(3.0)


def test_interval_brackets_estimate_and_is_reproducible():
    rng = np.random.default_rng(42)
    t, c = rng.normal(1.0, 1.0, 500), rng.normal(0.0, 1.0, 500)
    a, b = diff_in_means(t, c, n_boot=500, seed=7), diff_in_means(t, c, n_boot=500, seed=7)
    assert a == b
    assert a.low < a.estimate < a.high
    assert a.excludes_zero()


def test_interval_covers_zero_when_groups_match():
    rng = np.random.default_rng(0)
    assert not diff_in_means(rng.normal(size=400), rng.normal(size=400), n_boot=500).excludes_zero()


def test_batches_do_not_change_the_result():
    rng = np.random.default_rng(1)
    t, c = rng.normal(size=100), rng.normal(size=120)
    assert diff_in_means(t, c, n_boot=300, batch=7) == diff_in_means(t, c, n_boot=300, batch=300)


def test_empty_group_is_refused():
    with pytest.raises(ValueError):
        diff_in_means([], [1.0])


def test_excludes_zero_both_sides():
    assert Interval(-1.0, -2.0, -0.5).excludes_zero()
    assert not Interval(0.1, -0.1, 0.3).excludes_zero()
