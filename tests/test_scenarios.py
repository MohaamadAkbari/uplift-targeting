"""The monitoring rehearsal and the four scenarios (Phase 9 brief, step 4; D145, D151)."""

import copy
import json
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import commit, git, make_buying_campaign

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate.judge import JudgeError
from uplift_targeting.evaluate.judge_guard import FreezeError, RerunError, file_sha256
from uplift_targeting.features.build import FEATURES, build_features
from uplift_targeting.monitor import rehearsal, scenarios
from uplift_targeting.monitor.drift import build_reference
from uplift_targeting.monitor.rules import load_rules
from uplift_targeting.monitor.scenarios import (
    FOLDER,
    RESULTS,
    STARTED,
    World,
    as_expected,
    describe,
    invent_results,
    must_stop,
    run_scenarios,
    with_new_customers,
)
from uplift_targeting.serve.campaign import CAMPAIGNS
from uplift_targeting.serve.final_model import MANIFEST, MODEL, fit_final, load_final_model, save_final_model

ROOT = Path(__file__).resolve().parents[1]
ECON, RULES = load_economics(), load_rules()


# --- the rehearsal ----------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def measured():
    return rehearsal.measure(RULES)


def test_the_rehearsal_matches_the_brief(measured):
    assert rehearsal.compare(measured) == []


@pytest.mark.parametrize("name", rehearsal.REFERENCE)
def test_a_number_outside_its_tolerance_is_named(measured, name):
    expected, tolerance = rehearsal.REFERENCE[name]
    for wrong in (expected - tolerance - 0.1, expected + tolerance + 0.1, float("nan")):
        (problem,) = rehearsal.compare({**measured, name: wrong})
        assert name in problem


def test_another_window_or_interval_doesnt_match(monkeypatch):
    assert len(rehearsal.compare(rehearsal.measure(replace(RULES, window=3)))) >= 2

    def simple(b1, n1, b0, n0, level):
        p1, p0 = b1 / n1, b0 / n0
        half = 1.959964 * np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
        return p1 - p0, p1 - p0 - half, p1 - p0 + half

    monkeypatch.setattr(rehearsal, "newcombe", simple)
    assert len(rehearsal.compare(rehearsal.measure(RULES))) >= 2


def test_the_change_starts_with_the_fifth_campaign():
    full = rehearsal.EFFECT
    assert rehearsal.effects("dead").tolist() == [full] * 4 + [0] * 4
    assert rehearsal.effects("halved").tolist() == [full] * 4 + [full / 2] * 4


# --- invented customers and outcomes ----------------------------------------------------------------------------------


def test_forty_percent_are_replaced_by_new_web_customers():
    before = make_buying_campaign(2_000)[list(FEATURES)].assign(customer_id=[str(i) for i in range(2_000)])
    after = with_new_customers(before, np.random.default_rng(0))
    new = after["customer_id"].str.startswith("new-")
    assert len(after) == 2_000 and new.sum() == 800 and after["customer_id"].is_unique
    assert (after.loc[new, "newbie"] == 1).all() and (after.loc[new, "channel"] == "Web").all()
    stayed = after[~new].set_index("customer_id")
    pd.testing.assert_frame_equal(stayed, before.set_index("customer_id").loc[stayed.index])
    assert after.dtypes.equals(before.dtypes)


def plan_of(control, listed, others):
    groups = ["control"] * control + ["eligible"] * (listed + others)
    email = [None] * control + ["mens"] * listed + [None] * others
    ids = [str(i) for i in range(len(groups))]
    return pd.DataFrame({"customer_id": ids, "group": groups, "email": pd.array(email, dtype="string")})


def test_purchases_follow_the_two_rates_and_spend_is_a_real_amount():
    plan, world = plan_of(40_000, 40_000, 40_000), World(0.10, 0.20, np.array([30.0, 70.0]))
    found = invent_results(plan, world, np.random.default_rng(0), effect=0.20, mistakes=0.0)
    listed = plan["email"].notna()
    assert found.loc[listed, "converted"].mean() == pytest.approx(0.30, abs=0.01)
    assert found.loc[~listed, "converted"].mean() == pytest.approx(0.10, abs=0.01)
    assert set(found.loc[found["converted"] == 1, "spend"]) == {30.0, 70.0}
    assert (found.loc[found["converted"] == 0, "spend"] == 0).all()
    assert ((found["sent"] != "") == listed).all()


