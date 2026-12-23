"""The official scoring run (ADR 0003 §3 and §10; D94, D98, D99), on invented campaigns in a throwaway repository.

It can't be tried on the real outcomes first, so everything it refuses and everything it writes is tested here.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import SEEDS, FoldError, fold_sha256, outer_folds
from uplift_targeting.evaluate.judge_guard import FreezeError, LeakError, check_no_leak, load_selection_logs
from uplift_targeting.models import official
from uplift_targeting.models.nested import CANDIDATES, cross_fit, load_scores
from uplift_targeting.models.official import (
    OfficialRunError,
    main,
    recorded_scores,
    run_official,
    scores_sha256,
    verify,
)

ROOT = Path(__file__).resolve().parents[1]
QUICK = [("S", "G1"), ("T", "G1")]
ONE = [("S", "G1")]  # where the choice doesn't matter


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


@pytest.fixture(scope="module")
def df():
    from conftest import make_campaign

    frame = make_campaign(1_500)
    rng = np.random.default_rng(1)
    buys = rng.random(len(frame)) < np.where((frame["newbie"] == 1) & frame["emailed"], 0.4, 0.05)
    frame["conversion"] = buys.astype(int)
    frame["visit"] = np.maximum(frame["visit"], frame["conversion"])
    frame["spend"] = np.where(buys, (29.99 + rng.exponential(90, len(frame))).round(2), 0.0)
    return frame


@pytest.fixture
def repo(tmp_path, df, monkeypatch):
    """A clean repository with a frozen protocol and this campaign's fold hashes."""
    from uplift_targeting.evaluate.judge_guard import record_freeze

    for folder in ("docs/decisions", "configs", "src"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "src" / "code.py").write_text("version = 1\n")
    (tmp_path / ".gitignore").write_text("/outputs/\n")
    (tmp_path / official.ADR).write_text("the protocol\n")
    record_freeze(tmp_path / official.ADR, tmp_path / official.FREEZE)
    hashes = {seed: fold_sha256(outer_folds(df, seed)) for seed in SEEDS}
    (tmp_path / official.FOLD_HASHES).write_text(yaml.safe_dump({"outer_folds_sha256": hashes}))
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "commit.gpgsign", "false")
    commit(tmp_path, "start")
    monkeypatch.setattr(official, "check_package", lambda root: None)
    return tmp_path


def run(repo, df, **changes):
    return run_official(repo, **{"load_data": lambda root: df, "candidates": ONE, "jobs": 1, **changes})


@pytest.fixture
def nothing_may_be_fitted(monkeypatch):
    monkeypatch.setattr(official, "cross_fit", lambda *a, **k: pytest.fail("a model was fitted"))


# --- what it writes ---------------------------------------------------------------------------------------------


def test_it_scores_all_five_seeds_and_records_their_hashes(repo, df, capsys):
    run(repo, df, candidates=QUICK)
    record = yaml.safe_load((repo / official.SCORES).read_text())
    assert record["commit"] == git(repo, "rev-parse", "HEAD")
    assert set(record["versions"]) == {"python", "lightgbm", "econml", "scikit-learn", "numpy"}
    assert list(record["scores_sha256"]) == [0, 1, 2, 3, 4] == list(SEEDS)
    for seed in SEEDS:
        folds = outer_folds(df, seed)
        tau, model_id = load_scores(repo / "outputs" / "scores" / f"seed{seed}.parquet", folds)
        check_no_leak(folds, load_selection_logs(repo / "outputs" / "selection", seed), seed=seed, score_model=model_id)
        expected = cross_fit(df, folds, seed, load_economics(), candidates=QUICK)
        assert tau.tobytes() == expected.tau.tobytes()
        assert record["scores_sha256"][seed] == scores_sha256(expected.tau)
    assert recorded_scores(repo / official.SCORES) == record["scores_sha256"]

    # Progress only: the seed, the time and the chosen learners. Never a score (D95)
    lines = capsys.readouterr().out.splitlines()
    progress = [line for line in lines if line.startswith("seed ")]
    assert len(progress) == 5
    assert all(
        re.fullmatch(r"seed \d: [\d.]+ min, chosen: ((S|T)-G1 x\d(, )?)+; leak guard passed", p) for p in progress
    )
    assert not re.search(r"\d\.\d{3}|profit|qini|\$", "\n".join(lines), re.IGNORECASE)


