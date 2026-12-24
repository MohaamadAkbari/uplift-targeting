"""The judging run: does targeting by uplift pay? It is answered once (ADR 0003 §9 and §10; D51, D54, D105-D109).

There is no untouched test set (L5), so what protects the verdict is that everything was fixed before it was seen. This
module checks that, in order, and refuses at the first thing that is wrong. **No uplift score meets an outcome until
every check has passed:** that happens in one call, `measure`.

It saves its numbers in reports/evaluation.json and prints none. `make evaluation` builds the report from that file, so
fixing a sentence never means judging again (D108).
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd
import yaml

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.folds import SEEDS
from uplift_targeting.evaluate import baselines
from uplift_targeting.evaluate.experiments import SeedRun, load_run
from uplift_targeting.evaluate.gates import N_BOOT, VERDICT_SEED, Inputs, SeedInputs, measure
from uplift_targeting.evaluate.judge_fits import NO_DISCOUNT_LOGS, capped_outcome_models, fit_no_discount, fit_response
from uplift_targeting.evaluate.judge_guard import (
    RerunError,
    check_clean_tree,
    check_freeze,
    check_no_leak,
    check_not_already_judged,
    load_selection_logs,
    preflight,
)
from uplift_targeting.models.nested import save_logs
from uplift_targeting.models.official import (
    ADR,
    FOLD_HASHES,
    FREEZE,
    SCORES,
    check_package,
    head,
    load_data,
    recorded_scores,
    versions,
)
from uplift_targeting.models.response import LOG_DIRECTORY as RESPONSE_LOGS

RESULTS = Path("reports/evaluation.json")
REPORT = Path("reports/evaluation.md")
BASELINES = Path("reports/baselines.md")
STARTED = Path("outputs/judge/run.json")  # every attempt, finished or not
COPY = Path("outputs/judge/evaluation.json")  # written first, so a crash while saving can't lose the numbers


class JudgeError(RuntimeError):
    """Something isn't as it was when the verdict's rules were fixed, so nothing is judged."""


# --- before anything is loaded ----------------------------------------------------------------------------------------


def check_versions(root: Path) -> dict[str, str]:
    """Refuse library versions other than those that made the official scores (D107)."""
    recorded, found = yaml.safe_load((root / SCORES).read_text())["versions"], versions()
    wrong = [f"{name} {found.get(name)}, not {value}" for name, value in recorded.items() if found.get(name) != value]
    if wrong:
        raise JudgeError(f"other library versions than the official scores were made with: {'; '.join(wrong)}")
    return found


def attempts_so_far(root: Path, started: Path = STARTED) -> list[dict]:
    path = root / started
    return json.loads(path.read_text()) if path.exists() else []


def check_first_run(
    root: Path,
    this_run: dict,
    rerun_reason: str | None,
    started: Path = STARTED,
    outputs: Sequence[Path] = (RESULTS, REPORT),
) -> str | None:
    """Refuse a second run without a reason, whatever became of the first one's files (D54, D108). Returns the reason.

    A run that stopped before its numbers were saved may restart, on the same commit and library versions.
    started, outputs: the run's own record and committed files. The defaults are the judge's.
    """
    attempts = attempts_so_far(root, started)
    reason = (rerun_reason or "").strip() or None
    finished = any(attempt["finished"] for attempt in attempts)
    if finished and reason is None:
        raise RerunError(
            f"{started} shows that this has already run. A rerun needs --rerun-reason, and the reason goes in the "
            "decision log"
        )
    committed = [check_not_already_judged(root, root / path, reason) for path in outputs]
    if reason is not None and not finished and not any(committed):
        raise JudgeError("there is nothing to rerun: this has not run yet")
    if reason is None and attempts and any(attempts[-1][key] != value for key, value in this_run.items()):
        raise JudgeError(
            f"{started} shows that a run was started on another commit or with other library versions. "
            "Nothing may change once it has started. Stop, and ask before deleting anything"
        )
    return reason


# --- the inputs -------------------------------------------------------------------------------------------------------


def load_official_scores(root: Path) -> dict[int, SeedRun]:
    """The official scores and logs of all five seeds, after their hashes, folds, choices and leak guard (D94)."""
    missing = sorted(set(SEEDS) - set(recorded_scores(root / SCORES)))
    if missing:
        raise JudgeError(f"{SCORES} has no hash for seeds {missing}")
    try:
        return load_run(root)
    except FileNotFoundError as error:
        raise JudgeError(f"a file of the official scoring run is missing: {error.filename}") from error


def model_ids(run: SeedRun) -> list[str]:
    names = {log["outer_fold"]: log["model_id"] for log in run.logs}
    return [names[int(k)] for k in run.folds]


def check_baselines(root: Path, df: pd.DataFrame, run: SeedInputs, econ: Economics) -> None:
    """Refuse unless this set-up gives the committed baselines report, byte for byte (D107).

    Every number in it was known before any uplift learner existed, so a wrong set-up shows here first.
    """
    results = baselines.evaluate(df, run.folds, run.response, econ)
    logs = load_selection_logs(root / RESPONSE_LOGS, VERDICT_SEED)
    report = baselines.build_report(results, logs, (root / baselines.PRELIMINARY).read_text(), econ)
    if report.encode() != (root / BASELINES).read_bytes():
        raise JudgeError(f"this set-up doesn't give {BASELINES} again, so its verdict couldn't be trusted")


def _fit(root: Path, df: pd.DataFrame, scored: dict[int, SeedRun], econ: Economics) -> Inputs:
    """Fit what the judge needs beside the official scores, and check every fit's rows."""
    seeds = {}
    for seed, run in scored.items():
        fitted = fit_response(df, run.folds, seed, econ, root / RESPONSE_LOGS)
        seeds[seed] = SeedInputs(run.folds, run.tau, fitted)
        print(f"seed {seed}: response and outcome models fitted; leak guard passed", flush=True)

    folds, logs = scored[VERDICT_SEED].folds, scored[VERDICT_SEED].logs
    response_logs = seeds[VERDICT_SEED].response.logs
    no_discount = fit_no_discount(df, folds, logs, response_logs, econ)
    save_logs(no_discount.logs, root / NO_DISCOUNT_LOGS)
    saved = load_selection_logs(root / NO_DISCOUNT_LOGS, VERDICT_SEED)
    check_no_leak(folds, saved, seed=VERDICT_SEED, score_model=no_discount.model_id)
    capped = capped_outcome_models(df, folds, response_logs, econ)
    print("no-discount scores and capped outcome models fitted; leak guard passed", flush=True)
    return Inputs(df, econ, seeds, [log["choice"] for log in logs], no_discount.tau, capped)


