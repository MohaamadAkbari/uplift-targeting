"""`make policy`: one descriptive run, after every check (ADR 0005 §6, D124), and its rehearsal."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import commit, git

from uplift_targeting.config import load_economics
from uplift_targeting.data.folds import FoldError, outer_folds
from uplift_targeting.evaluate import judge
from uplift_targeting.evaluate.judge import JudgeError
from uplift_targeting.evaluate.judge_guard import FreezeError, LeakError, RerunError
from uplift_targeting.models import official
from uplift_targeting.models.rehearsal import OUTCOMES, shuffle_outcomes
from uplift_targeting.policy import rehearsal, run
from uplift_targeting.policy.run import main, run_policy
from uplift_targeting.policy.simulator import SimulatorError

ROOT = Path(__file__).resolve().parents[1]
QUICK = {"n_boot": 20, "n_permutations": 100}


@pytest.fixture(scope="session")
def df(buying_campaign):
    return buying_campaign


@pytest.fixture(scope="module")
def judged_repo(scored_repo, tmp_path_factory, df):
    """The repository after pull request 7: the judge has run, and its numbers are committed."""
    root = tmp_path_factory.mktemp("judged") / "repo"
    shutil.copytree(scored_repo, root)
    (root / run.ADR_0005).write_text("the decision layer\n")
    commit(root, "ADR 0005")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(judge, "check_package", lambda root: None)
        judge.run_judge(root, load_data=lambda root: df, n_boot=QUICK["n_boot"])
    commit(root, "the verdict")
    return root


@pytest.fixture
def repo(judged_repo, tmp_path, monkeypatch):
    root = tmp_path / "repo"
    shutil.copytree(judged_repo, root)
    monkeypatch.setattr(run, "check_package", lambda root: None)
    return root


def go(repo, df, **changes):
    return run_policy(repo, **{"load_data": lambda root: df, **QUICK, **changes})


@pytest.fixture
def nothing_new_is_valued(repo, monkeypatch):
    """No number that isn't in evaluation.json already is computed or left behind."""
    for name in ("fit_per_email", "value_per_email"):
        monkeypatch.setattr(run, name, lambda *a, **k: pytest.fail("a per-email score was made or valued"))
    real = run.simulate

    def known_only(*args, **kwargs):
        assert kwargs.get("known_only"), "the simulator went on to new budgets"
        return real(*args, **kwargs)

    monkeypatch.setattr(run, "simulate", known_only)
    yield
    assert not (repo / run.RESULTS).exists() and not (repo / run.COPY).exists()


def test_an_honest_run_saves_everything_and_prints_no_result(repo, df, capsys):
    go(repo, df)
    saved = json.loads((repo / run.RESULTS).read_text())
    assert saved["kind"] == "official"
    assert saved["run"]["commit"] == git(repo, "rev-parse", "HEAD")
    assert len(saved["run"]["adr_0005_sha256"]) == 64
    assert saved["simulator"]["10%"]["budgets"]["60%"]
    assert saved["per_email"]["valued"] and saved["per_email"]["AIPW"]["differences"]["same_random"]
    assert saved["optimiser"]["customers"] == len(df)
    assert git(repo, "status", "--porcelain") == f"?? {run.RESULTS}"
    printed = capsys.readouterr().out
    assert printed and not re.search(r"[-+]?\d+\.\d|profit|\$", printed)


def test_it_uses_the_official_scores(repo, df, monkeypatch):
    seen = []
    real = run.measure_decisions
    monkeypatch.setattr(run, "measure_decisions", lambda inputs, **k: seen.append(inputs) or real(inputs, **k))
    go(repo, df)
    table = pd.read_parquet(repo / "outputs" / "scores" / "seed0.parquet")
    assert (seen[0].run.tau == table["tau"]).all()
    assert (seen[0].run.folds == outer_folds(df, 0)).all()


def test_nothing_per_email_is_valued_if_the_shuffle_test_fails(repo, df, monkeypatch):
    from uplift_targeting.data.checks import Propensity

    monkeypatch.setattr(run, "emails_look_alike", lambda *a, **k: Propensity(0.6, np.full(200, 0.5)))
    for name in ("fit_per_email", "value_per_email"):
        monkeypatch.setattr(run, name, lambda *a, **k: pytest.fail("a per-email score was made or valued"))
    go(repo, df)
    saved = json.loads((repo / run.RESULTS).read_text())
    assert saved["per_email"]["valued"] is False and saved["per_email"]["p_value"] < 0.01
    assert saved["optimiser"] is None and saved["simulator"]


