"""The judging run (ADR 0003 §10; D71, D87, D94, D105-D108), on invented campaigns in a throwaway repository.

It can run once on the real scores, so every check is tested here against its own planted fault, together with the rule
that no uplift score is valued when a check fails.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import SEEDS, FoldError, fold_path, fold_sha256, outer_folds, save_folds
from uplift_targeting.evaluate import baselines, judge
from uplift_targeting.evaluate.experiments import ExperimentsError
from uplift_targeting.evaluate.judge import JudgeError, main, run_judge
from uplift_targeting.evaluate.judge_guard import FreezeError, LeakError, RerunError, record_freeze
from uplift_targeting.models import official

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


@pytest.fixture(scope="module")
def df():
    from conftest import make_buying_campaign

    return make_buying_campaign(1_500)


@pytest.fixture(scope="module")
def template(tmp_path_factory, df):
    """A repository as pull request 6 leaves it: frozen protocol, five seeds of scores, and the baselines report."""
    root = tmp_path_factory.mktemp("judge") / "repo"
    for folder in ("docs/decisions", "configs", "src", "reports"):
        (root / folder).mkdir(parents=True)
    (root / "src" / "code.py").write_text("version = 1\n")
    (root / ".gitignore").write_text("/outputs/\n/data/\n")
    (root / official.ADR).write_text("the protocol\n")
    record_freeze(root / official.ADR, root / official.FREEZE)
    folds = {seed: outer_folds(df, seed) for seed in SEEDS}
    hashes = {seed: fold_sha256(values) for seed, values in folds.items()}
    (root / official.FOLD_HASHES).write_text(yaml.safe_dump({"outer_folds_sha256": hashes}))
    shutil.copy(ROOT / baselines.PRELIMINARY, root / baselines.PRELIMINARY)
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")
    commit(root, "start")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(official, "check_package", lambda root: None)
        official.run_official(root, load_data=lambda root: df, candidates=[("S", "G1")], jobs=1)
        patch.setattr(baselines, "check_folds", lambda *a: None)  # it reads this repository's own hashes
        results, logs = baselines.run_checked(df, load_economics(), root, root / "outputs" / "selection" / "response")
    report = baselines.build_report(results, logs, (root / baselines.PRELIMINARY).read_text(), load_economics())
    (root / judge.BASELINES).write_text(report)
    for seed in SEEDS:
        save_folds(folds[seed], fold_path(seed, root / "outputs"))
    commit(root, "phase 5")
    return root


@pytest.fixture
def repo(template, tmp_path, monkeypatch):
    root = tmp_path / "repo"
    shutil.copytree(template, root)
    monkeypatch.setattr(judge, "check_package", lambda root: None)
    return root


def run(repo, df, **changes):
    return run_judge(repo, **{"load_data": lambda root: df, "n_boot": 20, **changes})


@pytest.fixture
def nothing_is_valued(repo, monkeypatch):
    """No uplift score meets an outcome, and no number is left behind."""
    monkeypatch.setattr(judge, "measure", lambda *a, **k: pytest.fail("an uplift score met an outcome"))
    yield
    assert not (repo / judge.RESULTS).exists()
    assert not (repo / judge.COPY).exists()


@pytest.fixture
def nothing_is_fitted(monkeypatch):
    monkeypatch.setattr(judge, "fit_response", lambda *a, **k: pytest.fail("a model was fitted"))


# --- an honest run --------------------------------------------------------------------------------------------------


def test_an_honest_run_saves_its_numbers_and_prints_none(repo, df, capsys):
    run(repo, df)
    saved = json.loads((repo / judge.RESULTS).read_text())
    assert saved["kind"] == "official"
    head = git(repo, "rev-parse", "HEAD")
    recorded = yaml.safe_load((repo / official.SCORES).read_text())
    assert saved["run"]["commit"] == head
    assert saved["run"]["versions"] == recorded["versions"]
    assert saved["run"]["scores_sha256"] == {str(k): v for k, v in recorded["scores_sha256"].items()}
    assert saved["run"]["adr_0003_sha256"] == yaml.safe_load((repo / official.FREEZE).read_text())["adr_0003_sha256"]
    assert saved["run"]["attempts"] == [
        {"commit": head, "versions": recorded["versions"], "rerun_reason": None, "finished": True}
    ]
    assert list(saved["seeds"]) == ["0", "1", "2", "3", "4"]
    assert saved["settings"]["choices"] == ["S-G1"] * 5
    assert git(repo, "status", "--porcelain") == f"?? {judge.RESULTS}"  # nothing else in the repository changed

    printed = capsys.readouterr().out
    assert printed
    assert not re.search(r"[-+]?\d+\.\d|profit|qini|pass\b|fail|\$", printed, re.IGNORECASE)


def test_the_judge_values_the_official_scores(repo, df, monkeypatch):
    seen = []
    real = judge.measure
    monkeypatch.setattr(judge, "measure", lambda inputs, **k: seen.append(inputs) or real(inputs, **k))
    run(repo, df)
    (inputs,) = seen
    for seed in SEEDS:
        table = pd.read_parquet(repo / "outputs" / "scores" / f"seed{seed}.parquet")
        assert (inputs.seeds[seed].tau == table["tau"]).all()
        assert (inputs.seeds[seed].folds == outer_folds(df, seed)).all()
    assert inputs.df is df


# --- refused before anything is fitted ------------------------------------------------------------------------------


@pytest.mark.usefixtures("nothing_is_valued", "nothing_is_fitted")
class TestRefusedBeforeFitting:
    def test_an_uncommitted_change(self, repo, df):
        (repo / "src" / "code.py").write_text("version = 2\n")
        with pytest.raises(FreezeError, match="uncommitted"):
            run(repo, df)

    def test_another_copy_of_the_package(self, repo, df, monkeypatch):
        monkeypatch.setattr(judge, "check_package", official.check_package)
        with pytest.raises(official.OfficialRunError, match="package"):
            run(repo, df)

    @pytest.mark.parametrize("library", ["python", "lightgbm", "scikit-learn", "numpy", "econml"])
    def test_another_library_version(self, repo, df, monkeypatch, library):
        monkeypatch.setattr(judge, "versions", lambda: {**official.versions(), library: "0.0.1"})
        with pytest.raises(JudgeError, match=library):
            run(repo, df)

    def test_a_changed_protocol(self, repo, df):
        (repo / official.ADR).write_text("another protocol\n")
        commit(repo, "change the protocol")
        with pytest.raises(FreezeError, match="changed since"):
            run(repo, df)

    def test_a_data_file_that_fails_its_checksum(self, repo):
        path = repo / "data" / "raw" / official.FILENAME
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not the real file")
        with pytest.raises(ValueError, match="SHA-256"):
            run_judge(repo)

    @pytest.mark.parametrize("seed", SEEDS)
    def test_one_changed_score(self, repo, df, seed):
        path = repo / "outputs" / "scores" / f"seed{seed}.parquet"
        table = pd.read_parquet(path)
        table.loc[7, "tau"] = np.nextafter(table.loc[7, "tau"], 1)
        table.to_parquet(path, index=False)
        with pytest.raises(ExperimentsError, match=f"seed {seed}"):
            run(repo, df)

    @pytest.mark.parametrize("what", ["scores", "record", "logs"])
    def test_a_missing_seed(self, repo, df, what):
        if what == "scores":
            (repo / "outputs" / "scores" / "seed3.parquet").unlink()
        elif what == "logs":
            (repo / "outputs" / "selection" / "seed3_fold2.json").unlink()
        else:
            record = yaml.safe_load((repo / official.SCORES).read_text())
            del record["scores_sha256"][3]
            (repo / official.SCORES).write_text(yaml.safe_dump(record))
            commit(repo, "drop a seed")
        with pytest.raises((JudgeError, LeakError)):
            run(repo, df)

    @pytest.mark.parametrize("seed", SEEDS)
    def test_a_leak_in_the_uplift_logs(self, repo, df, seed):
        path = repo / "outputs" / "selection" / f"seed{seed}_fold1.json"
        log = json.loads(path.read_text())
        log["indices"]["refit"].append(log["scored"][0])
        path.write_text(json.dumps(log))
        with pytest.raises(LeakError):
            run(repo, df)

    def test_data_whose_folds_are_not_the_frozen_ones(self, repo, df):
        """Two customers with different arms swap outcomes: the file on disk is honest, the data in memory isn't."""
        changed = df.copy()
        buyer, other = np.flatnonzero(df["conversion"] == 1)[0], np.flatnonzero(df["conversion"] == 0)[0]
        changed.loc[changed.index[[buyer, other]], "conversion"] = [0, 1]
        with pytest.raises(FoldError):
            run(repo, changed)

    def test_a_reason_when_there_is_nothing_to_rerun(self, repo, df):
        with pytest.raises(JudgeError, match="nothing to rerun"):
            run(repo, df, rerun_reason="to be sure")


