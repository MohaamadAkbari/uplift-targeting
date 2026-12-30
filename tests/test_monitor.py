"""`make monitor`: one reading, the order of the campaigns, and what a broken one does to the others (D144-D150)."""

import json
import shutil

import numpy as np
import pandas as pd
import pytest
from conftest import make_campaign

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate.judge_guard import file_sha256
from uplift_targeting.features.build import FEATURES, build_features
from uplift_targeting.monitor.drift import DriftError, build_reference
from uplift_targeting.monitor.results import ResultsError
from uplift_targeting.monitor.rules import load_rules
from uplift_targeting.monitor.run import (
    HISTORY,
    READINGS,
    RESULTS,
    HistoryError,
    alerts,
    describe,
    main,
    monitor,
    out_of_date,
)
from uplift_targeting.serve.campaign import (
    ASSIGNMENTS,
    CAMPAIGN_ECONOMICS,
    CAMPAIGNS,
    NOTE,
    RUN,
    TARGETING_LIST,
    _customers_sha256,
    decide,
)

ECON, RULES = load_economics(), load_rules()
N = 6_000
IDS = [f"c{i}" for i in range(N)]
CUSTOMERS = make_campaign(N)[list(FEATURES)].assign(customer_id=IDS)
SCORES = np.random.default_rng(0).normal(size=N)
REFERENCE = {"model_sha256": "m" * 64, "groups": build_reference(CUSTOMERS, SCORES)}
WORKS, DEAD = 0.20, 0.02  # purchase rates of emailed customers; everyone else buys at 2%


def send(root, name, rate=WORKS, *, seed=None, mistakes=0, not_sent=0, wrong=0):
    """One campaign and its invented results, as the batch job and the shop would leave them."""
    folder = root / CAMPAIGNS / name
    folder.mkdir(parents=True)
    plan = decide(IDS, SCORES, ECON, name)
    plan.to_parquet(folder / ASSIGNMENTS, index=False)
    plan[plan["email"].notna()].to_csv(folder / TARGETING_LIST, index=False)
    inputs = {
        "customers_sha256": _customers_sha256(IDS, build_features(CUSTOMERS)),
        "model_sha256": REFERENCE["model_sha256"],
        "economics": {key: getattr(ECON, key) for key in CAMPAIGN_ECONOMICS},
    }
    hashes = {file: file_sha256(folder / file) for file in (TARGETING_LIST, ASSIGNMENTS)}
    (folder / RUN).write_text(json.dumps({"campaign": name, "inputs": inputs, "files_sha256": hashes}))

    listed = plan["email"].notna().to_numpy()
    sent = plan["email"].astype(object).where(listed, "").to_numpy(copy=True)
    sent[np.flatnonzero(plan["group"] == "control")[:mistakes]] = "mens"
    sent[np.flatnonzero(listed)[:not_sent]] = ""
    swapped = np.flatnonzero(listed)[not_sent : not_sent + wrong]
    sent[swapped] = np.where(sent[swapped] == "mens", "womens", "mens")
    rng = np.random.default_rng(sum(name.encode()) if seed is None else seed)
    buys = rng.random(N) < np.where(listed, rate, 0.02)
    results = pd.DataFrame(
        {"customer_id": plan["customer_id"], "sent": sent, "converted": buys.astype(int), "spend": 50.0 * buys}
    )
    (root / RESULTS).mkdir(parents=True, exist_ok=True)
    results.to_csv(root / RESULTS / f"{name}.csv", index=False)


def read(root, name, **options):
    return monitor(root, name, CUSTOMERS, reference=REFERENCE, **options)


def history(root):
    return [entry["campaign"] for entry in json.loads((root / READINGS / HISTORY).read_text())]


# --- a good reading ---------------------------------------------------------------------------------------------------


def test_four_healthy_campaigns(tmp_path):
    for number in range(1, 5):
        send(tmp_path, f"w{number}")
        reading = read(tmp_path, f"w{number}")
        assert reading["number"] == number and reading["alerts"] == []
        assert reading["lift"]["status"] == reading["profit"]["status"]
        assert reading["lift"]["status"] == ("ok" if number == 4 else "not enough campaigns yet")
    assert reading["lift"]["interval"]["low"] > 0
    assert reading["lift"]["buyers"]["emailed"] == 4 * reading["counts"]["emailed"]
    assert history(tmp_path) == ["w1", "w2", "w3", "w4"]
    assert json.loads((tmp_path / READINGS / "w4.json").read_text()) == reading


