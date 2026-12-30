"""What happened after a campaign: bad files are refused, and a broken experiment is never read (D147)."""

import json
import shutil

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate.judge_guard import file_sha256
from uplift_targeting.monitor.results import (
    COLUMNS,
    BrokenExperimentError,
    ResultsError,
    check_experiment,
    load_campaign,
    read_campaign,
    read_results,
    size_p_value,
)
from uplift_targeting.monitor.rules import load_rules
from uplift_targeting.serve.campaign import ASSIGNMENTS, RUN, TARGETING_LIST, decide

SHARE, LIMIT = 0.10, load_rules().size_limit
ECON = load_economics()


def write_campaign(folder, plan):
    """The files that the batch job leaves, without a model."""
    folder.mkdir(parents=True)
    plan.to_parquet(folder / ASSIGNMENTS, index=False)
    plan[plan["email"].notna()].to_csv(folder / TARGETING_LIST, index=False)
    hashes = {name: file_sha256(folder / name) for name in (TARGETING_LIST, ASSIGNMENTS)}
    run = {"campaign": folder.name, "inputs": {"economics": {"control_share": SHARE}}, "files_sha256": hashes}
    (folder / RUN).write_text(json.dumps(run))
    return folder


@pytest.fixture(scope="module")
def plan():
    n = 2_000
    return decide([f"{i:04d}" for i in range(n)], np.random.default_rng(0).normal(size=n), ECON, "c1")


@pytest.fixture(scope="module")
def written(plan, tmp_path_factory):
    return write_campaign(tmp_path_factory.mktemp("campaigns") / "c1", plan)


@pytest.fixture
def folder(written, tmp_path):
    return shutil.copytree(written, tmp_path / "c1")


@pytest.fixture
def results(plan):
    """Everything went as planned: the list was emailed, and one customer in fifty bought."""
    buys = np.arange(len(plan)) % 50 == 0
    return pd.DataFrame(
        {
            "customer_id": plan["customer_id"],
            "sent": plan["email"].astype(object).where(plan["email"].notna(), ""),
            "converted": buys.astype(int),
            "spend": np.where(buys, 40.5, 0.0),
        }
    )


def save(results, folder):
    path = folder.parent / "results.csv"
    results.to_csv(path, index=False)
    return path


def first(plan, group, *, would_email):
    """The place in the plan of one customer of this kind."""
    return int(np.flatnonzero((plan["group"] == group) & (plan["would_email"] == would_email))[0])


# --- a campaign that went as planned ----------------------------------------------------------------------------------


def test_a_good_campaign_is_read_whole(folder, plan, results):
    reading = read_campaign(folder, save(results, folder))
    assert reading.problems == ()
    assert reading.campaign == "c1"
    frame = reading.customers()
    assert frame["customer_id"].tolist() == plan["customer_id"].tolist()  # 0007 is still 0007
    assert frame["converted"].tolist() == results["converted"].tolist()
    assert frame["spend"].tolist() == results["spend"].tolist()
    frame["spend"] = 0.0  # a caller's changes stay its own
    assert reading.customers()["spend"].tolist() == results["spend"].tolist()
    assert reading.counts == {
        "customers": 2_000,
        "control": int((plan["group"] == "control").sum()),
        "emailed": int(plan["email"].notna().sum()),
        "control_would_email": int(((plan["group"] == "control") & plan["would_email"]).sum()),
        "on_the_list_not_sent": 0,
        "wrong_email_sent": 0,
    }


def test_the_order_of_the_file_changes_nothing(folder, results):
    expected = read_campaign(folder, save(results, folder)).customers()
    shuffled = read_campaign(folder, save(results.sample(frac=1, random_state=1), folder)).customers()
    pd.testing.assert_frame_equal(shuffled, expected)


def test_extra_columns_are_ignored(folder, results):
    assert list(read_results(save(results.assign(city="Oslo"), folder)).columns) == list(COLUMNS)


def test_a_purchase_can_be_free(folder, results):
    """A voucher can pay for everything. Only money without a purchase is impossible."""
    results.loc[0, "spend"] = 0.0
    assert results.loc[0, "converted"] == 1
    assert read_campaign(folder, save(results, folder)).problems == ()