# --- the run ----------------------------------------------------------------------------------------------------------


def write_json(path: Path, content) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(content, indent=1) + "\n")
    part.replace(path)


def run_judge(
    root: Path,
    *,
    rerun_reason: str | None = None,
    load_data: Callable[[Path], pd.DataFrame] = load_data,
    n_boot: int = N_BOOT,
) -> None:
    """Check everything, value the policies once, and save the numbers."""
    root = Path(root)
    # 1-2. The code, the libraries, the protocol, and that this is the first run
    check_clean_tree(root)
    check_package(root)
    this_run = {"commit": head(root), "versions": check_versions(root)}
    frozen = check_freeze(root / ADR, root / FREEZE)
    reason = check_first_run(root, this_run, rerun_reason)

    # 3-4. The data, and the official scores of every seed
    df = load_data(root)
    econ = load_economics()
    scored = load_official_scores(root)
    folds_sha256 = {}
    for seed, run in scored.items():
        checked = preflight(
            repo=root,
            adr=root / ADR,
            freeze_file=root / FREEZE,
            report=root / REPORT,
            fold_hashes=root / FOLD_HASHES,
            df=df,
            folds=run.folds,
            logs=run.logs,
            seed=seed,
            score_model=model_ids(run),
            rerun_reason=reason,
        )
        folds_sha256[str(seed)] = checked["folds_sha256"]
    print("The code, protocol, data, folds, official scores and uplift logs are the recorded ones", flush=True)

    # 5. From here on, the run leaves a trace
    attempts = [*attempts_so_far(root), {**this_run, "rerun_reason": reason, "finished": False}]
    write_json(root / STARTED, attempts)

    # 6-8. The judge's own fits, and proof that this set-up gives the numbers already known
    inputs = _fit(root, df, scored, econ)
    check_baselines(root, df, inputs.seeds[VERDICT_SEED], econ)
    print(f"{BASELINES} rebuilt, byte for byte. Every check has passed: judging now", flush=True)

    numbers = measure(inputs, n_boot=n_boot)

    check_clean_tree(root)
    if head(root) != this_run["commit"]:
        raise JudgeError("the commit changed during the run, so its numbers were not saved")
    attempts[-1]["finished"] = True
    record = {
        **this_run,
        "adr_0003_sha256": frozen,
        "folds_sha256": folds_sha256,
        "scores_sha256": {str(seed): value for seed, value in recorded_scores(root / SCORES).items()},
        "rerun_reason": reason,
        "attempts": attempts,
    }
    write_json(root / COPY, {"kind": "official", "run": record, **numbers})
    write_json(root / STARTED, attempts)
    shutil.copyfile(root / COPY, root / RESULTS)
    print(f"Done. The numbers are in {RESULTS}. Now run `make evaluation`, and commit everything it writes")


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    parser = argparse.ArgumentParser(description="The judging run: once, after the manager's written go (D105).")
    parser.add_argument("--rerun-reason", help="why the judge must run again (D54); it is written into the report")
    options = parser.parse_args(arguments)
    run_judge(root, rerun_reason=options.rerun_reason)