def test_the_hash_is_of_the_scores_in_file_order():
    tau = np.array([0.5, -0.25, 1.0])
    assert scores_sha256(tau) == scores_sha256(tau.astype(">f8")) != scores_sha256(tau[::-1])
    assert scores_sha256(tau) != scores_sha256(np.nextafter(tau, 2))


# --- what it refuses, before any model is fitted --------------------------------------------------------------------


@pytest.mark.usefixtures("nothing_may_be_fitted")
class TestRefusedBeforeFitting:
    def test_an_uncommitted_change(self, repo, df):
        (repo / "src" / "code.py").write_text("version = 2\n")
        with pytest.raises(FreezeError, match="uncommitted"):
            run(repo, df)

    def test_a_changed_protocol(self, repo, df):
        (repo / official.ADR).write_text("another protocol\n")
        commit(repo, "change the protocol")
        with pytest.raises(FreezeError, match="changed since"):
            run(repo, df)

    @pytest.mark.parametrize("seed", SEEDS)
    def test_wrong_folds_for_any_seed(self, repo, df, seed):
        path = repo / official.FOLD_HASHES
        hashes = yaml.safe_load(path.read_text())
        hashes["outer_folds_sha256"][seed] = "0" * 64
        path.write_text(yaml.safe_dump(hashes))
        commit(repo, "another fold hash")
        with pytest.raises(FoldError, match=f"seed {seed}"):
            run(repo, df)

    def test_a_data_file_that_fails_its_checksum(self, repo):
        path = repo / "data" / "raw" / official.FILENAME
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not the real file")
        (repo / ".gitignore").write_text("/outputs/\n/data/\n")
        commit(repo, "ignore data")
        with pytest.raises(ValueError, match="SHA-256"):
            run_official(repo, candidates=QUICK, jobs=1)

    def test_a_second_official_run(self, repo, df):
        (repo / official.SCORES).write_text("scores_sha256: {0: abc}\n")
        commit(repo, "scores")
        with pytest.raises(OfficialRunError, match="already"):
            run(repo, df)
        assert (repo / official.SCORES).read_text() == "scores_sha256: {0: abc}\n"

    def test_a_restart_on_another_commit(self, repo, df):
        """D99: an interrupted run may restart, but only on the same code."""
        started = repo / "outputs" / "scores" / "run.json"
        started.parent.mkdir(parents=True)
        started.write_text(json.dumps({"commit": "f" * 40, "versions": official.versions()}))
        with pytest.raises(OfficialRunError, match="D99"):
            run(repo, df)

    def test_a_restart_with_other_library_versions(self, repo, df):
        started = repo / "outputs" / "scores" / "run.json"
        started.parent.mkdir(parents=True)
        old = {**official.versions(), "lightgbm": "0.0.1"}
        started.write_text(json.dumps({"commit": git(repo, "rev-parse", "HEAD"), "versions": old}))
        with pytest.raises(OfficialRunError, match="D99"):
            run(repo, df)


def test_another_copy_of_the_package_is_refused(tmp_path):
    """The recorded commit would name code that didn't run."""
    official.check_package(ROOT)
    with pytest.raises(OfficialRunError, match="install"):
        official.check_package(tmp_path)


# --- interruptions ----------------------------------------------------------------------------------------------


def interrupt_after(monkeypatch, seeds, then):
    """Do `then` in place of the run of the seed after `seeds`."""
    real, done = official.cross_fit, []

    def interrupted(df, folds, seed, *args, **kwargs):
        if len(done) == seeds:
            then()
        done.append(seed)
        return real(df, folds, seed, *args, **kwargs)

    monkeypatch.setattr(official, "cross_fit", interrupted)


def test_an_interrupted_run_keeps_finished_seeds_records_nothing_and_can_restart(repo, df, monkeypatch):
    def stop():
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        interrupt_after(patch, 2, stop)
        with pytest.raises(KeyboardInterrupt):
            run(repo, df)
    assert sorted(path.name for path in (repo / "outputs" / "scores").glob("*.parquet")) == [
        "seed0.parquet",
        "seed1.parquet",
    ]
    assert not (repo / official.SCORES).exists()
    run(repo, df)
    assert len(recorded_scores(repo / official.SCORES)) == 5


