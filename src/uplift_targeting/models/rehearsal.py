"""A rehearsal of nested selection on shuffled outcomes: it checks the code and times it (ADR 0003 Consequences; D93).

ADR 0003 allows about 2 hours for the five seeds, and settles any cut before a real score exists (D55). So one fold is
timed here first. The outcomes are moved to random customers before anything is fitted, whatever file is given, so the
features say nothing about them and no real result can be seen.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import time
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.folds import N_OUTER, SEEDS, outer_folds
from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME, load, verify
from uplift_targeting.models.nested import CANDIDATES, Candidate, fit_fold

OUTCOMES = ["arm", "emailed", "visit", "conversion", "spend"]  # moved together, so each customer's stay consistent
SHUFFLE_SEED = 12345
SEED, FOLD = 0, 0
JOBS = 3  # one process per inner split
LIMIT_SECONDS = 2 * 60 * 60 / (len(SEEDS) * N_OUTER)  # one fold's share of the 2 hours
# D55's first step: the forest's grid cut to its first three rows
CUT = {("CF", "F4"), ("CF", "F5"), ("CF", "F6")}
SHORT_FOREST = tuple(candidate for candidate in CANDIDATES if candidate not in CUT)
DIRECTORY = Path("outputs/rehearsal")


def shuffle_outcomes(df: pd.DataFrame) -> pd.DataFrame:
    """The same features in the same order, with every customer's arm and outcomes given to a random customer."""
    order = np.random.default_rng(SHUFFLE_SEED).permutation(len(df))
    moved = {name: df[name].array.take(order) for name in OUTCOMES}
    return df.assign(**moved)


def rehearse(
    df: pd.DataFrame, econ: Economics, candidates: Sequence[Candidate] = CANDIDATES, jobs: int = JOBS
) -> tuple[dict, float]:
    """Run seed 0, fold 0 on shuffled outcomes. Returns its selection log and the time it took, in seconds."""
    shuffled = shuffle_outcomes(df)
    if shuffled[OUTCOMES].equals(df[OUTCOMES]):
        raise RuntimeError("the shuffle changed nothing: these are the real outcomes, and a rehearsal never uses them")
    folds = outer_folds(shuffled, SEED)  # not the frozen folds: the arms and purchases have moved
    start = time.perf_counter()
    result = fit_fold(shuffled, folds, FOLD, SEED, econ, candidates=candidates, jobs=jobs)
    return result.log, time.perf_counter() - start


def load_real_file() -> pd.DataFrame:
    return load(verify(DEFAULT_DIR / FILENAME))


def main(arguments: Sequence[str] | None = None, directory: str | Path = DIRECTORY) -> None:
    parser = argparse.ArgumentParser(description="Time one fold of nested selection on shuffled outcomes.")
    parser.add_argument("--jobs", type=int, default=JOBS, help="processes, one thread each (default: %(default)s)")
    parser.add_argument("--short-forest", action="store_true", help="D55's first step: only forest rows F1-F3")
    options = parser.parse_args(arguments)
    candidates = SHORT_FOREST if options.short_forest else CANDIDATES

    print(f"Timing seed 0, fold 0 on SHUFFLED outcomes: {len(candidates)} candidates, {options.jobs} processes ...")
    log, seconds = rehearse(load_real_file(), load_economics(), candidates=candidates, jobs=options.jobs)

    passed = seconds <= LIMIT_SECONDS
    result = {
        "seconds": round(seconds, 1),
        "limit_seconds": LIMIT_SECONDS,
        "passed": passed,
        "five_seeds_minutes": round(seconds * len(SEEDS) * N_OUTER / 60),
        "candidates": len(candidates),
        "jobs": options.jobs,
        "choice_on_shuffled_outcomes": log["choice"],
        "processor_seconds_by_learner": {learner: round(value, 1) for learner, value in log["seconds"].items()},
        "machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} cores",
        "python": platform.python_version(),
        **{name: version(name) for name in ("lightgbm", "econml", "scikit-learn")},
    }
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "timing.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if passed:
        verdict = "PASS: use the short forest (D55)" if options.short_forest else "PASS: keep the full grid"
    else:
        verdict = "TOO SLOW: " + ("stop and ask" if options.short_forest else "time again with --short-forest (D55)")
    print(f"{seconds:.0f} s against a limit of {LIMIT_SECONDS:.0f} s. {verdict}")
