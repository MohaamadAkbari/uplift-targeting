"""reports/experiments.md: which uplift learners were chosen, and how (Phase 5, step 6; D95).

Built from the official run's logs and scores, checked first against the recorded hashes. **It never loads an outcome.**
No outer score may meet one before `make judge` (ADR 0003 §10), so this module can say who would be emailed, but not
what that is worth.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import NamedTuple

import numpy as np

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.folds import N_OUTER, SEEDS, fold_path, fold_sha256, load_folds, recorded_sha256
from uplift_targeting.evaluate.judge_guard import check_no_leak, load_selection_logs
from uplift_targeting.evaluate.policy_value import uplift_policy
from uplift_targeting.evaluate.selection import one_standard_error
from uplift_targeting.models.nested import load_scores
from uplift_targeting.models.official import FOLD_HASHES, OUTPUTS, SCORES, recorded_scores, scores_sha256
from uplift_targeting.models.uplift import LEARNERS

REPORT = Path("reports/experiments.md")
VERDICT_SEED = 0
NAMES = {
    "S": "S-learner",
    "T": "T-learner",
    "TO": "Transformed outcome",
    "CT": "Class transformation",
    "X": "X-learner",
    "DR": "DR-learner",
    "CF": "Causal forest",
}


class ExperimentsError(RuntimeError):
    """A file isn't the official run's, so nothing is reported."""


class SeedRun(NamedTuple):
    folds: np.ndarray
    tau: np.ndarray
    logs: list[dict]  # one per outer fold, in order


def _check_choice(log: dict) -> None:
    names = list(log["inner_scores"])
    picked = one_standard_error(list(log["inner_scores"].values()), higher_is_better=True)
    if (names[picked.choice], names[picked.best]) != (log["choice"], log["best"]):
        where = f"seed {log['seed']}, fold {log['outer_fold']}"
        raise ExperimentsError(f"{where}: the choice in the log doesn't follow from its inner scores")


def load_run(root: Path) -> dict[int, SeedRun]:
    """The official run of every seed. Refuses any file that isn't the one recorded, and any log with a leak."""
    root = Path(root)
    recorded = recorded_scores(root / SCORES)
    runs = {}
    for seed in SEEDS:
        folds = load_folds(fold_path(seed, root / OUTPUTS))
        if fold_sha256(folds) != recorded_sha256(seed, root / FOLD_HASHES):
            raise ExperimentsError(f"seed {seed}: the folds are not the frozen ones")
        tau, model_id = load_scores(root / OUTPUTS / "scores" / f"seed{seed}.parquet", folds)
        if scores_sha256(tau) != recorded[seed]:
            raise ExperimentsError(f"seed {seed}: the scores don't match {SCORES}")
        logs = load_selection_logs(root / OUTPUTS / "selection", seed)
        check_no_leak(folds, logs, seed=seed, score_model=model_id)
        for log in logs:
            _check_choice(log)
        runs[seed] = SeedRun(folds, tau, logs)
    return runs


# --- words ------------------------------------------------------------------------------------------------------------


def _learner(candidate: str) -> str:
    return candidate.split("-")[0]


def _listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _in_a_sentence(learner: str) -> str:
    if learner == "CT":
        return "class transformation"
    name = NAMES[learner]
    return f"the {name.lower() if learner in ('TO', 'CF') else name}"


def headline(logs: list[dict]) -> str:
    counts = Counter(_learner(log["choice"]) for log in logs)
    (top, times), *others = counts.most_common()
    parts = [f"{_in_a_sentence(top)} in {times} of its {len(logs)} folds"]
    parts += [f"{_in_a_sentence(learner)} in {count}" for learner, count in others]
    return (
        f"**The verdict's run (seed {VERDICT_SEED}) chose {_listed(parts)}. Nothing has been judged yet: whether uplift"
        " targeting pays is answered once, by `make judge`.**"
    )


# --- the report -------------------------------------------------------------------------------------------------------


def _choices(runs: dict[int, SeedRun]) -> list[str]:
    logs = [log for run in runs.values() for log in run.logs]
    chosen = Counter(_learner(log["choice"]) for log in logs)
    best = Counter(_learner(log["best"]) for log in logs)
    agree = sum(log["choice"] == log["best"] for log in logs)
    used = [learner for learner in LEARNERS if any(name.startswith(f"{learner}-") for name in logs[0]["inner_scores"])]
    folds = " | ".join(f"Fold {k}" for k in range(N_OUTER))
    return [
        "## What each fold chose",
        "",
        "Each cell shows the candidate chosen and, in brackets, the one with the highest average inner score. The rule"
        " takes the simplest candidate within one standard error of that one (ADR 0003 §3), so the two often differ.",
        "",
        f"| Seed | {folds} |",
        "| ---: |" + " --- |" * N_OUTER,
        *(
            f"| {seed} | " + " | ".join(f"{log['choice']} ({log['best']})" for log in run.logs) + " |"
            for seed, run in runs.items()
        ),
        "",
        f"The two are the same in {agree} of {len(logs)} folds. By learner:",
        "",
        "| Learner | Chosen | Highest average |",
        "| --- | ---: | ---: |",
        *(f"| {NAMES[learner]} | {chosen[learner]} | {best[learner]} |" for learner in used),
        "",
        "The learner with the highest average changes from fold to fold. That is consistent with thin data: the"
        " features carry little signal ([L9](../docs/limitations.md)).",
        "",
    ]


