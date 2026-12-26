"""`make campaign`: who is emailed, what is written, and that a campaign is written once (D133-D138)."""

import json
import re
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import make_buying_campaign

from uplift_targeting.config import load_economics
from uplift_targeting.features.build import FEATURES
from uplift_targeting.models.rehearsal import OUTCOMES
from uplift_targeting.serve import campaign, campaign_rehearsal
from uplift_targeting.serve.assign import MENS, WOMENS, emails, in_control, tie_key
from uplift_targeting.serve.campaign import (
    ASSIGNMENTS,
    CAMPAIGNS,
    NOTE,
    RUN,
    TARGETING_LIST,
    CampaignError,
    decide,
    read_hillstrom_customers,
    run_campaign,
)
from uplift_targeting.serve.final_model import MANIFEST, MODEL, FinalModelError, fit_final, save_final_model

ROOT = Path(__file__).resolve().parents[1]
ECON = load_economics()
N = 5_000
IDS = [f"c{i}" for i in range(N)]


def scores(positive=0.8, distinct=50, seed=0):
    """Invented scores with many ties. About `positive` of them are above zero."""
    steps = np.random.default_rng(seed).integers(0, distinct, N)
    return (steps - (1 - positive) * distinct) / distinct


# --- the decision ---------------------------------------------------------------------------------------------------


def test_no_control_customer_is_emailed_and_the_control_group_is_the_hashes():
    plan = decide(IDS, scores(), ECON, "c1").set_index("customer_id")
    control = pd.Series(in_control(IDS, ECON.control_share), index=IDS)
    assert ((plan["group"] == "control") == control[plan.index]).all()
    assert plan.loc[plan["group"] == "control", ["email", "rank"]].isna().all().all()


def test_the_budget_is_a_share_of_the_customers_outside_the_control_group():
    plan = decide(IDS, scores(), ECON, "c1")
    outside = (plan["group"] == "eligible").sum()
    assert plan["email"].notna().sum() == int(0.3 * outside + 1e-9)


def test_it_emails_the_highest_scores_and_breaks_ties_by_hash():
    """Built a second way: sort the eligible customers with plain Python and take the first ones."""
    s = scores()
    control, key = in_control(IDS, 0.10), tie_key(IDS)
    eligible = [i for i in range(N) if not control[i]]
    expected = sorted(eligible, key=lambda i: (-s[i], int(key[i])))[: int(0.3 * len(eligible) + 1e-9)]
    plan = decide(IDS, s, ECON, "c1").dropna(subset=["email"]).sort_values("rank")
    assert plan["customer_id"].tolist() == [IDS[i] for i in expected]
    assert plan["rank"].tolist() == list(range(1, len(expected) + 1))
    cutoff = s[expected[-1]]
    assert (s[eligible] == cutoff).sum() > (s[expected] == cutoff).sum()  # the budget did cut through a tie


def test_control_customers_would_be_emailed_by_the_same_rule():
    """The flag must equal what happens if that one customer is let in: they rank above the last customer emailed."""
    s, key = scores(), tie_key(IDS)
    plan = decide(IDS, s, ECON, "c1").set_index("customer_id").loc[IDS]
    emailed = np.flatnonzero(plan["email"].notna())
    last = max((-s[i], int(key[i])) for i in emailed)
    for i in np.flatnonzero(plan["group"] == "control"):
        assert plan["would_email"].iloc[i] == ((-s[i], int(key[i])) < last)
    share = plan.groupby("group")["would_email"].mean()
    assert abs(share["control"] - share["eligible"]) < 0.06


def test_would_email_is_who_was_emailed_outside_the_control_group():
    plan = decide(IDS, scores(), ECON, "c1")
    outside = plan[plan["group"] == "eligible"]
    assert (outside["would_email"] == outside["email"].notna()).all()


def test_nobody_at_or_below_zero_is_emailed_and_the_control_group_follows_the_same_guardrail():
    """With budget to spare, every positive score is emailed, so every positive control customer would have been."""
    s = scores(positive=0.1)
    plan = decide(IDS, s, ECON, "c1").set_index("customer_id").loc[IDS]
    assert 0 < plan["email"].notna().sum() < 0.3 * (plan["group"] == "eligible").sum()
    assert np.array_equal(plan["would_email"].to_numpy(), s > 0)


