"""`make reproduce`: rebuild every committed result that can be rebuilt, and compare it with git (D167).

Everything runs in a throwaway copy of the last commit, so the working folder is never touched. Each report is deleted
there before its command runs: a report that is never written can't pass as "the same", which happened once (D25).

Charts can't be compared byte by byte, because their files depend on the computer's fonts and drawing library. They must
be drawn again, and the numbers behind them are compared through the report they belong to.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from uplift_targeting.data.hillstrom import FILENAME
from uplift_targeting.evaluate.judge_guard import FreezeError, check_clean_tree
from uplift_targeting.serve.final_model import MANIFEST, library_versions

DATA = Path("data/raw") / FILENAME
KEPT = Path("outputs/reproduce")  # what came out different, for a closer look
SAME, DRAWN, DIFFERENT, NOT_REBUILT = "the same", "drawn again", "DIFFERENT", "NOT REBUILT"


@dataclass(frozen=True)
class Step:
    """One command and the committed files it answers for."""

    name: str
    command: tuple[str, ...]  # for Python
    writes: tuple[str, ...] = ()  # deleted first, and compared afterwards
    checks: tuple[str, ...] = ()  # the command itself rebuilds these and refuses a difference
    charts: tuple[str, ...] = ()
    slow: bool = False


# The production model comes first: it refuses to be built when any committed file has changed
STEPS = (
    Step("Folds", ("-m", "uplift_targeting.data.folds"), checks=("configs/folds.yaml",)),
    Step("Production model", ("scripts/final_model.py",), checks=("configs/final_model.yaml",)),
    Step("Drift reference", ("scripts/monitor_reference.py",), checks=("configs/monitoring_reference.yaml",)),
    Step("Preliminary check", ("scripts/preliminary_check.py",), writes=("reports/preliminary_check.md",)),
    Step("Baselines", ("scripts/baselines.py",), writes=("reports/baselines.md",)),
    Step(
        "Evaluation report",
        ("scripts/evaluation.py",),
        writes=("reports/evaluation.md",),
        charts=("reports/figures/qini_profit.png", "reports/figures/qini_conversion.png"),
    ),
    Step("Decision-layer report", ("scripts/policy_report.py",), writes=("reports/decision_policy.md",)),
    Step("Monitoring report", ("scripts/monitor_report.py",), writes=("reports/monitoring.md",)),
    Step("Test design", ("scripts/design.py",), writes=("reports/test_design.md",)),
    Step("Data checks", ("scripts/data_checks.py",), writes=("reports/data_checks.md",), slow=True),
)

# Every other committed result, and why it isn't rebuilt here
NOT_HERE = {
    "configs/scores.yaml": "the official scores take over half an hour. `make uplift-verify` rebuilds one seed of five",
    "reports/experiments.md": "it needs the official scores, which aren't committed",
    "reports/evaluation.json": "the judging run happened once (D54)",
    "reports/decision_policy.json": "the decision layer's run happened once (D124)",
    "reports/monitoring.json": "the scenarios ran once (D151)",
}
# Written by hand, so there is nothing to rebuild
SETTINGS = ("configs/economics.yaml", "configs/monitoring.yaml", "configs/protocol_freeze.yaml", "reports/.gitkeep")


class ReproduceError(RuntimeError):
    """The rebuild can't start."""


@dataclass(frozen=True)
class Outcome:
    path: str
    status: str
    detail: str = ""

    @property
    def fine(self) -> bool:
        return self.status in (SAME, DRAWN)


def _first_difference(committed: bytes, rebuilt: bytes) -> str:
    try:
        old, new = committed.decode().splitlines(), rebuilt.decode().splitlines()
    except UnicodeDecodeError:
        return "not text"
    for number, (one, other) in enumerate(zip(old, new, strict=False), 1):
        if one != other:
            return f"first at line {number}"
    return f"{len(old)} lines became {len(new)}" if len(old) != len(new) else "only in the line endings"


def _copy(root: Path, copy: Path) -> None:
    """The last commit, with its history, and the downloaded data."""
    subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", str(root), str(copy)], check=True)
    head = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", copy, "checkout", "--quiet", "--detach", head.stdout.strip()], check=True)
    if (root / DATA).exists():
        (copy / DATA).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / DATA, copy / DATA)


def _run(step: Step, copy: Path) -> tuple[bool, str]:
    """Whether the command succeeded, and the end of what it said. The copy's own code runs, not the installed one."""
    env = {**os.environ, "PYTHONPATH": str(copy / "src")}
    done = subprocess.run([sys.executable, *step.command], cwd=copy, env=env, capture_output=True, text=True)
    said = (done.stderr.strip() or done.stdout.strip()).splitlines()
    return done.returncode == 0, said[-1] if said else ""