def _inner_scores(logs: list[dict]) -> list[str]:
    learners = [learner for learner in LEARNERS if any(n.startswith(f"{learner}-") for n in logs[0]["inner_scores"])]
    scores, gaps = [], []
    for learner in learners:
        score_cells, gap_cells = [], []
        for log in logs:
            means = {n: float(np.mean(v)) for n, v in log["inner_scores"].items() if _learner(n) == learner}
            name = max(means, key=means.get)
            score_cells.append(f"{means[name]:+.4f} ({name.split('-')[1]})")
            gap, error = log["mean_difference"][name], log["standard_error"][name]
            gap_cells.append("best" if name == log["best"] else f"{gap:+.4f} ± {error:.4f}")
        scores.append(f"| {NAMES[learner]} | {' | '.join(score_cells)} |")
        gaps.append(f"| {NAMES[learner]} | {' | '.join(gap_cells)} |")
    header = [
        "| Learner | " + " | ".join(f"Fold {k}" for k in range(N_OUTER)) + " |",
        "| --- |" + " ---: |" * N_OUTER,
    ]
    return [
        f"## Inner scores, seed {VERDICT_SEED}",
        "",
        "**These numbers are not a measure of performance (D95).** They were used to choose among many candidates, so"
        " the highest ones are flattered by chance. They come from the training customers of each fold only.",
        "",
        "The average Qini coefficient on profit over three inner splits, for each learner's highest-scoring grid row:",
        "",
        *header,
        *scores,
        "",
        "The gap to the fold's highest candidate, with the standard error of that gap:",
        "",
        *header,
        *gaps,
        "",
    ]


def _emailed(runs: dict[int, SeedRun], budget: float) -> list[str]:
    rows, overall = [], {}
    for seed, run in runs.items():
        policy = uplift_policy(run.tau, budget, run.folds)
        overall[seed] = float(policy.mean())
        cells = [
            f"{np.mean(run.tau[run.folds == k] > 0):.1%} / {policy[run.folds == k].mean():.1%}" for k in range(N_OUTER)
        ]
        rows.append(f"| {seed} | {' | '.join(cells)} | {overall[seed]:.1%} |")
    lines = [
        "## Who would be emailed",
        "",
        f"The share of customers with a score above zero / the share emailed at the {budget:.0%} budget. Only customers"
        " with a score above zero are emailed (D07), so a fold can stop below the budget.",
        "",
        "| Seed | " + " | ".join(f"Fold {k}" for k in range(N_OUTER)) + " | All, emailed |",
        "| ---: |" + " ---: |" * (N_OUTER + 1),
        *rows,
        "",
        "A score above zero is weak evidence. On shuffled outcomes, where no customer differed from another, most"
        " learners still scored about half of the customers above zero ([L11](../docs/limitations.md)).",
        "",
    ]
    transformed = [str(log["outer_fold"]) for log in runs[VERDICT_SEED].logs if _learner(log["choice"]) == "CT"]
    if transformed:
        lines += [
            f"**In seed {VERDICT_SEED}, fold{'s' if len(transformed) > 1 else ''} {_listed(transformed)} chose class"
            " transformation.** It scores the change in the purchase rate, so there the guardrail checks purchases and"
            " not profit (D92).",
            "",
        ]
    return lines


def _run_time(runs: dict[int, SeedRun]) -> list[str]:
    total: Counter = Counter()
    for run in runs.values():
        for log in run.logs:
            total.update(log["seconds"])
    return [
        "## Run time",
        "",
        "Processor time for the inner selection, over all seeds and folds. Several processes shared it, so the wait was"
        " much shorter. The full grid fitted the time limit, so D55's cuts were not needed (D98).",
        "",
        "| Learner | Minutes |",
        "| --- | ---: |",
        *(f"| {NAMES[learner]} | {total[learner] / 60:.1f} |" for learner in LEARNERS if learner in total),
        f"| All | {sum(total.values()) / 60:.1f} |",
        "",
    ]


def build_report(runs: dict[int, SeedRun], econ: Economics) -> str:
    candidates = len(runs[VERDICT_SEED].logs[0]["inner_scores"])
    lines = [
        "# Experiments: choosing the uplift learners (Phase 5)",
        "",
        headline(runs[VERDICT_SEED].logs),
        "",
        "*Generated by `make experiments` (`scripts/experiments.py`) from the official run's logs and scores, after"
        " their hashes, the folds and the leak guard had been checked. No outcome was loaded.*",
        "",
        f"- **Method:** {candidates} candidates, compared on 3 inner splits inside each of {N_OUTER} outer folds. The"
        " one chosen is refitted and scores the customers held out (ADR 0003 §3).",
        f"- **Seeds:** seed {VERDICT_SEED} gives the verdict. Seeds 1–4 show how much the choice moves, and never"
        " choose anything.",
        "- **Names:** S-G2 is the S-learner on grid row G2. TO is the transformed outcome, CT class transformation and"
        " CF the causal forest.",
        "",
        *_choices(runs),
        *_inner_scores(runs[VERDICT_SEED].logs),
        *_emailed(runs, econ.budget_share),
        *_run_time(runs),
    ]
    return "\n".join(lines)


def main(root: Path) -> None:
    root = Path(root)
    report = build_report(load_run(root), load_economics())
    path = root / REPORT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report)
    print(f"wrote {path}")