def test_a_restart_that_gives_other_scores_is_refused(repo, df, monkeypatch):
    run(repo, df)
    (repo / official.SCORES).unlink()  # as if it had stopped just before the end
    real = official.cross_fit

    def different(*args, **kwargs):
        result = real(*args, **kwargs)
        result.tau[0] += 1e-12
        return result

    before = (repo / "outputs" / "scores" / "seed0.parquet").read_bytes()
    monkeypatch.setattr(official, "cross_fit", different)
    with pytest.raises(OfficialRunError, match="seed 0"):
        run(repo, df)
    assert (repo / "outputs" / "scores" / "seed0.parquet").read_bytes() == before  # the evidence is kept
    assert not (repo / official.SCORES).exists()


@pytest.mark.parametrize("committed", [False, True])
def test_code_that_changes_during_the_run_stops_it(repo, df, monkeypatch, committed):
    """Worker processes read the code again for every seed, so an edit would mix two versions."""

    def edit():
        (repo / "src" / "code.py").write_text("version = 2\n")
        if committed:
            commit(repo, "an edit during the run")

    interrupt_after(monkeypatch, 1, edit)
    with pytest.raises((FreezeError, OfficialRunError)):
        run(repo, df)
    assert not (repo / official.SCORES).exists()


def test_a_leak_stops_the_run_and_records_nothing(repo, df, monkeypatch):
    real = official.save_logs

    def leaky(logs, directory):
        logs[1]["indices"]["selection"].append(logs[1]["scored"][0])
        return real(logs, directory)

    monkeypatch.setattr(official, "save_logs", leaky)
    with pytest.raises(LeakError):
        run(repo, df)
    assert not (repo / official.SCORES).exists()


# --- verifying --------------------------------------------------------------------------------------------------


def check(repo, df, **changes):
    return verify(repo, **{"load_data": lambda root: df, "candidates": ONE, "jobs": 1, **changes})


def test_verify_rebuilds_seed_0_and_touches_nothing_else(repo, df, capsys):
    run(repo, df)  # configs/scores.yaml is new and uncommitted here, as it will be for the owner
    files = [path for path in repo.rglob("*") if path.is_file() and ".git" not in path.parts]
    before = {path: path.read_bytes() for path in files}
    check(repo, df)
    assert "seed 0: identical" in capsys.readouterr().out
    assert {path: path.read_bytes() for path in files} == before
    commit(repo, "scores")
    check(repo, df)  # and after the commit


def test_verify_refuses_other_scores(repo, df):
    run(repo, df)
    path = repo / official.SCORES
    path.write_text(path.read_text().replace(recorded_scores(path)[0], "0" * 64))
    with pytest.raises(OfficialRunError, match="don't match"):
        check(repo, df)


def test_verify_refuses_changed_code_and_a_missing_record(repo, df, monkeypatch):
    with pytest.raises(OfficialRunError, match="no scores"):
        check(repo, df)
    run(repo, df)
    commit(repo, "scores")
    monkeypatch.setattr(official, "cross_fit", lambda *a, **k: pytest.fail("a model was fitted"))
    (repo / "src" / "code.py").write_text("version = 2\n")
    with pytest.raises(OfficialRunError, match="changed"):
        check(repo, df)
    commit(repo, "new code")
    with pytest.raises(OfficialRunError, match="changed"):
        check(repo, df)


# --- the command ------------------------------------------------------------------------------------------------


def test_the_command_has_no_way_to_change_the_run(monkeypatch):
    calls = []
    monkeypatch.setattr(official, "run_official", lambda *a, **k: calls.append(("run", a, k)))
    monkeypatch.setattr(official, "verify", lambda *a, **k: calls.append(("verify", a, k)))
    main([], root=ROOT)
    main(["--verify"], root=ROOT)
    assert calls == [("run", (ROOT,), {}), ("verify", (ROOT,), {})]
    for extra in (["--seeds", "0"], ["--jobs", "3"], ["--force"], ["--short-forest"]):
        with pytest.raises(SystemExit):
            main(extra, root=ROOT)
    assert len(calls) == 2


def test_the_official_settings_are_the_protocols():
    defaults = run_official.__kwdefaults__
    assert defaults["candidates"] is CANDIDATES and len(CANDIDATES) == 42  # D98
    assert defaults["jobs"] == 5
    assert verify.__kwdefaults__["candidates"] is CANDIDATES
    assert tuple(official.SEEDS) == (0, 1, 2, 3, 4)


def test_the_script_starts():
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "uplift.py"), "--help"], capture_output=True, text=True
    )
    assert done.returncode == 0 and "--verify" in done.stdout