# --- a bad results file is refused ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("spend", "-1", "negative"),
        ("spend", "", "must be a number"),
        ("spend", "inf", "must be a number"),
        ("spend", "$12", "must be a number"),
        ("spend", "12", "without a purchase"),
        ("converted", "2", "converted"),
        ("converted", "", "converted"),
        ("converted", "yes", "converted"),
        ("sent", "Mens", "sent"),
        ("sent", "none", "sent"),
        ("customer_id", "", "customer ID"),
    ],
)
def test_a_bad_value_is_refused(folder, results, column, value, message):
    results = results.astype(object)
    results.loc[1, column] = value  # customer 1 bought nothing
    with pytest.raises(ResultsError, match=message):
        read_campaign(folder, save(results, folder))


def test_a_repeated_customer_is_refused(folder, results):
    with pytest.raises(ResultsError, match="more than once"):
        read_campaign(folder, save(pd.concat([results, results.iloc[[5]]]), folder))


def test_one_missing_customer_is_refused(folder, results):
    with pytest.raises(ResultsError, match="missing.*1 customer .0007"):
        read_campaign(folder, save(results.drop(index=7), folder))


def test_an_unknown_customer_is_refused(folder, results):
    results.loc[len(results)] = ["stranger", "", 0, 0.0]
    with pytest.raises(ResultsError, match="not in the campaign.*1 customer .stranger"):
        read_campaign(folder, save(results, folder))


def test_an_id_that_lost_its_zeros_is_refused(folder, results):
    """A spreadsheet turns 0007 into 7. It must not be matched by guesswork."""
    results["customer_id"] = results["customer_id"].astype(int)
    with pytest.raises(ResultsError, match="not in the campaign"):
        read_campaign(folder, save(results, folder))


@pytest.mark.parametrize("column", COLUMNS)
def test_a_missing_column_is_refused(folder, results, column):
    with pytest.raises(ResultsError, match=column):
        read_campaign(folder, save(results.drop(columns=column), folder))


@pytest.mark.parametrize("column", COLUMNS)
def test_a_repeated_column_is_refused(folder, results, column):
    """Which of the two is right? Nobody can tell from the file."""
    twice = pd.concat([results, results[column]], axis=1)
    with pytest.raises(ResultsError, match=f"more than one column {column}"):
        read_results(save(twice, folder))


@pytest.mark.parametrize("rows", ["one", "all"])
def test_a_decimal_comma_is_refused_and_not_cut(folder, results, rows):
    """40,50 is two values in a CSV file. Read carelessly, it becomes 40."""
    path = save(results, folder)
    header, *lines = path.read_text().splitlines()
    last = 1 if rows == "one" else len(lines)
    lines = [line.replace(".", ",") if i < last else line for i, line in enumerate(lines)]
    path.write_text("\n".join([header, *lines]) + "\n")
    with pytest.raises(ResultsError, match="can't be read"):
        read_results(path)


def test_an_empty_file_is_refused(folder):
    path = folder.parent / "results.csv"
    path.write_text("")
    with pytest.raises(ResultsError, match="can't be read"):
        read_campaign(folder, path)


# --- a campaign that was changed after it was written is refused ------------------------------------------------------


@pytest.mark.parametrize("name", [TARGETING_LIST, ASSIGNMENTS])
def test_a_changed_campaign_is_refused(folder, results, name):
    path = folder / name
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ResultsError, match=f"{name}.*changed"):
        read_campaign(folder, save(results, folder))


@pytest.mark.parametrize("name", [TARGETING_LIST, ASSIGNMENTS, RUN])
def test_a_campaign_without_one_of_its_files_is_refused(folder, results, name):
    (folder / name).unlink()
    with pytest.raises(ResultsError, match=name):
        read_campaign(folder, save(results, folder))


def test_a_file_without_a_recorded_hash_is_refused(folder):
    run = json.loads((folder / RUN).read_text())
    del run["files_sha256"][ASSIGNMENTS]
    (folder / RUN).write_text(json.dumps(run))
    with pytest.raises(ResultsError, match="no hash"):
        load_campaign(folder)


