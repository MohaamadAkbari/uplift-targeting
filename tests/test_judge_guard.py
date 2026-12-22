"""The judging run's safeguards (ADR 0003 §10; D51, D54, D64, D75, D81): no leak, complete logs, the right folds, the
protocol frozen, run once, a clean tree.

Written before the guard itself, so it states what the guard must refuse.
"""

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml

from uplift_targeting.data.folds import HASHES_KEY, FoldError, fold_sha256, outer_folds
from uplift_targeting.evaluate.judge_guard import (
    FreezeError,
    LeakError,
    RerunError,
    check_clean_tree,
    check_freeze,
    check_no_leak,
    check_not_already_judged,
    load_selection_logs,
    preflight,
    record_freeze,
)

N = 100
FOLDS = np.arange(N) % 5
EMAILED = np.arange(N) % 3 != 0  # two thirds, as in the trial, in every fold
ROLES = ["inner_fit", "selection", "mu_fit", "refit"]


def honest_log(k, folds=FOLDS):
    """What a correct run records for outer fold k: everything fitted on the training rows, scores for the rest."""
    train = np.flatnonzero(folds != k).tolist()
    held = np.flatnonzero(folds == k).tolist()
    return {
        "seed": 0,
        "outer_fold": k,
        "model_id": f"seed0-fold{k}",
        "indices": {role: list(train) for role in ROLES},
        "scored": held,
    }


def honest_logs():
    return [honest_log(k) for k in range(5)]


def honest_response_logs():
    """The response model learns from emailed customers only; the outcome models behind Gamma use both groups (D75)."""
    logs = honest_logs()
    for log in logs:
        for role in ("inner_fit", "selection", "refit"):
            log["indices"][role] = [i for i in log["indices"][role] if EMAILED[i]]
    return logs


# --- the leak guard --------------------------------------------------------------------------------------------


def test_an_honest_run_passes():
    check_no_leak(FOLDS, honest_logs())


@pytest.mark.parametrize("role", ROLES)
def test_a_held_out_customer_used_for_any_fitting_or_choosing_is_refused(role):
    logs = honest_logs()
    logs[2]["indices"][role].append(int(np.flatnonzero(FOLDS == 2)[0]))
    with pytest.raises(LeakError, match=f"fold 2.*{role}"):
        check_no_leak(FOLDS, logs)


# Complete logs (D70, D75): a log that leaves rows out can hide a leak, so every role must match its allowed rows


def test_an_honest_response_run_passes():
    check_no_leak(FOLDS, honest_response_logs(), eligible=EMAILED)


@pytest.mark.parametrize("role", ROLES)
def test_a_role_with_no_rows_is_refused(role):
    logs = honest_logs()
    logs[2]["indices"][role] = []
    with pytest.raises(LeakError, match=f"fold 2.*{role}.*80 missing, 0 extra"):
        check_no_leak(FOLDS, logs)


@pytest.mark.parametrize("role", ROLES)
def test_a_role_with_one_training_row_missing_is_refused(role):
    logs = honest_logs()
    logs[2]["indices"][role].pop()
    with pytest.raises(LeakError, match=f"fold 2.*{role}.*1 missing, 0 extra"):
        check_no_leak(FOLDS, logs)


@pytest.mark.parametrize("role", ROLES)
def test_a_row_listed_twice_is_refused(role):
    logs = honest_logs()
    logs[2]["indices"][role].append(logs[2]["indices"][role][0])
    with pytest.raises(LeakError, match=f"fold 2.*{role}.*more than once"):
        check_no_leak(FOLDS, logs)


@pytest.mark.parametrize("role", ["inner_fit", "selection", "refit"])
def test_a_response_model_that_used_a_customer_who_was_not_emailed_is_refused(role):
    logs = honest_response_logs()
    logs[2]["indices"][role].append(int(np.flatnonzero((FOLDS != 2) & ~EMAILED)[0]))
    with pytest.raises(LeakError, match=f"fold 2.*{role}.*0 missing, 1 extra"):
        check_no_leak(FOLDS, logs, eligible=EMAILED)


def test_the_response_runs_outcome_models_still_need_every_training_row():
    logs = honest_response_logs()
    logs[2]["indices"]["mu_fit"] = [i for i in logs[2]["indices"]["mu_fit"] if EMAILED[i]]
    with pytest.raises(LeakError, match="fold 2.*mu_fit.*missing, 0 extra"):
        check_no_leak(FOLDS, logs, eligible=EMAILED)


def test_response_logs_do_not_pass_as_uplift_logs():
    with pytest.raises(LeakError, match="fold 0.*inner_fit.*missing"):
        check_no_leak(FOLDS, honest_response_logs())


def test_a_held_out_row_is_named_as_a_leak_even_when_rows_are_also_missing():
    logs = honest_logs()
    logs[2]["indices"]["refit"] = [int(np.flatnonzero(FOLDS == 2)[0])]
    with pytest.raises(LeakError, match="held-out rows were used for refit"):
        check_no_leak(FOLDS, logs)


def test_a_role_the_guard_does_not_know_is_refused():
    """Its rows would go unchecked: a held-out customer logged under a fifth role used to pass (D81)."""
    logs = honest_logs()
    logs[2]["indices"]["spend_fit"] = [int(np.flatnonzero(FOLDS == 2)[0])]
    with pytest.raises(LeakError, match="fold 2.*spend_fit"):
        check_no_leak(FOLDS, logs)