def test_with_no_positive_score_nobody_is_emailed():
    plan = decide(IDS, np.zeros(N), ECON, "c1")
    assert plan["email"].isna().all() and not plan["would_email"].any()


def test_the_email_is_the_hashes_choice_and_not_the_scores():
    plan = decide(IDS, scores(), ECON, "c1").dropna(subset=["email"])
    assert plan["email"].tolist() == emails(plan["customer_id"].tolist(), "c1").tolist()
    assert set(plan["email"]) == {MENS, WOMENS}


def test_the_order_of_the_file_changes_nothing():
    s, order = scores(), np.random.default_rng(1).permutation(N)
    shuffled = decide([IDS[i] for i in order], s[order], ECON, "c1")
    pd.testing.assert_frame_equal(shuffled, decide(IDS, s, ECON, "c1"))


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_a_score_that_isnt_a_number_is_refused(bad):
    s = scores()
    s[3] = bad
    with pytest.raises(ValueError, match="finite"):
        decide(IDS, s, ECON, "c1")


# --- the job ----------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    """A folder with a model fitted on one invented campaign, and the judge's numbers."""
    root = tmp_path_factory.mktemp("serve")
    learner = fit_final(make_buying_campaign(8_000), ECON)
    save_final_model(learner, ECON, root / MODEL, root / MANIFEST, commit="abc")
    (root / "reports").mkdir()
    shutil.copy(ROOT / "reports" / "evaluation.json", root / "reports")
    return root


@pytest.fixture
def root(trained, tmp_path):
    shutil.copytree(trained, tmp_path / "repo")
    return tmp_path / "repo"


@pytest.fixture(scope="module")
def customers():
    """New customers, with their features only."""
    frame = make_buying_campaign(3_000, seed=5)[list(FEATURES)]
    return frame.assign(customer_id=[f"c{i}" for i in range(len(frame))])


def files(root, name="demo"):
    return {path.name: path.read_bytes() for path in (root / CAMPAIGNS / name).iterdir()}


def test_it_writes_three_files_and_leaves_nothing_else(root, customers):
    folder = run_campaign(root, customers, "demo")
    assert folder == root / CAMPAIGNS / "demo"
    assert set(files(root)) == {TARGETING_LIST, ASSIGNMENTS, RUN}
    assert [path.name for path in (root / CAMPAIGNS).iterdir()] == ["demo"]


def test_the_list_has_no_control_customer_no_score_and_the_warning_on_every_row(root, customers):
    folder = run_campaign(root, customers, "demo")
    targets = pd.read_csv(folder / TARGETING_LIST)
    assert list(targets.columns) == ["customer_id", "email", "rank", "note"]
    assert len(targets) > 100
    assert not in_control(targets["customer_id"].tolist(), ECON.control_share).any()
    assert (targets["note"] == NOTE).all() and "failed its test" in NOTE
    assert targets["rank"].tolist() == list(range(1, len(targets) + 1))


def test_the_assignments_hold_everyone(root, customers):
    folder = run_campaign(root, customers, "demo")
    everyone = pd.read_parquet(folder / ASSIGNMENTS)
    assert list(everyone.columns) == ["customer_id", "group", "would_email", "email", "rank", "score", "note"]
    assert set(everyone["customer_id"]) == set(customers["customer_id"])
    assert (everyone["note"] == NOTE).all()
    targets = pd.read_csv(folder / TARGETING_LIST)
    assert set(everyone.dropna(subset=["email"])["customer_id"]) == set(targets["customer_id"])


def test_the_run_file_counts_what_was_written(root, customers):
    folder = run_campaign(root, customers, "demo")
    run, everyone = json.loads((folder / RUN).read_text()), pd.read_parquet(folder / ASSIGNMENTS)
    assert run["verdict"] == "FAIL" and run["note"] == NOTE
    counts, control = run["counts"], everyone["group"] == "control"
    assert counts["customers"] == len(customers) == counts["control"] + counts["eligible"]
    assert counts["control"] == control.sum()
    assert counts["control_would_email"] == (control & everyone["would_email"]).sum()
    assert counts["emailed"] == everyone["email"].notna().sum() == counts["mens"] + counts["womens"]
    assert counts["scored_above_zero"] == (everyone["score"] > 0).sum()
    assert run["inputs"]["model_sha256"] in (root / MANIFEST).read_text()


