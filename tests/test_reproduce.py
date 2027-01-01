"""`make reproduce` (D167): a difference is never missed, and nothing passes that wasn't rebuilt."""

import subprocess
from pathlib import Path

import pytest
from conftest import commit, git

from uplift_targeting import reproduce as module
from uplift_targeting.evaluate.judge_guard import FreezeError
from uplift_targeting.reproduce import (
    DATA,
    DIFFERENT,
    DRAWN,
    KEPT,
    NOT_HERE,
    NOT_REBUILT,
    SAME,
    SETTINGS,
    STEPS,
    Step,
    describe,
    main,
    reproduce,
)

ROOT = Path(__file__).resolve().parents[1]
BUILD = """
import os
import sys
from pathlib import Path

what = sys.argv[1]
if what == "crash":
    sys.exit("the data is missing")
if what == "report":
    Path("reports/a.md").write_text(Path("DATA").read_text() + "profit 0.0195\\n")
if what == "chart":
    Path("reports/a.png").write_bytes(b"drawn by " + os.urandom(8))
if what == "check":
    assert Path("configs/a.yaml").read_text() == "model: 1\\n", "another model"
if what == "where":
    Path("reports/a.md").write_text(os.environ["PYTHONPATH"])
""".replace("DATA", DATA.as_posix())
REPORT = Step("Report", ("build.py", "report"), writes=("reports/a.md",))
CHART = Step("Chart", ("build.py", "chart"), charts=("reports/a.png",))
CHECK = Step("Check", ("build.py", "check"), checks=("configs/a.yaml",))


@pytest.fixture
def repo(tmp_path):
    """A repository with one report, one chart and one setting, all of them right."""
    root = tmp_path / "repo"
    for folder in ("reports", "configs", DATA.parent):
        (root / folder).mkdir(parents=True)
    (root / "build.py").write_text(BUILD)
    (root / "reports/a.md").write_text("first line\nprofit 0.0195\n")
    (root / "reports/a.png").write_bytes(b"drawn on another computer")
    (root / "configs/a.yaml").write_text("model: 1\n")
    (root / DATA).write_text("first line\n")
    (root / ".gitignore").write_text("/data/\n/outputs/\n")
    git(root, "init", "-q")
    for key, value in (("user.email", "t@example.com"), ("user.name", "Test"), ("commit.gpgsign", "false")):
        git(root, "config", key, value)
    commit(root, "start")
    return root


def change(root, path, old, new):
    text = (root / path).read_text()
    assert old in text
    (root / path).write_text(text.replace(old, new))
    commit(root, "changed")


def statuses(outcomes):
    return {outcome.path: outcome.status for outcome in outcomes}


# --- what is compared -------------------------------------------------------------------------------------------------


def test_results_that_come_out_the_same(repo):
    found = reproduce(repo, [CHECK, REPORT, CHART])
    assert statuses(found) == {"configs/a.yaml": SAME, "reports/a.md": SAME, "reports/a.png": DRAWN}
    assert all(outcome.fine for outcome in found)


def test_one_changed_digit_is_caught_and_the_rebuilt_file_is_kept(repo):
    change(repo, "reports/a.md", "0.0195", "0.0196")
    (outcome,) = reproduce(repo, [REPORT])
    assert (outcome.status, outcome.detail, outcome.fine) == (DIFFERENT, "first at line 2", False)
    assert (repo / KEPT / "reports/a.md").read_text().endswith("0.0195\n")
    assert (repo / "reports/a.md").read_text().endswith("0.0196\n")  # the committed one stays


@pytest.mark.parametrize(("old", "new"), [("profit 0.0195\n", "profit 0.0195\nmore\n"), ("profit", "\nprofit")])
def test_added_lines_are_a_difference(repo, old, new):
    change(repo, "reports/a.md", old, new)
    assert statuses(reproduce(repo, [REPORT])) == {"reports/a.md": DIFFERENT}


def test_a_report_that_its_command_never_writes_doesnt_pass(repo):
    """It once did: the check compared the committed report with itself (D25)."""
    (outcome,) = reproduce(repo, [Step("Lazy", ("build.py", "nothing"), writes=("reports/a.md",))])
    assert (outcome.status, outcome.fine) == (NOT_REBUILT, False)


def test_a_chart_that_isnt_drawn_doesnt_pass(repo):
    (outcome,) = reproduce(repo, [Step("Lazy", ("build.py", "nothing"), charts=("reports/a.png",))])
    assert (outcome.status, outcome.fine) == (NOT_REBUILT, False)