@pytest.mark.usefixtures("nothing_new_is_valued")
class TestRefused:
    def test_an_uncommitted_change(self, repo, df):
        (repo / "src" / "code.py").write_text("version = 2\n")
        with pytest.raises(FreezeError):
            go(repo, df)

    def test_another_library_version(self, repo, df, monkeypatch):
        monkeypatch.setattr(judge, "versions", lambda: {**official.versions(), "lightgbm": "0.0.1"})
        with pytest.raises(JudgeError, match="lightgbm"):
            go(repo, df)

    @pytest.mark.parametrize("name", [judge.RESULTS, run.ADR_0005])
    def test_a_missing_verdict_or_protocol(self, repo, df, name):
        git(repo, "rm", "-q", str(name))
        commit(repo, "remove it")
        with pytest.raises(FileNotFoundError):
            go(repo, df)

    def test_a_changed_score(self, repo, df):
        path = repo / "outputs" / "scores" / "seed0.parquet"
        table = pd.read_parquet(path)
        table.loc[3, "tau"] += 1e-9
        table.to_parquet(path, index=False)
        with pytest.raises(RuntimeError):
            go(repo, df)

    def test_a_leak_in_the_logs(self, repo, df):
        path = repo / "outputs" / "selection" / "seed0_fold1.json"
        log = json.loads(path.read_text())
        log["indices"]["refit"].append(log["scored"][0])
        path.write_text(json.dumps(log))
        with pytest.raises(LeakError):
            go(repo, df)

    def test_a_held_out_row_in_a_no_discount_fit(self, repo, df, monkeypatch):
        real = run.fit_no_discount

        def leaky(*args):
            result = real(*args)
            result.logs[4]["indices"]["refit"].append(result.logs[4]["scored"][0])
            return result

        monkeypatch.setattr(run, "fit_no_discount", leaky)
        with pytest.raises(LeakError, match="fold 4"):
            go(repo, df)

    def test_data_whose_folds_are_not_the_frozen_ones(self, repo, df):
        changed = df.copy()
        buyer, other = np.flatnonzero(df["conversion"] == 1)[0], np.flatnonzero(df["conversion"] == 0)[0]
        changed.loc[changed.index[[buyer, other]], "conversion"] = [0, 1]
        with pytest.raises(FoldError):
            go(repo, changed)

    def test_data_that_does_not_give_the_judges_numbers(self, repo, df):
        with pytest.raises(SimulatorError):
            go(repo, df.assign(spend=2 * df["spend"]))

    def test_a_verdict_file_that_was_edited(self, repo, df):
        path = repo / judge.RESULTS
        numbers = json.loads(path.read_text())
        numbers["budgets"]["50%"]["profit"]["values"]["uplift"][0] += 0.001
        path.write_text(json.dumps(numbers))
        commit(repo, "edit the verdict")
        with pytest.raises(SimulatorError, match="50%"):
            go(repo, df)


class TestOnce:
    def refused(self, repo, df, error=RerunError):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(run, "measure_decisions", lambda *a, **k: pytest.fail("it ran again"))
            with pytest.raises(error):
                go(repo, df)

    def test_not_again_whatever_happens_to_its_files(self, repo, df):
        go(repo, df)
        (repo / run.RESULTS).unlink()
        self.refused(repo, df)  # deleted before it was committed
        shutil.copy(repo / run.COPY, repo / run.RESULTS)
        commit(repo, "the decisions")
        self.refused(repo, df)
        (repo / run.STARTED).unlink()
        self.refused(repo, df)  # a fresh clone
        go(repo, df, rerun_reason="a bug in the simulator")
        assert json.loads((repo / run.RESULTS).read_text())["run"]["rerun_reason"] == "a bug in the simulator"

    def test_an_interrupted_run_can_restart_on_the_same_commit_only(self, repo, df):
        def stop(*args, **kwargs):
            raise KeyboardInterrupt

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(run, "value_per_email", stop)
            with pytest.raises(KeyboardInterrupt):
                go(repo, df)
        assert not (repo / run.RESULTS).exists()
        before = git(repo, "rev-parse", "HEAD")
        (repo / "src" / "code.py").write_text("version = 2\n")
        commit(repo, "new code")
        self.refused(repo, df, JudgeError)
        git(repo, "reset", "-q", "--hard", before)
        go(repo, df)
        assert (repo / run.RESULTS).exists()

    @pytest.mark.parametrize("committed", [False, True])
    def test_code_that_changes_during_the_run_stops_it(self, repo, df, monkeypatch, committed):
        real = run.measure_decisions

        def edit(*args, **kwargs):
            (repo / "src" / "code.py").write_text("version = 2\n")
            if committed:
                commit(repo, "an edit during the run")
            return real(*args, **kwargs)

        monkeypatch.setattr(run, "measure_decisions", edit)
        with pytest.raises((FreezeError, JudgeError)):
            go(repo, df)
        assert not (repo / run.RESULTS).exists()


