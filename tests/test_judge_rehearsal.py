"""The rehearsal of the judging run: the same code on shuffled outcomes and invented scores (D106)."""

import json
from dataclasses import replace

import numpy as np
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import SEEDS, outer_folds
from uplift_targeting.evaluate import experiments, judge, judge_rehearsal
from uplift_targeting.evaluate.judge_guard import check_no_leak
from uplift_targeting.evaluate.judge_rehearsal import REFERENCE, compare_with_reference, invented_inputs, rehearse
from uplift_targeting.models import nested, official
from uplift_targeting.models.rehearsal import OUTCOMES, shuffle_outcomes

ECON = load_economics()


@pytest.fixture(scope="module")
def df():
    from conftest import make_buying_campaign

    return make_buying_campaign(1_500)


@pytest.fixture(scope="module")
def inputs(df, tmp_path_factory):
    return invented_inputs(df, ECON, tmp_path_factory.mktemp("logs"))


def test_the_outcomes_are_shuffled_and_the_scores_invented(df, inputs):
    shuffled = shuffle_outcomes(df)
    assert inputs.df[OUTCOMES].equals(shuffled[OUTCOMES])
    assert list(inputs.seeds) == list(SEEDS)
    for seed, run in inputs.seeds.items():
        assert (run.tau == np.random.default_rng(1000 + seed).normal(0, 0.05, len(df))).all()
        assert (run.folds == outer_folds(shuffled, seed)).all()
    assert tuple(inputs.choices) == ("TO-G2", "S-G3", "S-G2", "S-G2", "CT-G1")


def test_it_can_not_read_the_official_scores(df, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("the rehearsal read the official scores")

    for module, name in [
        (nested, "load_scores"),
        (official, "load_scores"),
        (experiments, "load_scores"),
        (experiments, "load_run"),
        (judge, "load_run"),
        (official, "recorded_scores"),
    ]:
        monkeypatch.setattr(module, name, refuse)
    rehearse(tmp_path, load_data=lambda root: df, n_boot=5)


def test_it_refuses_to_run_on_the_real_outcomes(df, tmp_path, monkeypatch):
    monkeypatch.setattr(judge_rehearsal, "shuffle_outcomes", lambda frame: frame.copy())
    monkeypatch.setattr(judge_rehearsal, "measure", lambda *a, **k: pytest.fail("a policy was valued"))
    with pytest.raises(RuntimeError, match="real outcomes"):
        rehearse(tmp_path, load_data=lambda root: df, n_boot=5)


def test_it_writes_to_the_rehearsal_folder_only_and_says_what_it_is(df, tmp_path):
    rehearse(tmp_path, load_data=lambda root: df, n_boot=5)
    written = {str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*") if path.is_file()}
    assert written and all(path.startswith("outputs/rehearsal/") for path in written)
    assert json.loads((tmp_path / judge_rehearsal.RESULTS).read_text())["kind"] == "rehearsal"


def test_the_comparison_sees_a_number_outside_the_tolerance():
    def filled(change=0.0, name="Profit, AIPW", column=0, bound=1):
        numbers = {key: [list(interval) for interval in row] for key, row in REFERENCE.items()}
        numbers[name][column][bound] += change
        return numbers

    assert compare_with_reference(filled()) == []
    assert compare_with_reference(filled(0.0004)) == []
    assert len(compare_with_reference(filled(0.0006))) == 1
    assert compare_with_reference(filled(0.004, "Conversions, in points")) == []
    assert len(compare_with_reference(filled(-0.006, "Conversions, in points", 1, 2))) == 1
    assert len(compare_with_reference(filled(float("nan")))) == 1


def test_the_reference_is_the_briefs_table():
    from pathlib import Path

    brief = (Path(__file__).resolve().parents[1] / "docs" / "06_manager_brief_phase6.md").read_text()
    for name, row in REFERENCE.items():
        for estimate, low, high in row:
            text = f"{estimate:+.4f} [{low:+.4f}, {high:+.4f}]".replace("-", "−")
            assert text in brief, name


# --- the direction: a strong planted effect must pass, and its opposite must not --------------------------------------


@pytest.fixture(scope="module")
def planted(tmp_path_factory):
    """New customers buy only if emailed; the others buy at one rate either way. The scores know who is new."""
    from conftest import make_campaign

    df = make_campaign(6_000)
    rng = np.random.default_rng(5)
    new, emailed = df["newbie"].to_numpy() == 1, df["emailed"].to_numpy()
    buys = rng.random(len(df)) < np.where(new, np.where(emailed, 0.5, 0.0), 0.05)
    df["conversion"], df["visit"], df["spend"] = buys.astype(int), buys.astype(int), np.where(buys, 100.0, 0.0)
    folder = tmp_path_factory.mktemp("planted")
    seeds = {}
    for seed in SEEDS:
        folds = outer_folds(df, seed)
        fitted = judge.fit_response(df, folds, seed, ECON, folder)
        # A response model that ranks at random, so that only the uplift scores know anything
        fitted = replace(fitted, response=rng.random(len(df)))
        seeds[seed] = judge.SeedInputs(folds, np.where(new, 1.0, -1.0) + rng.normal(0, 0.01, len(df)), fitted)
    mu = seeds[0].response.mu["profit"]
    return judge.Inputs(df, ECON, seeds, ["S-G1"] * 5, seeds[0].tau, mu)


def flipped(inputs):
    seeds = {seed: run._replace(tau=-run.tau) for seed, run in inputs.seeds.items()}
    return inputs._replace(seeds=seeds, tau_no_discount=-inputs.tau_no_discount)


def test_scores_that_find_a_strong_effect_pass_and_the_opposite_scores_do_not(planted):
    good = judge.measure(planted, n_boot=200)
    bad = judge.measure(flipped(planted), n_boot=200)
    for block in (good["main"]["profit"]["AIPW"], good["main"]["conversion"]["AIPW"], good["no_discount"]["profit"]):
        assert block["differences"]["response"][1] > 0 and block["values"]["uplift"][1] > 0
    for block in (bad["main"]["profit"]["AIPW"], bad["main"]["conversion"]["AIPW"], bad["no_discount"]["profit"]):
        assert block["differences"]["response"][2] < 0
    assert good["curves"]["profit"]["uplift"]["qini"][1] > 0 > bad["curves"]["profit"]["uplift"]["qini"][2]
    deciles = good["calibration"]["deciles"]
    assert deciles[0]["value"][0] > 1 > deciles[-1]["value"][0]


def test_the_invented_logs_pass_the_leak_guard(inputs, tmp_path):
    check_no_leak(inputs.seeds[0].folds, judge_rehearsal.invented_logs(inputs.seeds[0].folds), seed=0)


@pytest.mark.slow
def test_the_real_file_gives_the_briefs_numbers(tmp_path):
    """About 7 minutes. The outcomes are shuffled, so the numbers are noise: they check the code (D106)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    assert rehearse(tmp_path, load_data=lambda _: official.load_data(root)) == []