def test_another_campaigns_folder_name_is_refused(folder):
    """The email each customer gets depends on the campaign's ID, so a renamed copy isn't the same campaign."""
    with pytest.raises(ResultsError, match="says that it is"):
        load_campaign(folder.rename(folder.parent / "c2"))


# --- a broken experiment is never read --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("group", "would_email", "problem"),
    [
        ("control", True, "control_emailed"),
        ("control", False, "control_emailed"),
        ("eligible", False, "off_list_emailed"),
    ],
)
def test_one_customer_emailed_by_mistake_is_caught(folder, plan, results, group, would_email, problem):
    results.loc[first(plan, group, would_email=would_email), "sent"] = "womens"
    reading = read_campaign(folder, save(results, folder))
    assert [found.name for found in reading.problems] == [problem]
    assert "1 " in reading.problems[0].detail
    with pytest.raises(BrokenExperimentError, match="not calculated"):
        reading.customers()


def test_every_problem_is_named_not_only_the_first(folder, plan, results):
    results["sent"] = "mens"
    names = [found.name for found in read_campaign(folder, save(results, folder)).problems]
    assert names == ["control_emailed", "off_list_emailed"]


def test_failed_deliveries_are_counted_but_break_nothing(folder, plan, results):
    """The comparison is by who was on the list, so it stays fair. The counts show that the email reached fewer."""
    listed = np.flatnonzero(plan["email"].notna())
    results.loc[listed[:3], "sent"] = ""
    other = {"mens": "womens", "womens": "mens"}
    results.loc[listed[3], "sent"] = other[results.loc[listed[3], "sent"]]
    reading = read_campaign(folder, save(results, folder))
    assert reading.problems == ()
    assert reading.counts["emailed"] == listed.size  # still everyone on the list
    assert reading.counts["on_the_list_not_sent"] == 3
    assert reading.counts["wrong_email_sent"] == 1


def sized(control, would, eligible, emailed):
    """A plan with these group sizes, sent as planned."""
    group = np.repeat(["control", "eligible"], [control, eligible])
    would_email = np.concatenate([np.arange(control) < would, np.arange(eligible) < emailed])
    listed = would_email & (group == "eligible")
    return pd.DataFrame(
        {
            "group": group,
            "would_email": would_email,
            "email": pd.array(np.where(listed, "mens", None), dtype="string"),
            "sent": np.where(listed, "mens", ""),
        }
    )


def test_the_first_real_campaign_passes():
    """demo-001 has few control customers who would have been emailed (p = 0.013). That is chance, not a fault."""
    assert check_experiment(sized(6_320, 1_808, 57_680, 17_304), SHARE, LIMIT) == ()


@pytest.mark.parametrize(
    ("sizes", "problem"),
    [
        ((6_000, 1_808, 58_000, 17_304), "control_size"),
        ((6_800, 1_920, 57_200, 17_304), "control_size"),
        ((6_400, 1_750, 57_600, 17_304), "comparison_size"),
        ((6_400, 2_100, 57_600, 17_304), "comparison_size"),
    ],
)
def test_groups_of_the_wrong_size_are_caught(sizes, problem):
    assert [found.name for found in check_experiment(sized(*sizes), SHARE, LIMIT)] == [problem]


def test_a_campaign_that_emails_nobody_has_no_comparison_to_check():
    assert check_experiment(sized(100, 0, 900, 0), SHARE, LIMIT) == ()


def test_healthy_group_sizes_are_almost_never_called_broken():
    """The limit is p < 0.001 for each of two tests, so at most about 2 healthy campaigns in 1,000."""
    counts, times = np.unique(np.random.default_rng(0).binomial(64_000, SHARE, 20_000), return_counts=True)
    tails = (counts < 6_200) | (counts > 6_600)  # the others are nowhere near the limit
    rare = zip(counts[tails], times[tails], strict=True)
    flagged = sum(n for c, n in rare if size_p_value(int(c), 64_000, SHARE) < LIMIT)
    assert 0 < flagged / 20_000 < 0.002