# --- refused after the fits, and still before any uplift score is valued --------------------------------------------


@pytest.mark.usefixtures("nothing_is_valued")
class TestRefusedBeforeValuing:
    def test_a_doubled_spend_column(self, repo, df):
        """The folds don't depend on spend, so only the baselines can show this (D107)."""
        with pytest.raises(JudgeError, match="baselines"):
            run(repo, df.assign(spend=2 * df["spend"]))

    def test_a_baselines_report_that_differs_by_one_character(self, repo, df):
        path = repo / judge.BASELINES
        path.write_text(path.read_text() + "\n")
        commit(repo, "edit the baselines")
        with pytest.raises(JudgeError, match="baselines"):
            run(repo, df)

    @pytest.mark.parametrize("seed", SEEDS)
    def test_a_held_out_row_in_a_response_log(self, repo, df, monkeypatch, seed):
        from uplift_targeting.evaluate import judge_fits

        real = judge_fits.save_logs

        def leaky(logs, directory):
            if logs[0]["seed"] == seed:
                logs[2]["indices"]["mu_fit"].append(logs[2]["scored"][0])
            return real(logs, directory)

        monkeypatch.setattr(judge_fits, "save_logs", leaky)
        with pytest.raises(LeakError, match="fold 2"):
            run(repo, df)

    def test_a_held_out_row_in_a_no_discount_fit(self, repo, df, monkeypatch):
        real = judge.fit_no_discount

        def leaky(*args):
            result = real(*args)
            result.logs[4]["indices"]["refit"].append(result.logs[4]["scored"][0])
            return result

        monkeypatch.setattr(judge, "fit_no_discount", leaky)
        with pytest.raises(LeakError, match="fold 4"):
            run(repo, df)

    def test_capped_models_fitted_on_other_customers(self, repo, df, monkeypatch):
        from uplift_targeting.evaluate import judge_fits

        real = judge_fits.fit_outcome_models
        monkeypatch.setattr(judge_fits, "fit_outcome_models", lambda X, y, t, rows, *a: real(X, y, t, rows[1:], *a))
        with pytest.raises(LeakError, match="capped"):
            run(repo, df)


