"""The rehearsal: nested selection on shuffled outcomes, to check the code and time it (D93, D98)."""

import numpy as np
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import inner_folds, outer_folds
from uplift_targeting.features.build import FEATURES
from uplift_targeting.models import rehearsal
from uplift_targeting.models.nested import CANDIDATES
from uplift_targeting.models.rehearsal import LIMIT_SECONDS, OUTCOMES, SHORT_FOREST, main, rehearse, shuffle_outcomes

ECON = load_economics()
QUICK = [("S", "G1"), ("T", "G1")]

# The brief's step 4 table: seed 0, fold 0, Qini on profit in each inner split. Pure noise: it only checks the code
REFERENCE = {
    "S-G1": (0.00598, 0.03686, -0.02046),
    "T-G1": (-0.00697, 0.01212, -0.02186),
    "TO-G1": (-0.02719, 0.00032, -0.01863),
    "CT-G1": (-0.01037, 0.00392, 0.00257),
    "X-G1": (-0.00201, 0.01367, -0.02447),
    "DR-G1": (-0.02645, 0.00606, -0.01505),
    "CF-F1": (-0.01060, -0.00242, -0.02223),
}


@pytest.fixture(scope="module")
def df():
    from conftest import make_campaign

    return make_campaign(3_000)


def test_shuffling_moves_whole_outcomes_to_other_customers(df):
    shuffled = shuffle_outcomes(df)
    others = [name for name in df.columns if name not in OUTCOMES]
    assert set(FEATURES) <= set(others)
    assert shuffled[others].equals(df[others])
    assert shuffled.dtypes.equals(df.dtypes)
    # Arm, visit, purchase and spend stay together, so the campaign's totals don't change
    assert sorted(map(tuple, shuffled[OUTCOMES].to_numpy())) == sorted(map(tuple, df[OUTCOMES].to_numpy()))
    assert (shuffled["spend"].to_numpy() != df["spend"].to_numpy()).any()


def test_the_shuffle_is_the_briefs(df):
    """Written out here from the brief, so that the reference numbers mean the same data."""
    order = np.random.default_rng(12345).permutation(len(df))
    expected = df[["arm", "emailed", "visit", "conversion", "spend"]].iloc[order]
    assert list(expected.columns) == OUTCOMES
    assert (shuffle_outcomes(df)[OUTCOMES].to_numpy() == expected.to_numpy()).all()


def test_the_models_only_ever_see_shuffled_outcomes(df, monkeypatch):
    seen = []
    real = rehearsal.fit_fold
    monkeypatch.setattr(rehearsal, "fit_fold", lambda frame, *a, **k: seen.append(frame) or real(frame, *a, **k))
    rehearse(df, ECON, candidates=QUICK, jobs=1)
    assert len(seen) == 1
    assert seen[0][OUTCOMES].equals(shuffle_outcomes(df)[OUTCOMES])


def test_it_refuses_to_run_if_the_outcomes_are_still_the_real_ones(df, monkeypatch):
    monkeypatch.setattr(rehearsal, "shuffle_outcomes", lambda frame: frame.copy())
    monkeypatch.setattr(rehearsal, "fit_fold", lambda *a, **k: pytest.fail("a model was fitted"))
    with pytest.raises(RuntimeError, match="real outcomes"):
        rehearse(df, ECON, candidates=QUICK, jobs=1)


def test_it_rehearses_seed_0_fold_0(df):
    log, seconds = rehearse(df, ECON, candidates=QUICK, jobs=1)
    shuffled = shuffle_outcomes(df)
    folds = outer_folds(shuffled, 0)
    assert (log["seed"], log["outer_fold"]) == (0, 0)
    assert log["scored"] == np.flatnonzero(folds == 0).tolist()
    assert log["indices"]["selection"] == sorted(
        np.concatenate([s.validation for s in inner_folds(shuffled, folds, 0, 0)])
    )
    assert seconds > 0


def test_the_limit_and_the_short_forest_follow_the_protocol():
    assert LIMIT_SECONDS == 288  # 2 hours over 5 seeds x 5 folds
    assert [c for c in CANDIDATES if c not in SHORT_FOREST] == [("CF", "F4"), ("CF", "F5"), ("CF", "F6")]  # D55
    assert [c for c in CANDIDATES if c in SHORT_FOREST] == list(SHORT_FOREST)


@pytest.mark.parametrize(
    ("options", "seconds", "verdict"),
    [
        ([], 288.0, "PASS: keep the full grid"),
        ([], 288.1, "TOO SLOW: time again with --short-forest"),
        (["--short-forest"], 288.0, "PASS: use the short forest"),
        (["--short-forest"], 288.1, "TOO SLOW: stop and ask"),
    ],
)
def test_the_command_reports_the_verdict_and_saves_no_score(
    df, tmp_path, monkeypatch, capsys, options, seconds, verdict
):
    log = {"choice": "S-G1", "seconds": {"S": 1.0}, "scored": [1, 2]}
    asked = {}
    monkeypatch.setattr(rehearsal, "rehearse", lambda *a, **k: asked.update(k) or (log, seconds))
    monkeypatch.setattr(rehearsal, "load_real_file", lambda: df)
    main(options, directory=tmp_path)
    assert verdict in capsys.readouterr().out
    assert asked == {"candidates": SHORT_FOREST if options else CANDIDATES, "jobs": 3}
    assert [path.name for path in tmp_path.iterdir()] == ["timing.json"]
    assert "scored" not in (tmp_path / "timing.json").read_text()


@pytest.mark.slow
def test_the_real_features_with_shuffled_outcomes_reproduce_the_briefs_numbers():
    """About 5 minutes. The first check on ARM is the owner's Mac."""
    log, _ = rehearse(rehearsal.load_real_file(), ECON, jobs=3)
    for name, expected in REFERENCE.items():
        assert log["inner_scores"][name] == pytest.approx(expected, abs=0.0005), name
    assert (log["best"], log["choice"]) == ("S-G1", "S-G1")
    within = [n for n, gap in log["mean_difference"].items() if -gap <= log["standard_error"][n] + 1e-12]
    assert (len(log["inner_scores"]), len(within)) == (42, 10)