def test_outcomes_in_the_file_change_nothing(root, customers):
    """The job picks its columns by name, so an outcome can't reach it even if the file holds one."""
    run_campaign(root, customers, "demo")
    clean = files(root)
    shutil.rmtree(root / CAMPAIGNS)
    run_campaign(root, customers.assign(spend=1e6, conversion=1, emailed=True, arm="x"), "demo")
    assert files(root) == clean


def test_hillstrom_is_read_without_its_outcomes(tmp_path, monkeypatch):
    path = tmp_path / "file.csv"
    frame = make_buying_campaign(50).rename(columns={"arm": "segment"}).drop(columns="emailed")
    frame.to_csv(path, index=False)
    monkeypatch.setattr(campaign, "verify", lambda p: p)
    read = read_hillstrom_customers(path)
    assert set(read.columns) == {"customer_id", *FEATURES}
    assert not set(read.columns) & {*OUTCOMES, "segment"}
    assert read["customer_id"].tolist() == list(range(50))


def test_the_same_campaign_again_changes_no_byte(root, customers):
    run_campaign(root, customers, "demo")
    before = files(root)
    run_campaign(root, customers.sample(frac=1, random_state=0), "demo")  # in another order, too
    assert files(root) == before


def test_the_same_inputs_give_identical_files_from_scratch(root, customers):
    run_campaign(root, customers, "demo")
    before = files(root)
    shutil.rmtree(root / CAMPAIGNS)
    run_campaign(root, customers, "demo")
    assert files(root) == before


def test_the_same_id_with_other_customers_is_refused(root, customers):
    run_campaign(root, customers, "demo")
    before = files(root)
    with pytest.raises(CampaignError, match="customers_sha256"):
        run_campaign(root, customers.assign(recency=5), "demo")
    with pytest.raises(CampaignError, match="customers_sha256"):
        run_campaign(root, customers.iloc[1:], "demo")
    assert files(root) == before


def test_the_same_id_with_another_budget_is_refused(root, customers):
    run_campaign(root, customers, "demo")
    with pytest.raises(CampaignError, match="economics"):
        run_campaign(root, customers, "demo", econ=replace(ECON, budget_share=0.2))


def test_the_same_inputs_with_another_result_are_refused(root, customers, monkeypatch):
    """The code changed, not the inputs. The first list stays: it may already have been sent."""
    run_campaign(root, customers, "demo")
    before = files(root)
    monkeypatch.setattr(campaign, "decide", lambda ids, s, *rest: decide(ids, -s, *rest))
    with pytest.raises(CampaignError, match="different"):
        run_campaign(root, customers, "demo")
    assert files(root) == before


@pytest.mark.parametrize("name", [TARGETING_LIST, ASSIGNMENTS])
def test_a_list_edited_afterwards_is_noticed(root, customers, name):
    path = run_campaign(root, customers, "demo") / name
    if name == TARGETING_LIST:
        path.write_text(path.read_text().replace("mens", "womens", 1))
    else:
        pd.read_parquet(path).assign(would_email=True).to_parquet(path, index=False)
    with pytest.raises(CampaignError, match="changed since"):
        run_campaign(root, customers, "demo")


@pytest.mark.parametrize("step", ["_write_list", "_write_assignments", "_write_run"])
def test_a_crash_halfway_leaves_nothing(root, customers, monkeypatch, step):
    def crash(*args):
        raise OSError("disk full")

    monkeypatch.setattr(campaign, step, crash)
    with pytest.raises(OSError, match="disk full"):
        run_campaign(root, customers, "demo")
    assert list((root / CAMPAIGNS).iterdir()) == []


def test_duplicate_customers_are_refused(root, customers):
    with pytest.raises(ValueError, match="more than once"):
        run_campaign(root, pd.concat([customers, customers.iloc[:1]]), "demo")
    assert not (root / CAMPAIGNS / "demo").exists()


def test_missing_columns_are_named(root, customers):
    with pytest.raises(ValueError, match="customer_id"):
        run_campaign(root, customers.drop(columns="customer_id"), "demo")
    with pytest.raises(ValueError, match="recency"):
        run_campaign(root, customers.drop(columns="recency"), "demo")


def test_a_model_that_isnt_the_recorded_one_writes_nothing(root, customers):
    with (root / MODEL).open("a") as file:
        file.write("\n")
    with pytest.raises(FinalModelError, match="SHA-256"):
        run_campaign(root, customers, "demo")
    assert not (root / CAMPAIGNS).exists()