# --- once -------------------------------------------------------------------------------------------------------------


@pytest.fixture
def judged(repo, df):
    run(repo, df)
    return repo


def stop(*args, **kwargs):
    raise KeyboardInterrupt


class TestOnce:
    def refused(self, repo, df, error):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(judge, "measure", lambda *a, **k: pytest.fail("the judge ran again"))
            with pytest.raises(error):
                run(repo, df)

    def test_not_again_while_the_result_is_uncommitted(self, judged, df):
        self.refused(judged, df, FreezeError)

    def test_not_again_once_the_result_is_committed(self, judged, df):
        commit(judged, "the verdict")
        self.refused(judged, df, RerunError)

    def test_not_again_from_a_fresh_clone(self, judged, df):
        """The outputs folder isn't in git, so only the committed file can show that the judge has run."""
        commit(judged, "the verdict")
        (judged / "outputs" / "judge" / "run.json").unlink()
        self.refused(judged, df, RerunError)

    def test_not_again_after_the_result_is_deleted(self, judged, df):
        """Finding Y3: the committed report alone would not show it."""
        (judged / judge.RESULTS).unlink()
        assert git(judged, "status", "--porcelain") == ""
        self.refused(judged, df, RerunError)

    @pytest.mark.parametrize("reason", ["", "   "])
    def test_a_blank_reason_is_no_reason(self, judged, df, reason):
        commit(judged, "the verdict")
        with pytest.raises(RerunError):
            run(judged, df, rerun_reason=reason)

    def test_a_blank_reason_does_not_help_after_the_result_is_deleted(self, judged, df):
        (judged / judge.RESULTS).unlink()
        with pytest.raises(RerunError):
            run(judged, df, rerun_reason="  ")

    def test_a_reason_is_recorded_with_every_earlier_attempt(self, judged, df):
        commit(judged, "the verdict")
        run(judged, df, rerun_reason="a bug in the share emailed")
        saved = json.loads((judged / judge.RESULTS).read_text())["run"]
        assert saved["rerun_reason"] == "a bug in the share emailed"
        assert [attempt["rerun_reason"] for attempt in saved["attempts"]] == [None, "a bug in the share emailed"]

    def test_an_interrupted_run_can_restart_on_the_same_commit(self, repo, df):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(judge, "measure", stop)
            with pytest.raises(KeyboardInterrupt):
                run(repo, df)
        assert not (repo / judge.RESULTS).exists()
        run(repo, df)
        attempts = json.loads((repo / judge.RESULTS).read_text())["run"]["attempts"]
        assert [attempt["finished"] for attempt in attempts] == [False, True]

    def test_an_interrupted_run_can_not_restart_on_another_commit(self, repo, df):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(judge, "measure", stop)
            with pytest.raises(KeyboardInterrupt):
                run(repo, df)
        (repo / "src" / "code.py").write_text("version = 2\n")
        commit(repo, "new code")
        self.refused(repo, df, JudgeError)

    def test_a_crash_while_saving_still_counts_as_judged(self, repo, df):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(judge.shutil, "copyfile", stop)
            with pytest.raises(KeyboardInterrupt):
                run(repo, df)
        assert (repo / judge.COPY).exists()  # the numbers aren't lost
        self.refused(repo, df, RerunError)

    @pytest.mark.parametrize("committed", [False, True])
    def test_code_that_changes_during_the_run_stops_it(self, repo, df, monkeypatch, committed):
        real = judge.measure

        def edit(*args, **kwargs):
            (repo / "src" / "code.py").write_text("version = 2\n")
            if committed:
                commit(repo, "an edit during the run")
            return real(*args, **kwargs)

        monkeypatch.setattr(judge, "measure", edit)
        with pytest.raises((FreezeError, JudgeError)):
            run(repo, df)
        assert not (repo / judge.RESULTS).exists()


# --- the command ------------------------------------------------------------------------------------------------------


def test_the_command_can_only_give_a_reason(monkeypatch):
    calls = []
    monkeypatch.setattr(judge, "run_judge", lambda *a, **k: calls.append((a, k)))
    main([], root=ROOT)
    main(["--rerun-reason", "why"], root=ROOT)
    assert calls == [((ROOT,), {"rerun_reason": None}), ((ROOT,), {"rerun_reason": "why"})]
    for extra in (["--seed", "1"], ["--force"], ["--budget", "0.2"], ["--resamples", "10"]):
        with pytest.raises(SystemExit):
            main(extra, root=ROOT)
    assert run_judge.__kwdefaults__["n_boot"] == 2000


def test_the_script_starts():
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "judge.py"), "--help"], capture_output=True, text=True
    )
    assert done.returncode == 0 and "--rerun-reason" in done.stdout


def test_the_real_judge_has_not_run_without_a_record():
    """Before the run there is no result; after it, both files are committed together (D108)."""
    assert (ROOT / judge.RESULTS).exists() == (ROOT / judge.REPORT).exists()