# --- the rehearsal ----------------------------------------------------------------------------------------------------


def test_the_rehearsal_uses_shuffled_outcomes_and_invented_scores(df, tmp_path):
    inputs = rehearsal.invented_inputs(df, load_economics(), tmp_path)
    shuffled = shuffle_outcomes(df)
    assert inputs.df[OUTCOMES].equals(shuffled[OUTCOMES])
    assert (inputs.run.tau == np.random.default_rng(1000).normal(0, 0.05, len(df))).all()


def test_the_rehearsal_refuses_real_outcomes_and_never_opens_the_official_scores(df, tmp_path, monkeypatch):
    for module, name in [(run, "load_official_scores"), (judge, "load_run"), (official, "load_scores")]:
        monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail("the rehearsal read the official scores"))
    rehearsal.rehearse(tmp_path, load_data=lambda root: df, **QUICK)
    written = {str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file()}
    assert written and all(path.startswith("outputs/rehearsal/") for path in written)
    monkeypatch.setattr(rehearsal, "shuffle_outcomes", lambda frame: frame.copy())
    with pytest.raises(RuntimeError, match="real outcomes"):
        rehearsal.rehearse(tmp_path, load_data=lambda root: df, **QUICK)


def test_the_reference_is_the_briefs_table():
    brief = (ROOT / "docs" / "07_manager_brief_phase7.md").read_text()
    for name, (estimate, low, high) in rehearsal.REFERENCE.items():
        assert f"{estimate:+.4f} [{low:+.4f}, {high:+.4f}]".replace("-", "−") in brief, name


def test_the_comparison_sees_a_number_outside_the_tolerance():
    numbers = {name: list(row) for name, row in rehearsal.REFERENCE.items()}
    assert rehearsal.compare_with_reference(numbers) == []
    numbers["Choice"][1] += 0.0006
    assert len(rehearsal.compare_with_reference(numbers)) == 1
    numbers["Choice"][1] = float("nan")
    assert len(rehearsal.compare_with_reference(numbers)) == 1


# --- the commands -----------------------------------------------------------------------------------------------------


def test_the_command_can_only_give_a_reason(monkeypatch):
    calls = []
    monkeypatch.setattr(run, "run_policy", lambda *a, **k: calls.append((a, k)))
    main([], root=ROOT)
    main(["--rerun-reason", "why"], root=ROOT)
    assert calls == [((ROOT,), {"rerun_reason": None}), ((ROOT,), {"rerun_reason": "why"})]
    with pytest.raises(SystemExit):
        main(["--budget", "0.2"], root=ROOT)
    assert run_policy.__kwdefaults__["n_boot"] == 2000 and run_policy.__kwdefaults__["n_permutations"] == 200


@pytest.mark.parametrize("script", ["policy.py", "policy_rehearsal.py"])
def test_the_scripts_start(script):
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / script), "--help"], capture_output=True, text=True)
    assert done.returncode == 0


def test_the_result_and_its_report_are_committed_together():
    assert (ROOT / run.RESULTS).exists() == (ROOT / run.REPORT).exists()


@pytest.mark.slow
def test_the_real_file_gives_the_briefs_numbers(tmp_path):
    assert rehearsal.rehearse(tmp_path, load_data=lambda _: official.load_data(ROOT)) == []