def test_a_broken_send_emails_a_tenth_of_the_control_group_and_they_react_to_it():
    plan, world = plan_of(40_000, 1_000, 1_000), World(0.10, 0.20, np.array([30.0]))
    found = invent_results(plan, world, np.random.default_rng(0), effect=0.20, mistakes=0.10)
    wrong = (plan["group"] == "control") & (found["sent"] != "")
    assert wrong.sum() == 4_000 and set(found.loc[wrong, "sent"]) == {"mens", "womens"}
    assert found.loc[wrong, "converted"].mean() == pytest.approx(0.30, abs=0.03)
    assert (found.loc[plan["email"].notna(), "sent"] == "mens").all()


# --- the run ----------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def data():
    return make_buying_campaign(4_000, seed=3)


@pytest.fixture(scope="module")
def built(tmp_path_factory, data):
    """A committed repository with a model and its drift reference, before the scenarios have run."""
    root = tmp_path_factory.mktemp("monitored") / "repo"
    (root / "reports").mkdir(parents=True)
    shutil.copy(ROOT / "reports" / "evaluation.json", root / "reports")
    save_final_model(fit_final(data, ECON), ECON, root / MODEL, root / MANIFEST, commit="abc")
    (root / ".gitignore").write_text("/outputs/\n/models/\n")
    git(root, "init", "-q")
    for key, value in (("user.email", "t@example.com"), ("user.name", "Test"), ("commit.gpgsign", "false")):
        git(root, "config", key, value)
    commit(root, "start")
    scores = load_final_model(root / MODEL, root / MANIFEST, ECON).predict(build_features(data))
    return root, {"model_sha256": file_sha256(root / MODEL), "groups": build_reference(data, scores)}


@pytest.fixture
def run(built, data, tmp_path, monkeypatch, measured):
    original, reference = built
    root = shutil.copytree(original, tmp_path / "repo")
    monkeypatch.setattr(scenarios, "check_package", lambda root: None)
    monkeypatch.setattr(rehearsal, "measure", lambda rules: measured)

    def go(**options):
        return run_scenarios(root, load_data=lambda root: data, reference=reference, rates=(0.05, 0.15), **options)

    go.root = root
    return go


@pytest.fixture(scope="module")
def finished(built, data, tmp_path_factory):
    """One whole run, for the tests that only look at it."""
    original, reference = built
    root = shutil.copytree(original, tmp_path_factory.mktemp("finished") / "repo")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(scenarios, "check_package", lambda root: None)
        saved = run_scenarios(root, load_data=lambda root: data, reference=reference, rates=(0.05, 0.15))
    return root, saved


def test_a_strong_effect_gives_the_four_expected_stories(finished):
    root, saved = finished
    assert {name: found["as_expected"] for name, found in saved["scenarios"].items()} == dict.fromkeys(
        ("S0", "S1", "S2", "S3"), True
    )
    assert must_stop(saved["scenarios"]) == []
    assert json.loads((root / RESULTS).read_text()) == saved
    assert saved["kind"] == "invented outcomes" and saved["run"]["commit"] == git(root, "rev-parse", "HEAD")


def test_nothing_goes_where_real_campaigns_are(finished):
    root, _ = finished
    assert not (root / CAMPAIGNS).exists() and not (root / "outputs" / "readings").exists()
    assert len(list((root / FOLDER).glob("S*/campaigns/S*"))) == 32
    assert git(root, "status", "--porcelain") == "?? reports/monitoring.json"


def test_the_scenarios_differ_only_from_the_fifth_campaign_on(finished):
    _, saved = finished
    for found in saved["scenarios"].values():
        for reading in found["readings"][:4]:
            assert reading["problems"] == [] and reading["drift"]["status"] == "ok"
            assert reading["lift_one"]["interval"]["estimate"] > 0.05


