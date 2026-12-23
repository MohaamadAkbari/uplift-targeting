"""reports/experiments.md: what was chosen, from the logs and the scores only (D95). It can't hold a result."""

import ast
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import SEEDS, fold_path, fold_sha256, outer_folds, save_folds
from uplift_targeting.evaluate import experiments
from uplift_targeting.evaluate.experiments import ExperimentsError, build_report, load_run, main
from uplift_targeting.evaluate.judge_guard import LeakError
from uplift_targeting.models.nested import cross_fit, load_scores, save_logs, save_scores
from uplift_targeting.models.official import scores_sha256

CANDIDATES = [("S", "G1"), ("S", "G2"), ("T", "G1"), ("CT", "G1")]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """An official run's files on an invented campaign, and no data file anywhere."""
    from conftest import make_campaign

    root = tmp_path_factory.mktemp("run")
    df = make_campaign(1_500)
    rng = np.random.default_rng(1)
    df["conversion"] = (rng.random(len(df)) < 0.2).astype(int)
    df["spend"] = np.where(df["conversion"] == 1, 80.0, 0.0)
    fold_hashes, hashes = {}, {}
    for seed in SEEDS:
        folds = outer_folds(df, seed)
        run = cross_fit(df, folds, seed, load_economics(), candidates=CANDIDATES)
        save_folds(folds, fold_path(seed, root / "outputs"))
        save_logs(run.logs, root / "outputs" / "selection")
        save_scores(run, folds, root / "outputs" / "scores" / f"seed{seed}.parquet")
        fold_hashes[seed], hashes[seed] = fold_sha256(folds), scores_sha256(run.tau)
    (root / "configs").mkdir()
    (root / "configs" / "folds.yaml").write_text(yaml.safe_dump({"outer_folds_sha256": fold_hashes}))
    (root / "configs" / "scores.yaml").write_text(yaml.safe_dump({"commit": "a" * 40, "scores_sha256": hashes}))
    return root


@pytest.fixture
def root(built, tmp_path):
    return Path(shutil.copytree(built, tmp_path / "copy"))


@pytest.fixture(scope="module")
def report(built):
    return build_report(load_run(built), load_economics())


def section(report, title):
    return report.split(f"## {title}")[1].split("\n## ")[0]


def cells(line):
    return [cell.strip().strip("*") for cell in line.strip("|").split("|")]


# --- no outcome, no result ----------------------------------------------------------------------------------------


def test_it_needs_no_data_file(root):
    assert not (root / "data").exists()
    main(root)
    assert (root / "reports" / "experiments.md").exists()


def test_the_code_can_not_value_anything():
    """ADR 0003 §10: no outer score meets an outcome before `make judge`. So the tools to do it aren't imported."""
    tree = ast.parse(Path(experiments.__file__).read_text())
    statements = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom | ast.Import)]
    imported = {alias.name for node in statements for alias in node.names}
    assert "uplift_policy" in imported  # who would be emailed needs the scores only
    forbidden = {
        "load",
        "load_data",
        "download",
        "customer_profit",
        "outcomes",
        "cross_fit",
        "fit_fold",
        "policy_value",
    }
    forbidden |= {"ipw_pseudo", "aipw_pseudo", "qini_curve", "qini_coefficient", "auuc", "paired_bootstrap"}
    assert not imported & forbidden


def test_the_report_claims_no_result(report):
    """A dollar amount, an interval or a verdict word would mean that a score had met an outcome."""
    for pattern in (r"\$|USD", r"\[[−+-]?\d", r"\b(earns|loses|beats|outperforms?|wins|better|worse|PASS|FAIL)\b"):
        assert not re.search(pattern, report), pattern
    assert "Nothing has been judged" in report.splitlines()[2]


# --- the files are checked first --------------------------------------------------------------------------------


def test_scores_that_do_not_match_the_recorded_hash_are_refused(root):
    path = root / "outputs" / "scores" / "seed3.parquet"
    shutil.copy(root / "outputs" / "scores" / "seed2.parquet", path)
    with pytest.raises((ExperimentsError, ValueError), match="seed ?3"):
        load_run(root)
    folds = load_run_folds(root, 3)
    run = type("Run", (), {"tau": np.zeros(folds.size), "model_id": np.full(folds.size, "x")})
    save_scores(run, folds, path)
    with pytest.raises(ExperimentsError, match="seed 3"):
        load_run(root)


def load_run_folds(root, seed):
    from uplift_targeting.data.folds import load_folds

    return load_folds(fold_path(seed, root / "outputs"))


def test_folds_that_do_not_match_the_frozen_ones_are_refused(root):
    shutil.copy(fold_path(1, root / "outputs"), fold_path(0, root / "outputs"))
    with pytest.raises(ExperimentsError, match="seed 0"):
        load_run(root)


def edit_log(root, change):
    path = root / "outputs" / "selection" / "seed4_fold2.json"
    log = json.loads(path.read_text())
    change(log)
    path.write_text(json.dumps(log))


def test_a_log_with_a_leak_is_refused(root):
    edit_log(root, lambda log: log["indices"]["refit"].append(log["scored"][0]))
    with pytest.raises(LeakError):
        load_run(root)


