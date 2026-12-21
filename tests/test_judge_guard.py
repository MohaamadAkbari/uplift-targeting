"""The judging run's safeguards (ADR 0003 §10; D51, D54): no leak, the protocol frozen, run once, a clean tree.

Written before the guard itself, so it states what the guard must refuse.
"""

import hashlib
import json
import subprocess

import numpy as np
import pytest

from uplift_targeting.evaluate.judge_guard import (
    FreezeError,
    LeakError,
    RerunError,
    check_clean_tree,
    check_freeze,
    check_no_leak,
    check_not_already_judged,
    load_selection_logs,
    record_freeze,
)

N = 100
FOLDS = np.arange(N) % 5


def honest_log(k, folds=FOLDS):
    """What a correct run records for outer fold k: everything fitted on the training rows, scores for the rest."""
    train = np.flatnonzero(folds != k).tolist()
    held = np.flatnonzero(folds == k).tolist()
    return {
        "seed": 0,
        "outer_fold": k,
        "model_id": f"seed0-fold{k}",
        "indices": {role: list(train) for role in ("inner_fit", "selection", "mu_fit", "refit")},
        "scored": held,
    }


def honest_logs():
    return [honest_log(k) for k in range(5)]


# --- the leak guard --------------------------------------------------------------------------------------------


def test_an_honest_run_passes():
    check_no_leak(FOLDS, honest_logs())


@pytest.mark.parametrize("role", ["inner_fit", "selection", "mu_fit", "refit"])
def test_a_held_out_customer_used_for_any_fitting_or_choosing_is_refused(role):
    logs = honest_logs()
    logs[2]["indices"][role].append(int(np.flatnonzero(FOLDS == 2)[0]))
    with pytest.raises(LeakError, match=f"fold 2.*{role}"):
        check_no_leak(FOLDS, logs)


def test_scores_must_cover_exactly_the_held_out_fold():
    logs = honest_logs()
    logs[1]["scored"] = logs[1]["scored"][:-1]  # one held-out customer left unscored
    with pytest.raises(LeakError, match="fold 1"):
        check_no_leak(FOLDS, logs)
    logs = honest_logs()
    logs[1]["scored"].append(int(np.flatnonzero(FOLDS == 3)[0]))  # scored a customer of another fold
    with pytest.raises(LeakError, match="fold 1"):
        check_no_leak(FOLDS, logs)


def test_every_fold_needs_exactly_one_log():
    with pytest.raises(LeakError, match="missing"):
        check_no_leak(FOLDS, honest_logs()[:4])
    with pytest.raises(LeakError, match="more than one"):
        check_no_leak(FOLDS, [*honest_logs(), honest_log(0)])


def test_a_score_must_come_from_its_own_folds_model():
    logs = honest_logs()
    with pytest.raises(LeakError, match="came from"):
        check_no_leak(FOLDS, logs, score_model=np.array([f"seed0-fold{(k + 1) % 5}" for k in FOLDS]))
    check_no_leak(FOLDS, logs, score_model=np.array([f"seed0-fold{k}" for k in FOLDS]))


def test_a_log_for_another_seed_is_refused():
    logs = honest_logs()
    logs[0]["seed"] = 1
    with pytest.raises(LeakError, match="seed"):
        check_no_leak(FOLDS, logs, seed=0)


def test_logs_load_from_json_files(tmp_path):
    for log in honest_logs():
        (tmp_path / f"seed0_fold{log['outer_fold']}.json").write_text(json.dumps(log))
    (tmp_path / "seed1_fold0.json").write_text(json.dumps({**honest_log(0), "seed": 1}))
    logs = load_selection_logs(tmp_path, seed=0)
    assert [log["outer_fold"] for log in logs] == [0, 1, 2, 3, 4]
    check_no_leak(FOLDS, logs)


# --- the freeze (D51) ------------------------------------------------------------------------------------------


def test_freeze_records_and_checks_the_protocols_sha256(tmp_path):
    adr = tmp_path / "0003.md"
    adr.write_text("protocol v1\n")
    freeze = tmp_path / "protocol_freeze.yaml"
    digest = record_freeze(adr, freeze)
    assert digest == hashlib.sha256(b"protocol v1\n").hexdigest()
    assert check_freeze(adr, freeze) == digest
    adr.write_text("protocol v2\n")
    with pytest.raises(FreezeError, match="changed"):
        check_freeze(adr, freeze)


def test_no_freeze_record_means_no_judging(tmp_path):
    adr = tmp_path / "0003.md"
    adr.write_text("protocol\n")
    with pytest.raises(FreezeError, match="not frozen"):
        check_freeze(adr, tmp_path / "missing.yaml")


# --- run once (D54) and a clean tree (D51) ------------------------------------------------------------------------


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "test")
    git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "README.md").write_text("x\n")
    git(tmp_path, "add", "README.md")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def test_a_committed_report_blocks_a_second_run(repo):
    report = repo / "reports" / "evaluation.md"
    check_not_already_judged(repo, report)  # nothing yet
    report.parent.mkdir()
    report.write_text("PASS\n")
    check_not_already_judged(repo, report)  # written but not committed: an unfinished first run
    git(repo, "add", "reports/evaluation.md")
    git(repo, "commit", "-q", "-m", "judged")
    with pytest.raises(RerunError, match="rerun-reason"):
        check_not_already_judged(repo, report)
    with pytest.raises(RerunError):
        check_not_already_judged(repo, report, rerun_reason="   ")
    assert check_not_already_judged(repo, report, rerun_reason="bug in bootstrap, D99") == "bug in bootstrap, D99"


def test_uncommitted_changes_block_judging(repo):
    check_clean_tree(repo)
    (repo / "README.md").write_text("changed\n")
    with pytest.raises(FreezeError, match="uncommitted"):
        check_clean_tree(repo)
    git(repo, "checkout", "--", "README.md")
    (repo / "new.py").write_text("print(1)\n")
    with pytest.raises(FreezeError, match="uncommitted"):
        check_clean_tree(repo)