def test_a_command_that_fails_is_named_and_the_others_still_run(repo):
    crash = Step("Crash", ("build.py", "crash"), writes=("reports/a.md",))
    first, second = reproduce(repo, [crash, CHART])
    assert (first.status, first.detail) == (NOT_REBUILT, "the data is missing")
    assert second.status == DRAWN


def test_a_check_that_refuses_is_a_failure(repo):
    change(repo, "configs/a.yaml", "1", "2")
    (outcome,) = reproduce(repo, [CHECK])
    assert outcome.status == NOT_REBUILT and "another model" in outcome.detail


# --- where it happens -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("figure", ["0.0195", "0.0196"])
def test_the_working_folder_stays_clean(repo, figure):
    if figure != "0.0195":
        change(repo, "reports/a.md", "0.0195", figure)
    before = (repo / "reports/a.png").read_bytes()
    reproduce(repo, [CHECK, REPORT, CHART])
    assert git(repo, "status", "--porcelain") == "" and (repo / "reports/a.png").read_bytes() == before


def test_uncommitted_changes_are_refused_because_the_copy_wouldnt_have_them(repo):
    (repo / "build.py").write_text("")
    with pytest.raises(FreezeError, match="uncommitted"):
        reproduce(repo, [REPORT])


def test_the_copys_own_code_runs_and_not_the_installed_one(repo):
    reproduce(repo, [Step("Where", ("build.py", "where"), writes=("reports/a.md",))])
    used = Path((repo / KEPT / "reports/a.md").read_text())
    assert used.parts[-2:] == ("repo", "src") and not used.is_relative_to(repo) and not used.exists()


def test_old_differences_are_cleared(repo):
    change(repo, "reports/a.md", "0.0195", "0.0196")
    reproduce(repo, [REPORT])
    change(repo, "reports/a.md", "0.0196", "0.0195")
    reproduce(repo, [REPORT])
    assert not (repo / KEPT).exists()


# --- the command ------------------------------------------------------------------------------------------------------


@pytest.fixture
def command(repo, monkeypatch):
    slow = Step("Slow", ("build.py", "chart"), charts=("reports/a.png",), slow=True)
    monkeypatch.setattr(module, "other_versions", lambda root: ["numpy 1.0, not 2.0"])

    def patched(root, *, everything):
        return reproduce(root, [REPORT, slow], everything=everything)

    monkeypatch.setattr(module, "reproduce", patched)
    return lambda *arguments: main(repo, arguments)


def test_the_command_says_that_everything_matches(command, capsys):
    command()
    said = capsys.readouterr().out
    assert said.rstrip().endswith("REPRODUCED: all 1 results") and "numpy" not in said
    command("--all")
    assert "REPRODUCED: all 2 results" in capsys.readouterr().out


def test_a_difference_fails_the_command_and_names_other_libraries(command, repo, capsys):
    change(repo, "reports/a.md", "0.0195", "0.0196")
    with pytest.raises(SystemExit) as stopped:
        command()
    said = capsys.readouterr().out
    assert stopped.value.code == 1
    assert "NOT REPRODUCED: 1 of 1" in said and "numpy 1.0, not 2.0" in said and str(KEPT) in said


def test_without_the_data_it_says_what_to_do(tmp_path):
    with pytest.raises(SystemExit, match="make data"):
        main(tmp_path, [])


def test_it_names_what_it_cant_rebuild():
    text = describe([module.Outcome("reports/a.md", SAME)], everything=False)
    assert all(path in text and reason in text for path, reason in NOT_HERE.items())
    assert "reports/data_checks.md" in text
    assert "reports/data_checks.md" not in describe([module.Outcome("reports/a.md", SAME)], everything=True)


# --- the real list ----------------------------------------------------------------------------------------------------


def test_every_committed_result_is_rebuilt_or_explained():
    """A new report can't be forgotten: it must be in STEPS, or in NOT_HERE with a reason."""
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "reports", "configs"], capture_output=True, text=True)
    rebuilt = [path for step in STEPS for path in (*step.writes, *step.checks, *step.charts)]
    assert sorted([*rebuilt, *NOT_HERE, *SETTINGS]) == sorted(tracked.stdout.split())


def test_every_script_exists_and_the_model_is_built_before_any_report_is_deleted():
    names = [step.name for step in STEPS]
    first_report = next(i for i, step in enumerate(STEPS) if step.writes or step.charts)
    assert names.index("Production model") < names.index("Drift reference") < first_report
    for step in STEPS:
        assert step.command[0] == "-m" or (ROOT / step.command[0]).is_file()