def test_a_dead_email_raises_the_lift_alert_and_names_the_runbook(tmp_path):
    for number in range(1, 5):
        send(tmp_path, f"w{number}", DEAD)
        reading = read(tmp_path, f"w{number}")
    assert reading["alerts"] == ["lift"]
    text = describe(reading, RULES)
    assert "ALERT, no clear lift" in text and "docs/runbook.md" in text


def test_every_reading_says_that_the_policy_failed(tmp_path):
    send(tmp_path, "w1")
    assert NOTE in describe(read(tmp_path, "w1"), RULES)


def test_the_unsent_emails_are_shown(tmp_path):
    send(tmp_path, "w1", not_sent=7)
    reading = read(tmp_path, "w1")
    assert reading["alerts"] == [] and "7 of" in describe(reading, RULES)


def test_profit_uses_each_campaigns_own_economics(tmp_path):
    for number in range(1, 5):
        send(tmp_path, f"w{number}")
    folder = tmp_path / CAMPAIGNS / "w2"
    before = [read(tmp_path, f"w{number}") for number in range(1, 5)][-1]["profit"]["interval"]["estimate"]
    run = json.loads((folder / RUN).read_text())
    run["inputs"]["economics"]["discount_rate"] = 0.0
    (folder / RUN).write_text(json.dumps(run))
    after = read(tmp_path, "w4")["profit"]["interval"]["estimate"]
    share_buying = pd.read_csv(tmp_path / RESULTS / "w2.csv").query("sent != '' and sent.notna()")["converted"].mean()
    assert after - before == pytest.approx(0.10 * 50 * share_buying / 4)


# --- a broken experiment ----------------------------------------------------------------------------------------------


def test_a_broken_campaign_gets_no_lift_and_no_profit(tmp_path):
    send(tmp_path, "w1", mistakes=60)
    reading = read(tmp_path, "w1")
    assert reading["alerts"] == ["broken_experiment"]
    assert reading["lift_one"] is reading["lift"] is reading["profit"] is None
    text = describe(reading, RULES)
    assert "BROKEN" in text and "points" not in text and "USD" not in text


def test_later_readings_leave_a_broken_campaign_out_and_say_so(tmp_path):
    for name, mistakes in (("w1", 0), ("w2", 60), ("w3", 0), ("w4", 0), ("w5", 0)):
        send(tmp_path, name, mistakes=mistakes)
        reading = read(tmp_path, name)
        if name == "w4":
            assert reading["lift"]["status"] == "not enough campaigns yet"  # only three can be read
    assert reading["left_out"] == ["w2"] and reading["lift"]["campaigns"] == 4
    assert "Left out, because their experiment was broken: w2" in describe(reading, RULES)


# --- a send that went wrong -------------------------------------------------------------------------------------------

LISTED = int(decide(IDS, SCORES, ECON, "w1")["email"].notna().sum())


def test_a_send_that_failed_completely_is_an_alert_from_the_first_campaign(tmp_path):
    send(tmp_path, "w1", DEAD, not_sent=LISTED)
    reading = read(tmp_path, "w1")
    assert reading["alerts"] == ["send"]
    assert reading["lift_one"]["interval"]  # the comparison is still fair, so it is still shown
    text = describe(reading, RULES)
    assert f"Sending: ALERT, {LISTED:,} of {LISTED:,}" in text and "No alerts" not in text


def test_another_campaigns_results_are_an_alert(tmp_path):
    """The email each customer gets depends on the campaign, so about half of them don't match."""
    send(tmp_path, "w1")
    send(tmp_path, "w2")
    shutil.copy(tmp_path / RESULTS / "w1.csv", tmp_path / RESULTS / "w2.csv")
    assert read(tmp_path, "w2")["alerts"] == ["send"]


