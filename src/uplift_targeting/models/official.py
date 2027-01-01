"""The official scoring run: every customer scored by the chosen uplift learner, for all five seeds (Phase 5, step 5).

It runs on the owner's machine. Once seed 0's scores exist, no code or setting may change (D99), so everything that can
be checked is checked before the first fit. The run ends by writing the SHA-256 of each seed's scores to
configs/scores.yaml, which ties the scores that `make judge` will value to the ones made here (D94).

It prints progress only: the seed, the time and the chosen learners. It never prints a score or an inner Qini, and it
never values a policy (ADR 0003 §10, D95).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

import uplift_targeting
from uplift_targeting.config import load_economics
from uplift_targeting.data.checks import check_contract
from uplift_targeting.data.folds import SEEDS, check_folds, outer_folds
from uplift_targeting.data.hillstrom import FILENAME, load
from uplift_targeting.data.hillstrom import verify as verify_file
from uplift_targeting.evaluate.judge_guard import (
    _git,
    check_clean_tree,
    check_freeze,
    check_no_leak,
    load_selection_logs,
)
from uplift_targeting.models.nested import (
    CANDIDATES,
    Candidate,
    CrossFit,
    cross_fit,
    load_scores,
    save_logs,
    save_scores,
)

ADR = Path("docs/decisions/0003-evaluation-protocol.md")
FREEZE = Path("configs/protocol_freeze.yaml")
FOLD_HASHES = Path("configs/folds.yaml")
SCORES = Path("configs/scores.yaml")
SCORES_KEY = "scores_sha256"
OUTPUTS = Path("outputs")
JOBS = 5  # processes; the scores don't depend on it (D91)
CODE = ("src", "pyproject.toml", "configs/economics.yaml")  # what the scores depend on, apart from the data


class OfficialRunError(RuntimeError):
    """The run would break a rule that keeps the official scores official."""


# --- what identifies a run ------------------------------------------------------------------------------------------


def scores_sha256(tau: np.ndarray) -> str:
    """The SHA-256 of the scores as 64-bit floats, in file order."""
    return hashlib.sha256(np.asarray(tau).astype("<f8").tobytes()).hexdigest()


def versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        **{name: version(name) for name in ("lightgbm", "econml", "scikit-learn", "numpy")},
    }


def head(root: Path) -> str:
    return _git(root, "rev-parse", "HEAD").stdout.strip()


def recorded_scores(path: str | Path) -> dict[int, str]:
    """The recorded SHA-256 of each seed's scores."""
    return dict(yaml.safe_load(Path(path).read_text())[SCORES_KEY])


# --- checks before and during the run -------------------------------------------------------------------------------


def check_package(root: Path) -> None:
    """Refuse if Python would run another copy of the package than the one in this repository."""
    running = Path(uplift_targeting.__file__).resolve()
    if not running.is_relative_to(Path(root).resolve() / "src"):
        raise OfficialRunError(f"the package in use is {running.parent}, not the one here: run `make install-uplift`")


def load_data(root: Path) -> pd.DataFrame:
    """The recorded data file (D15), checked against its SHA-256 and the data contract."""
    df = load(verify_file(root / "data" / "raw" / FILENAME))
    check_contract(df)
    return df


def _checked_folds(root: Path, df: pd.DataFrame) -> dict[int, np.ndarray]:
    folds = {seed: outer_folds(df, seed) for seed in SEEDS}
    for seed, values in folds.items():
        check_folds(values, df, seed, root / FOLD_HASHES)
    return folds


def _check_restart(started: Path, this_run: dict) -> None:
    """An interrupted run may restart only on the same commit and library versions (D99)."""
    if started.exists() and json.loads(started.read_text()) != this_run:
        raise OfficialRunError(
            f"{started} shows that an official run was started on another commit or with other library versions. "
            "Nothing may change once it has started (D99). Stop, and ask before deleting anything"
        )


# --- the run ----------------------------------------------------------------------------------------------------------


def _save_and_check(run: CrossFit, folds: np.ndarray, seed: int, outputs: Path) -> str:
    """Save one seed, read it back from disk, run the leak guard on that, and return the scores' SHA-256."""
    path = outputs / "scores" / f"seed{seed}.parquet"
    if path.exists():  # from a run that was interrupted
        earlier, _ = load_scores(path, folds)
        if scores_sha256(earlier) != scores_sha256(run.tau):
            raise OfficialRunError(f"seed {seed}: the scores differ from those of the interrupted run. Stop and ask")
    save_logs(run.logs, outputs / "selection")
    part = save_scores(run, folds, path.with_suffix(".part"))
    part.replace(path)  # so that a crash while saving never leaves half a file
    tau, model_id = load_scores(path, folds)
    check_no_leak(folds, load_selection_logs(outputs / "selection", seed), seed=seed, score_model=model_id)
    return scores_sha256(tau)