def rebuild(step: Step, copy: Path) -> list[Outcome]:
    before = {path: (copy / path).read_bytes() for path in (*step.writes, *step.checks, *step.charts)}
    for path in (*step.writes, *step.charts):
        (copy / path).unlink()
    worked, said = _run(step, copy)

    outcomes = []
    for path, committed in before.items():
        rebuilt = (copy / path).read_bytes() if (copy / path).exists() else b""
        if not worked or not rebuilt:
            outcomes.append(Outcome(path, NOT_REBUILT, said if not worked else "the command didn't write it"))
        elif rebuilt == committed:
            outcomes.append(Outcome(path, SAME))
        elif path in step.charts:
            outcomes.append(Outcome(path, DRAWN, "chart files differ between computers"))
        else:
            outcomes.append(Outcome(path, DIFFERENT, _first_difference(committed, rebuilt)))
    return outcomes


def _keep(root: Path, copy: Path, outcomes: Sequence[Outcome]) -> None:
    shutil.rmtree(root / KEPT, ignore_errors=True)
    for outcome in outcomes:
        if outcome.status == DIFFERENT:
            (root / KEPT / outcome.path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(copy / outcome.path, root / KEPT / outcome.path)


def reproduce(root: Path, steps: Sequence[Step] = STEPS, *, everything: bool = False) -> list[Outcome]:
    """Run the steps in order, and say for each committed file whether it came out the same."""
    root = Path(root).resolve()
    check_clean_tree(root)  # the copy is the last commit, so it wouldn't contain uncommitted changes
    outcomes = []
    with tempfile.TemporaryDirectory(prefix="reproduce-") as folder:
        copy = Path(folder).resolve() / "repo"
        _copy(root, copy)
        for step in steps:
            if step.slow and not everything:
                continue
            start = time.monotonic()
            print(f"{step.name}...", end=" ", flush=True)
            found = rebuild(step, copy)
            print(
                f"{'done' if all(o.fine for o in found) else 'PROBLEM'} ({time.monotonic() - start:.0f} s)", flush=True
            )
            outcomes += found
        _keep(root, copy, outcomes)
    return outcomes


# --- in words ---------------------------------------------------------------------------------------------------------


def other_versions(root: Path) -> list[str]:
    """Libraries that aren't the ones the production model was made with. The first thing to suspect."""
    recorded = yaml.safe_load((Path(root) / MANIFEST).read_text())["versions"]
    now = library_versions()
    return [f"{name} {now.get(name)}, not {version}" for name, version in recorded.items() if now.get(name) != version]


def describe(outcomes: Sequence[Outcome], *, everything: bool) -> str:
    width = max(len(path) for path in (*(outcome.path for outcome in outcomes), *NOT_HERE))
    lines = ["Compared with the last commit:"]
    for outcome in outcomes:
        detail = f": {outcome.detail}" if outcome.detail else ""
        lines.append(f"  {outcome.path:<{width}}  {outcome.status}{detail}")
    lines += ["", "Not rebuilt here:"]
    left = dict(NOT_HERE)
    if not everything:
        left["reports/data_checks.md"] = "it takes a few minutes. `make reproduce ALL=1` adds it"
    lines += [f"  {path:<{width}}  {reason}" for path, reason in left.items()]
    return "\n".join(lines)


def main(root: Path, arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Rebuild the committed results and compare them with git.")
    parser.add_argument("--all", action="store_true", help="also the data checks, which take a few minutes")
    options = parser.parse_args(arguments)
    if not (Path(root) / DATA).exists():
        raise SystemExit("The data isn't here yet: run `make data` first")
    try:
        outcomes = reproduce(root, everything=options.all)
    except FreezeError as error:
        raise SystemExit(f"Nothing was rebuilt. {error}") from error
    print("\n" + describe(outcomes, everything=options.all))
    problems = [outcome for outcome in outcomes if not outcome.fine]
    if not problems:
        print(f"\nREPRODUCED: all {len(outcomes)} results")
        return
    print(f"\nNOT REPRODUCED: {len(problems)} of {len(outcomes)} results")
    if any(outcome.status == DIFFERENT for outcome in problems):
        print(f"The rebuilt files are in {KEPT}/. Compare one with: git diff --no-index reports/X {KEPT}/reports/X")
    if versions := other_versions(root):
        print(f"These libraries aren't the recorded versions: {'; '.join(versions)}")
    raise SystemExit(1)