@pytest.mark.parametrize("bad", [0.9, 0.0, "0", True, None])
@pytest.mark.parametrize("field", ["refit", "scored"])
def test_a_row_number_must_be_a_whole_number(field, bad):
    """Each used to be read as a row, or to crash (D81). 0.0 == 0, but a float means the rows went wrong somewhere."""
    logs = honest_logs()
    rows = logs[1]["indices"]["refit"] if field == "refit" else logs[1]["scored"]
    rows[0] = bad  # fold 1 trains on row 0 and scores row 1
    with pytest.raises(LeakError, match=f"fold 1.*{field}.*whole number"):
        check_no_leak(FOLDS, logs)


def test_numpy_row_numbers_are_accepted():
    logs = honest_logs()
    for log in logs:
        log["indices"] = {role: np.array(rows) for role, rows in log["indices"].items()}
        log["scored"] = np.array(log["scored"], dtype=np.int32)
    check_no_leak(FOLDS, logs)


def test_two_folds_can_not_share_a_model_id():
    """With one ID for two folds, scores swapped between them would look right (D81)."""
    logs = honest_logs()
    logs[3]["model_id"] = logs[1]["model_id"]
    with pytest.raises(LeakError, match="fold 3.*seed0-fold1.*fold 1"):
        check_no_leak(FOLDS, logs)


def test_eligible_must_be_one_boolean_per_customer():
    with pytest.raises(LeakError, match="eligible"):
        check_no_leak(FOLDS, honest_response_logs(), eligible=EMAILED[:-1])
    with pytest.raises(LeakError, match="eligible"):  # row numbers, not a mask
        check_no_leak(FOLDS, honest_response_logs(), eligible=np.arange(N))


def test_nobody_eligible_does_not_let_empty_logs_through():
    logs = honest_logs()
    for log in logs:
        for role in ("inner_fit", "selection", "refit"):
            log["indices"][role] = []
    with pytest.raises(LeakError, match="no rows are allowed"):
        check_no_leak(FOLDS, logs, eligible=np.zeros(N, dtype=bool))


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


def test_the_real_protocol_is_still_frozen():
    """Fails if anyone edits ADR 0003, even its Status line (D59, H6)."""
    root = Path(__file__).resolve().parents[1]
    check_freeze(root / "docs/decisions/0003-evaluation-protocol.md", root / "configs/protocol_freeze.yaml")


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


# --- preflight: every check together ------------------------------------------------------------------------------


@pytest.fixture
def run(repo, campaign):
    """Everything an honest judging run hands to preflight, in a committed repository."""
    folds = outer_folds(campaign, seed=0)
    (repo / "adr.md").write_text("protocol\n")
    record_freeze(repo / "adr.md", repo / "freeze.yaml")
    (repo / "folds.yaml").write_text(yaml.safe_dump({HASHES_KEY: {0: fold_sha256(folds)}}))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "frozen")
    return {
        "repo": repo,
        "adr": repo / "adr.md",
        "freeze_file": repo / "freeze.yaml",
        "report": repo / "evaluation.md",
        "fold_hashes": repo / "folds.yaml",
        "df": campaign,
        "folds": folds,
        "logs": [honest_log(k, folds) for k in range(5)],
        "seed": 0,
        "score_model": np.array([f"seed0-fold{k}" for k in folds]),
    }


def test_preflight_passes_an_honest_run_and_returns_the_header(run):
    header = preflight(**run)
    assert header == {
        "commit": git(run["repo"], "rev-parse", "HEAD").stdout.strip(),
        "adr_0003_sha256": hashlib.sha256(b"protocol\n").hexdigest(),
        "folds_sha256": fold_sha256(run["folds"]),
        "rerun_reason": None,
    }


def test_preflight_refuses_a_fold_file_with_one_changed_row(run):
    """The logs agree with the edited folds, so the leak guard alone sees nothing wrong (review 02c, F4)."""
    changed = run["folds"].copy()
    changed[7] = (changed[7] + 1) % 5
    run["folds"], run["logs"] = changed, [honest_log(k, changed) for k in range(5)]
    run["score_model"] = np.array([f"seed0-fold{k}" for k in changed])
    check_no_leak(changed, run["logs"], seed=0, score_model=run["score_model"])
    with pytest.raises(FoldError, match="row 7"):
        preflight(**run)


def test_preflight_refuses_what_each_other_check_refuses(run):
    leaky = [honest_log(k, run["folds"]) for k in range(5)]
    leaky[2]["indices"]["refit"].append(leaky[2]["scored"][0])
    with pytest.raises(LeakError, match="fold 2.*refit"):
        preflight(**{**run, "logs": leaky})

    (run["repo"] / "stray.py").write_text("x = 1\n")
    with pytest.raises(FreezeError, match="uncommitted"):
        preflight(**run)
    (run["repo"] / "stray.py").unlink()

    run["adr"].write_text("protocol, edited\n")
    git(run["repo"], "commit", "-qam", "edit the protocol")
    with pytest.raises(FreezeError, match="changed"):
        preflight(**run)
    git(run["repo"], "revert", "--no-edit", "HEAD")

    run["report"].write_text("PASS\n")
    git(run["repo"], "add", "evaluation.md")
    git(run["repo"], "commit", "-q", "-m", "judged")
    with pytest.raises(RerunError):
        preflight(**run)
    assert preflight(**run, rerun_reason="D99")["rerun_reason"] == "D99"