def test_the_warning_is_refused_if_the_verdict_isnt_fail(root, customers):
    path = root / "reports" / "evaluation.json"
    judged = json.loads(path.read_text())
    judged["main"]["profit"]["AIPW"]["differences"]["response"] = [0.03, 0.01, 0.05]
    path.write_text(json.dumps(judged))
    with pytest.raises(CampaignError, match="verdict"):
        run_campaign(root, customers, "demo")


def test_a_small_campaign_says_stop(root, customers, capsys, monkeypatch):
    monkeypatch.setattr(campaign, "decide", lambda ids, s, *rest: decide(ids, np.where(s == s.max(), 1.0, -1.0), *rest))
    run_campaign(root, customers, "demo")
    assert re.search("fewer than 5%.*Stop and ask", capsys.readouterr().out, re.S)


# --- the rehearsal ----------------------------------------------------------------------------------------------------


def test_the_rehearsal_never_fits_on_the_real_outcomes(tmp_path, monkeypatch):
    real, seen = make_buying_campaign(3_000), []

    def spy(df, econ):
        seen.append(df)
        return fit_final(df, econ)

    shutil.copytree(ROOT / "reports", tmp_path / "reports")
    monkeypatch.setattr(campaign_rehearsal, "fit_final", spy)
    campaign_rehearsal.rehearse(tmp_path, load_data=lambda root: real)
    assert len(seen) == 1
    assert (seen[0]["spend"] != real["spend"]).any()
    assert sorted(seen[0]["spend"]) == sorted(real["spend"])
    assert not (tmp_path / MANIFEST).exists() and not (tmp_path / MODEL).exists()  # it can't pass for the real model
    assert not (tmp_path / CAMPAIGNS).exists()


def test_the_rehearsal_table_is_compared_with_its_tolerances():
    match = {name: value for name, (value, _) in campaign_rehearsal.REFERENCE.items()}
    assert campaign_rehearsal.compare_with_reference(match) == []
    for name, (value, tolerance) in campaign_rehearsal.REFERENCE.items():
        off = value[:-1] + [0] if isinstance(value, list) else value + 1.01 * (tolerance or 1)
        assert len(campaign_rehearsal.compare_with_reference({**match, name: off})) == 1


@pytest.mark.slow
def test_the_rehearsal_matches_the_brief(tmp_path):
    from uplift_targeting.models.official import load_data

    shutil.copytree(ROOT / "reports", tmp_path / "reports")
    assert campaign_rehearsal.rehearse(tmp_path, load_data=lambda root: load_data(ROOT)) == []


# --- the command ------------------------------------------------------------------------------------------------------


def test_it_works_where_there_is_no_git(root, customers, monkeypatch):
    """A slim image has no git at all, so asking for the commit must not stop the job."""
    monkeypatch.setenv("PATH", "/nowhere")
    monkeypatch.setenv("UPLIFT_COMMIT", "from-the-image")
    folder = run_campaign(root, customers, "demo")
    assert json.loads((folder / RUN).read_text())["commit"] == "from-the-image"


def test_the_command_reads_a_file_of_customers(root, customers, tmp_path):
    numbered = customers.assign(customer_id=[f"{i:05d}" for i in range(len(customers))])  # zeros in front must stay
    numbered.to_csv(tmp_path / "new.csv", index=False)
    campaign.main(["demo", "--customers", str(tmp_path / "new.csv")], root=root)
    written = pd.read_parquet(root / CAMPAIGNS / "demo" / ASSIGNMENTS)
    assert set(written["customer_id"]) == set(numbered["customer_id"])


def test_a_fresh_clone_is_told_everything_that_is_missing(tmp_path):
    with pytest.raises(SystemExit) as stop:
        campaign.main(["demo"], root=tmp_path)
    message = str(stop.value)
    assert "make final-model" in message and "make data" in message
    assert list(tmp_path.iterdir()) == []


def test_a_refusal_is_one_message_and_not_a_traceback(root, customers, tmp_path):
    customers.to_csv(tmp_path / "new.csv", index=False)
    with pytest.raises(SystemExit, match="campaign ID"):
        campaign.main(["../x", "--customers", str(tmp_path / "new.csv")], root=root)