@pytest.mark.parametrize("name", ["on_the_list_not_sent", "wrong_email_sent"])
def test_exactly_the_limit_is_not_an_alert(tmp_path, name):
    send(tmp_path, "w1")
    reading = read(tmp_path, "w1")
    for emailed in (20, 60, 17_300, 64_000):
        reading["counts"].update(emailed=emailed, on_the_list_not_sent=0, wrong_email_sent=0)
        reading["counts"][name] = emailed // 20
        assert alerts(reading, RULES) == []
        reading["counts"][name] += 1
        assert alerts(reading, RULES) == ["send"]


def test_a_few_failures_of_each_kind_are_not_added_up(tmp_path):
    send(tmp_path, "w1", not_sent=int(0.04 * LISTED), wrong=int(0.04 * LISTED))
    assert read(tmp_path, "w1")["alerts"] == []


def test_a_campaign_that_emails_nobody_has_no_send_to_check(tmp_path):
    send(tmp_path, "w1")
    reading = read(tmp_path, "w1")
    reading["counts"].update(emailed=0, on_the_list_not_sent=0, wrong_email_sent=0)
    assert alerts(reading, RULES) == []


def test_a_broken_experiment_and_a_bad_send_are_both_named(tmp_path):
    send(tmp_path, "w1", mistakes=60, not_sent=LISTED)
    assert read(tmp_path, "w1")["alerts"] == ["broken_experiment", "send"]


# --- the order --------------------------------------------------------------------------------------------------------


def test_an_old_campaign_is_read_again_as_it_was(tmp_path):
    """Later campaigns must not change what an earlier reading said."""
    first = {}
    for number in range(1, 7):
        send(tmp_path, f"w{number}", WORKS if number < 5 else DEAD)
        first[number] = read(tmp_path, f"w{number}")
    assert read(tmp_path, "w4") == first[4]
    assert history(tmp_path) == [f"w{number}" for number in range(1, 7)]


def test_the_history_survives_a_move_of_the_folder(tmp_path):
    for name in ("w1", "w2"):
        send(tmp_path / "old", name)
    read(tmp_path / "old", "w1")
    (tmp_path / "old").rename(tmp_path / "new")
    assert read(tmp_path / "new", "w2")["number"] == 2


def test_other_results_for_a_campaign_need_a_reason_which_is_kept(tmp_path):
    send(tmp_path, "w1")
    read(tmp_path, "w1")
    path = tmp_path / RESULTS / "w1.csv"
    pd.read_csv(path, keep_default_na=False).assign(converted=0, spend=0.0).to_csv(path, index=False)
    with pytest.raises(HistoryError, match="CORRECTED"):
        read(tmp_path, "w1")
    assert read(tmp_path, "w1", corrected="all returned")["number"] == 1
    pd.read_csv(path, keep_default_na=False).assign(converted=1).to_csv(path, index=False)
    read(tmp_path, "w1", corrected="no, all sold")
    (entry,) = json.loads((tmp_path / READINGS / HISTORY).read_text())
    assert [correction["reason"] for correction in entry["corrections"]] == ["all returned", "no, all sold"]


def test_after_a_correction_the_later_campaigns_are_named_until_they_are_read_again(tmp_path):
    for number in range(1, 6):
        send(tmp_path, f"w{number}")
        read(tmp_path, f"w{number}")
    assert out_of_date(tmp_path) == []
    before = json.loads((tmp_path / READINGS / "w5.json").read_text())
    path = tmp_path / RESULTS / "w3.csv"
    pd.read_csv(path, keep_default_na=False).assign(converted=0, spend=0.0).to_csv(path, index=False)
    read(tmp_path, "w3", corrected="all returned")
    assert out_of_date(tmp_path) == ["w4", "w5"]
    assert json.loads((tmp_path / READINGS / "w5.json").read_text()) == before  # named, and not rewritten

    send(tmp_path, "w6")
    read(tmp_path, "w6")  # a new reading already uses the corrected results
    assert out_of_date(tmp_path) == ["w4", "w5"]
    read(tmp_path, "w4")
    assert out_of_date(tmp_path) == ["w5"]
    assert read(tmp_path, "w5")["lift"] != before["lift"]
    assert out_of_date(tmp_path) == []