@pytest.mark.parametrize("field", ["choice", "best"])
def test_a_log_whose_choice_does_not_follow_from_its_scores_is_refused(root, field):
    def swap(log):
        log[field] = next(name for name in log["inner_scores"] if name != log[field])

    edit_log(root, swap)
    with pytest.raises(ExperimentsError, match="seed 4, fold 2"):
        load_run(root)


# --- the numbers ----------------------------------------------------------------------------------------------------


def test_every_choice_and_best_average_is_shown(built, report):
    rows = [cells(line) for line in section(report, "What each fold chose").splitlines() if line.startswith("|")]
    for seed in SEEDS:
        row = next(row for row in rows if row[0] == str(seed))
        for k, cell in enumerate(row[1:6]):
            log = json.loads((built / "outputs" / "selection" / f"seed{seed}_fold{k}.json").read_text())
            assert cell == f"{log['choice']} ({log['best']})"


def test_the_counts_add_up_to_25(report):
    rows = [cells(line) for line in section(report, "What each fold chose").splitlines() if line.startswith("|")]
    names = {"S-learner", "T-learner", "Class transformation"}
    counts = {row[0]: (int(row[1]), int(row[2])) for row in rows if row[0] in names}
    assert set(counts) == names
    assert [sum(values) for values in zip(*counts.values(), strict=True)] == [25, 25]


def test_the_warning_stands_above_the_inner_scores(report):
    text = section(report, "Inner scores")
    assert text.index("not a measure of performance") < text.index("| Learner")


def test_each_learners_best_row_and_its_gap_are_shown(built, report):
    rows = [cells(line) for line in section(report, "Inner scores").splitlines() if line.startswith("| S-learner")]
    assert len(rows) == 2  # its score, and its gap to the fold's best
    for k in range(5):
        log = json.loads((built / "outputs" / "selection" / f"seed0_fold{k}.json").read_text())
        means = {name: np.mean(log["inner_scores"][name]) for name in ("S-G1", "S-G2")}
        name = max(means, key=means.get)
        gap, error = log["mean_difference"][name], log["standard_error"][name]
        assert rows[0][k + 1] == f"{means[name]:+.4f} ({name[2:]})"
        assert rows[1][k + 1] == f"{gap:+.4f} ± {error:.4f}".replace("+0.0000 ± 0.0000", "best")


def test_the_shares_come_from_the_scores_and_the_frozen_policy(built, report):
    rows = [cells(line) for line in section(report, "Who would be emailed").splitlines() if line.startswith("|")]
    for seed in SEEDS:
        folds = load_run_folds(built, seed)
        tau, _ = load_scores(built / "outputs" / "scores" / f"seed{seed}.parquet", folds)
        row = next(row for row in rows if row[0] == str(seed))
        emailed = 0
        for k in range(5):
            mine = np.sort(tau[folds == k])[::-1]
            count = int((mine[: int(0.3 * mine.size + 1e-9)] > 0).sum())
            emailed += count
            assert row[k + 1] == f"{np.mean(mine > 0):.1%} / {count / mine.size:.1%}"
        assert row[6] == f"{emailed / tau.size:.1%}"


@pytest.mark.parametrize(
    ("choices", "expected"),
    [
        (["S-G1", "CT-G1", "S-G1", "S-G2", "CT-G1"], "folds 1 and 4 chose class transformation"),
        (["S-G1", "S-G1", "S-G1", "CT-G1", "S-G1"], "fold 3 chose class transformation"),
        (["S-G1", "S-G1", "S-G1", "T-G1", "S-G1"], None),
    ],
)
def test_seed_0s_class_transformation_folds_are_named(built, choices, expected):
    """D92: there, the guardrail checks purchases and not profit."""
    runs = load_run(built)
    logs = [{**log, "choice": choice} for log, choice in zip(runs[0].logs, choices, strict=True)]
    text = section(build_report({**runs, 0: runs[0]._replace(logs=logs)}, load_economics()), "Who would be emailed")
    assert ("D92" in text) == (expected is not None)
    assert expected is None or expected in text


@pytest.mark.parametrize(
    ("choices", "expected"),
    [
        (
            ["TO-G2", "S-G3", "S-G2", "S-G2", "CT-G1"],
            "the S-learner in 3 of its 5 folds, the transformed outcome in 1 and class transformation in 1.",
        ),
        (["CF-F1", "CF-F2", "T-G1", "T-G2", "CF-F1"], "the causal forest in 3 of its 5 folds and the T-learner in 2."),
        (["S-G1"] * 5, "the S-learner in 5 of its 5 folds."),
    ],
)
def test_the_first_line_counts_seed_0s_choices(choices, expected):
    first = experiments.headline([{"choice": choice} for choice in choices])
    assert f"chose {expected} Nothing has been judged yet" in first


def test_the_report_opens_with_the_first_line(built, report):
    assert report.splitlines()[2] == experiments.headline(load_run(built)[0].logs)


def test_the_report_is_the_same_every_time(root):
    main(root)
    first = (root / "reports" / "experiments.md").read_bytes()
    main(root)
    assert (root / "reports" / "experiments.md").read_bytes() == first