def _progress(seed: int, run: CrossFit, seconds: float) -> str:
    chosen = Counter(log["choice"] for log in run.logs)
    names = ", ".join(f"{name} x{count}" for name, count in chosen.most_common())
    return f"seed {seed}: {seconds / 60:.1f} min, chosen: {names}; leak guard passed"


def _write_record(path: Path, commit: str, hashes: Mapping[int, str]) -> None:
    record = {
        "commit": commit,
        "machine": f"{platform.system()} {platform.machine()}",
        "versions": versions(),
        SCORES_KEY: dict(hashes),
    }
    path.write_text(
        "# The SHA-256 of each seed's uplift scores, as 64-bit floats in file order (D94). Written by `make uplift`.\n"
        "# `make judge` refuses any other scores. Never edit this file: a mismatch means the scores have changed.\n"
        + yaml.safe_dump(record, sort_keys=False)
    )


def run_official(
    root: Path,
    *,
    load_data: Callable[[Path], pd.DataFrame] = load_data,
    candidates: Sequence[Candidate] = CANDIDATES,
    jobs: int = JOBS,
) -> None:
    """Score all five seeds, and record their hashes. Every check comes before the first fit."""
    root = Path(root)
    if (root / SCORES).exists():
        raise OfficialRunError(f"{SCORES} already exists: the official run is done. Use --verify to check it")
    check_package(root)
    check_clean_tree(root)
    check_freeze(root / ADR, root / FREEZE)
    commit = head(root)
    this_run = {"commit": commit, "versions": versions()}
    started = root / OUTPUTS / "scores" / "run.json"
    _check_restart(started, this_run)
    df = load_data(root)
    folds = _checked_folds(root, df)
    econ = load_economics()
    print(f"All checks passed. Scoring {len(SEEDS)} seeds with {len(candidates)} candidates, {jobs} processes")

    started.parent.mkdir(parents=True, exist_ok=True)
    started.write_text(json.dumps(this_run) + "\n")
    hashes = {}
    for seed in SEEDS:
        start = time.perf_counter()
        run = cross_fit(df, folds[seed], seed, econ, candidates=candidates, jobs=jobs)
        # The worker processes read the code again for each seed, so it must still be the code that was checked
        check_clean_tree(root)
        if head(root) != commit:
            raise OfficialRunError(f"seed {seed}: the commit changed during the run")
        hashes[seed] = _save_and_check(run, folds[seed], seed, root / OUTPUTS)
        print(_progress(seed, run, time.perf_counter() - start), flush=True)
    _write_record(root / SCORES, commit, hashes)
    print(f"Done. The hashes are in {SCORES}: commit that file")


def verify(
    root: Path,
    *,
    load_data: Callable[[Path], pd.DataFrame] = load_data,
    candidates: Sequence[Candidate] = CANDIDATES,
    jobs: int = JOBS,
) -> None:
    """Rebuild seed 0 in a temporary folder, and compare its hash with the recorded one. Changes no file.

    It is for the official run's own code. After a later change under CODE it refuses: CONTRIBUTING.md says what to do.
    """
    root = Path(root)
    if not (root / SCORES).exists():
        raise OfficialRunError(f"there are no scores to verify: {SCORES} doesn't exist")
    check_package(root)
    commit = yaml.safe_load((root / SCORES).read_text())["commit"]
    if _git(root, "diff", "--quiet", commit, "--", *CODE).returncode != 0:
        raise OfficialRunError(
            f"the code has changed since the official run ({commit[:7]}), so this isn't the same run. "
            "CONTRIBUTING.md says how to check the scores with the code of that time"
        )
    check_freeze(root / ADR, root / FREEZE)
    df = load_data(root)
    folds = _checked_folds(root, df)[0]
    start = time.perf_counter()
    run = cross_fit(df, folds, 0, load_economics(), candidates=candidates, jobs=jobs)
    with tempfile.TemporaryDirectory() as folder:
        found = _save_and_check(run, folds, 0, Path(folder))
    if found != recorded_scores(root / SCORES)[0]:
        raise OfficialRunError(
            "seed 0: the rebuilt scores don't match the recorded ones. On another type of machine or with other "
            "library versions, the last digit can differ. On the same machine, stop and ask"
        )
    print(f"seed 0: identical to the recorded scores ({(time.perf_counter() - start) / 60:.1f} min)")


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    parser = argparse.ArgumentParser(description="Score every customer with nested selection, for all five seeds.")
    parser.add_argument("--verify", action="store_true", help="rebuild seed 0 and compare it with the recorded hash")
    options = parser.parse_args(arguments)
    if options.verify:
        verify(root)
    else:
        run_official(root)