@pytest.mark.parametrize("content", ["{", "{}", '["w1"]', '[{"campaign": "w1"}]', ""])
def test_a_damaged_history_says_what_to_do(tmp_path, content):
    send(tmp_path, "w1")
    read(tmp_path, "w1")
    (tmp_path / READINGS / HISTORY).write_text(content)
    with pytest.raises(HistoryError, match="history.json is damaged.*backup.*oldest first"):
        read(tmp_path, "w1")
    assert (tmp_path / READINGS / HISTORY).read_text() == content


def test_an_earlier_campaign_whose_results_changed_stops_the_reading(tmp_path):
    for name in ("w1", "w2"):
        send(tmp_path, name)
    read(tmp_path, "w1")
    with (tmp_path / RESULTS / "w1.csv").open("a") as file:
        file.write("\n")
    with pytest.raises(ResultsError, match="'w1' have changed"):
        read(tmp_path, "w2")
    assert history(tmp_path) == ["w1"]  # a refused reading leaves no trace


def test_one_results_file_cant_be_two_campaigns(tmp_path):
    for name in ("w1", "w2"):
        send(tmp_path, name)
    read(tmp_path, "w1")
    with pytest.raises(HistoryError, match="already read as campaign 'w1'"):
        read(tmp_path, "w2", results=tmp_path / RESULTS / "w1.csv")


# --- drift needs the right customers and the right model --------------------------------------------------------------


def test_other_customers_are_refused(tmp_path):
    send(tmp_path, "w1")
    with pytest.raises(ResultsError, match="aren't the customers"):
        monitor(tmp_path, "w1", CUSTOMERS.assign(recency=1), reference=REFERENCE)


def test_a_reference_from_another_model_is_refused(tmp_path):
    send(tmp_path, "w1")
    with pytest.raises(DriftError, match="another model"):
        monitor(tmp_path, "w1", CUSTOMERS, reference={**REFERENCE, "model_sha256": "x" * 64})


def test_drift_is_read_even_when_the_experiment_is_broken(tmp_path):
    send(tmp_path, "w1", mistakes=60)
    shifted = {**REFERENCE, "groups": build_reference(CUSTOMERS, SCORES - 1)}
    reading = monitor(tmp_path, "w1", CUSTOMERS, reference=shifted)
    assert reading["alerts"] == ["broken_experiment", "drift"]
    assert "Drift: ALERT (PSI: score" in describe(reading, RULES)


def test_a_look_is_shown_but_is_not_an_alert(tmp_path):
    send(tmp_path, "w1")
    more_new = CUSTOMERS.assign(newbie=CUSTOMERS["newbie"].where(np.arange(N) > 0.4 * N, 1))
    looked = {**REFERENCE, "groups": build_reference(more_new, SCORES)}
    reading = monitor(tmp_path, "w1", CUSTOMERS, reference=looked)
    assert reading["drift"]["statuses"]["newbie"] == "look" and reading["alerts"] == []
    assert "Drift: look (PSI: newbie" in describe(reading, RULES)


# --- the command ------------------------------------------------------------------------------------------------------


def test_the_command_ends_with_what_to_read_again(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("uplift_targeting.monitor.drift.load_reference", lambda: REFERENCE)
    CUSTOMERS.to_csv(tmp_path / "customers.csv", index=False)
    options = ["--customers", str(tmp_path / "customers.csv")]
    for name in ("w1", "w2", "w3"):
        send(tmp_path, name)
        main([name, *options], root=tmp_path)
    assert "again" not in capsys.readouterr().out
    with (tmp_path / RESULTS / "w1.csv").open("a") as file:
        file.write("\n")
    main(["w1", *options, "--corrected", "a blank line"], root=tmp_path)
    assert capsys.readouterr().out.rstrip().endswith("Read these again, in this order: w2, w3")


def test_the_command_says_what_is_wrong_in_one_line(tmp_path):
    path = tmp_path / "customers.csv"
    CUSTOMERS.to_csv(path, index=False)
    with pytest.raises(SystemExit, match="Nothing was read or saved.*isn't a whole campaign"):
        main(["w1", "--customers", str(path)], root=tmp_path)