def test_every_buyer_spends_something(finished):
    for path in (finished[0] / FOLDER).glob("S*/results/*.csv"):
        results = pd.read_csv(path)
        assert ((results["spend"] > 0) == (results["converted"] == 1)).all()


def test_every_campaign_has_its_own_luck():
    draws = {scenarios._rng(RULES, name, number).random() for name in scenarios.SCENARIOS for number in range(9)}
    assert len(draws) == 36
    assert scenarios._rng(replace(RULES, scenario_seed=1), "S0", 1).random() not in draws


def test_the_table_is_short_and_says_what_it_is(finished):
    text = describe(finished[1])
    assert text.startswith("Every outcome is invented") and text.count("as expected") == 4
    assert "BROKEN" in text and "LIFT" in text and "look" in text


@pytest.mark.parametrize("gone", [None, RESULTS, "outputs"])
def test_it_runs_once_whatever_happens_to_its_files(finished, tmp_path, monkeypatch, gone):
    """Without its record in outputs/, as on a fresh clone, the committed results still stop a second run."""
    root = shutil.copytree(finished[0], tmp_path / "repo")
    commit(root, "the results")
    if gone == "outputs":
        shutil.rmtree(root / gone)
    elif gone:
        (root / gone).unlink()
        commit(root, "deleted")
    monkeypatch.setattr(scenarios, "check_package", lambda root: None)
    with pytest.raises(RerunError, match="reason"):
        run_scenarios(root)
    with pytest.raises(SystemExit, match="The scenarios didn't run"):
        scenarios.main([], root=root)


def test_it_needs_a_clean_tree(run):
    (run.root / "notes.txt").write_text("x")
    with pytest.raises(FreezeError, match="uncommitted"):
        run()
    assert not (run.root / STARTED).exists()  # refused before it starts, not at the end


def test_it_doesnt_start_if_the_rehearsal_is_wrong(run, monkeypatch):
    monkeypatch.setattr(rehearsal, "measure", lambda rules: dict.fromkeys(rehearsal.REFERENCE, 50.0))
    with pytest.raises(JudgeError, match="nothing was run"):
        run()
    assert not (run.root / STARTED).exists() and not (run.root / FOLDER).exists()


# --- what counts as expected ------------------------------------------------------------------------------------------


@pytest.fixture
def readings(finished):
    return copy.deepcopy({name: found["readings"] for name, found in finished[1]["scenarios"].items()})


def test_any_alert_in_the_healthy_story_is_unexpected(readings):
    readings["S0"][6]["alerts"] = ["drift"]
    assert not as_expected("S0", readings["S0"])


def test_a_lift_alert_that_never_comes_or_comes_too_early_is_a_miss(readings):
    early, never = copy.deepcopy(readings["S1"]), readings["S1"]
    early[3]["alerts"] = ["lift"]
    for reading in never:
        reading["alerts"] = []
    assert not as_expected("S1", early) and not as_expected("S1", never)


def test_new_customers_must_be_noticed_every_time_without_an_alert(readings):
    missed, loud = copy.deepcopy(readings["S2"]), readings["S2"]
    missed[7]["drift"]["statuses"]["channel"] = "ok"
    loud[5]["alerts"] = ["drift"]
    assert not as_expected("S2", missed) and not as_expected("S2", loud)


def test_a_broken_send_must_be_caught_every_time_and_show_no_number(readings):
    missed, shown = copy.deepcopy(readings["S3"]), readings["S3"]
    missed[4]["alerts"] = []
    shown[4]["lift_one"] = {"status": "ok"}
    assert not as_expected("S3", missed) and not as_expected("S3", shown)


def test_only_a_healthy_alert_or_a_missed_broken_send_stops_the_work():
    wrong = {name: {"as_expected": False} for name in ("S0", "S1", "S2", "S3")}
    assert must_stop(wrong) == ["S0", "S3"]
