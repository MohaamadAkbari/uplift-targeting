"""Nested selection and cross-fitted scores for the uplift learners (ADR 0003 §3; D53, D83, D90, D91, D94).

For each outer fold k, using only the customers outside it:

1. on each of three inner splits, all 42 candidates are fitted on one part and score the other, and each gets a Qini
   coefficient on profit there;
2. the simplest candidate within one standard error of the best is chosen;
3. it is refitted on every training customer, and scores everyone in fold k.

**This module never builds a pseudo-outcome for fold k's own customers,** so it can't value a policy on them: that is
`make judge`, once (ADR 0003 §10). The outcomes a fit may not see are blanked before it starts. Each fold leaves a
selection log whose rows come from the fits themselves, so the leak guard checks what happened.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from uplift_targeting.config import Economics
from uplift_targeting.data.folds import N_OUTER, InnerSplit, inner_folds
from uplift_targeting.evaluate.policy_value import aipw_pseudo, propensity, qini_coefficient
from uplift_targeting.evaluate.selection import one_standard_error
from uplift_targeting.features.build import build_features
from uplift_targeting.models import response
from uplift_targeting.models.outcome import fit_outcome_models
from uplift_targeting.models.uplift import GRIDS, LEARNERS, fit_learner

LOG_DIRECTORY = Path("outputs/selection")
SCORE_COLUMNS = ("row", "fold", "model_id", "tau")

Candidate = tuple[str, str]  # (learner, grid row)
CANDIDATES: tuple[Candidate, ...] = tuple((learner, row) for learner in LEARNERS for row in GRIDS[learner])


def candidate_name(candidate: Candidate) -> str:
    return "-".join(candidate)


class Data(NamedTuple):
    """Every customer, in file order."""

    X: pd.DataFrame
    profit: np.ndarray
    bought: np.ndarray
    emailed: np.ndarray

    def visible(self, rows: np.ndarray) -> Data:
        """The same customers, with every outcome outside `rows` blanked: no profit, no purchase."""
        profit = np.full(self.profit.shape, np.nan)
        bought = np.zeros_like(self.bought)
        profit[rows], bought[rows] = self.profit[rows], self.bought[rows]
        return self._replace(profit=profit, bought=bought)


def prepare(df: pd.DataFrame, econ: Economics) -> Data:
    """`df` is the whole file, in its own order. Profit is at the discount in `econ`."""
    return Data(
        X=build_features(df),
        profit=response.outcomes(df, econ)["profit"],
        bought=df["conversion"].to_numpy(),
        emailed=df["emailed"].to_numpy(dtype=bool),
    )


class Candidates(NamedTuple):
    """What the candidates, fitted on one part of an inner split, say about the other part."""

    tau: np.ndarray  # candidates x validation customers
    rows: np.ndarray  # the file row numbers the fits used
    seconds: dict[str, float]  # processor time, by learner


class SplitResult(NamedTuple):
    scores: np.ndarray  # one Qini coefficient per candidate
    fitted_on: np.ndarray
    mu_fitted_on: np.ndarray
    validated_on: np.ndarray
    seconds: dict[str, float]


class Refit(NamedTuple):
    tau: np.ndarray
    rows: np.ndarray


@dataclass(frozen=True)
class FoldResult:
    tau: np.ndarray  # fold k's customers, in file order
    log: dict


@dataclass(frozen=True)
class CrossFit:
    """All customers, in file order: each score comes from a model that never saw that customer."""

    tau: np.ndarray
    model_id: np.ndarray
    logs: list[dict]


# --- one inner split, and one refit: the two jobs that run in parallel ------------------------------------------------


def fit_candidates(data: Data, split: InnerSplit, seed: int, candidates: Sequence[Candidate]) -> Candidates:
    """Fit every candidate on the split's first part, and score its validation customers."""
    seen = data.visible(split.fit)
    X_validation = data.X.iloc[split.validation]
    tau, rows, seconds = [], [], defaultdict(float)
    for learner, row in candidates:
        start = time.process_time()
        model = fit_learner(learner, row, seen.X, seen.profit, seen.bought, seen.emailed, split.fit, seed)
        tau.append(model.predict(X_validation))
        rows.append(model.rows)
        seconds[learner] += time.process_time() - start
    return Candidates(np.array(tau), _union(rows), dict(seconds))


def score_split(data: Data, split: InnerSplit, seed: int, candidates: Sequence[Candidate]) -> SplitResult:
    """Each candidate's Qini coefficient on profit, on the validation customers (ADR 0003 §7)."""
    fitted = fit_candidates(data, split, seed, candidates)
    seen = data.visible(split.fit)
    mu = fit_outcome_models(seen.X, seen.profit, seen.emailed, split.fit, "profit", seed)
    v = split.validation
    gamma = aipw_pseudo(data.profit[v], data.emailed[v], propensity(data.emailed), *mu.predict(data.X.iloc[v]))
    scores = np.array([qini_coefficient(tau, gamma) for tau in fitted.tau])
    return SplitResult(scores, fitted.rows, mu.rows, v, fitted.seconds)


def refit(data: Data, train: np.ndarray, held: np.ndarray, seed: int, choice: Candidate) -> Refit:
    seen = data.visible(train)
    model = fit_learner(*choice, seen.X, seen.profit, seen.bought, seen.emailed, train, seed)
    return Refit(model.predict(data.X.iloc[held]), model.rows)


def _on_one_thread(job, *args):
    with threadpool_limits(limits=1):
        return job(*args)


def _run(jobs: int, tasks: Sequence[tuple]) -> list:
    """Run (function, *arguments) tasks and return their results in order, in `jobs` processes, one thread each."""
    if jobs == 1:
        return [_on_one_thread(*task) for task in tasks]
    # "spawn" starts clean processes, as macOS does: a forked copy of a process that has used OpenMP can hang
    with ProcessPoolExecutor(min(jobs, len(tasks)), mp_context=get_context("spawn")) as pool:
        return [future.result() for future in [pool.submit(_on_one_thread, *task) for task in tasks]]


# --- outer folds ----------------------------------------------------------------------------------------------------


def _union(parts) -> np.ndarray:
    return np.unique(np.concatenate(list(parts)))


def _fit_folds(df, folds, ks: Sequence[int], seed: int, econ: Economics, candidates, jobs: int) -> list[FoldResult]:
    folds = np.asarray(folds)
    candidates = [tuple(candidate) for candidate in candidates]
    if not candidates:
        raise ValueError("there must be at least one candidate")
    if len(set(candidates)) != len(candidates):
        raise ValueError("a candidate is listed twice")
    if jobs < 1:
        raise ValueError("jobs must be at least 1")
    names = [candidate_name(candidate) for candidate in candidates]
    data = prepare(df, econ)
    held = {k: np.flatnonzero(folds == k) for k in ks}
    train = {k: np.flatnonzero(folds != k) for k in ks}

    # 1. Every inner split of every fold. Fold k's own outcomes are blanked first
    blind = {k: data.visible(train[k]) for k in ks}
    splits = [(k, split) for k in ks for split in inner_folds(df, folds, k, seed)]
    done = _run(jobs, [(score_split, blind[k], split, seed, candidates) for k, split in splits])
    results = {k: [result for (fold, _), result in zip(splits, done, strict=True) if fold == k] for k in ks}

    # 2. Choose in each fold
    scores = {k: np.column_stack([result.scores for result in results[k]]) for k in ks}
    picked = {k: one_standard_error(scores[k], higher_is_better=True) for k in ks}

    # 3. Refit the choice on every training customer, and score fold k
    refits = _run(jobs, [(refit, blind[k], train[k], held[k], seed, candidates[picked[k].choice]) for k in ks])

    out = []
    for k, final in zip(ks, refits, strict=True):
        choice = names[picked[k].choice]
        seconds = {learner: sum(result.seconds[learner] for result in results[k]) for learner, _ in candidates}
        log = {
            "seed": seed,
            "outer_fold": k,
            "model_id": f"uplift-seed{seed}-fold{k}-{choice}",
            "criterion": "qini_profit",
            "inner_scores": dict(zip(names, scores[k].tolist(), strict=True)),
            "mean_difference": dict(zip(names, picked[k].mean_difference.tolist(), strict=True)),
            "standard_error": dict(zip(names, picked[k].standard_error.tolist(), strict=True)),
            "best": names[picked[k].best],
            "choice": choice,
            "seconds": seconds,
            "indices": {
                "inner_fit": _union(result.fitted_on for result in results[k]).tolist(),
                "selection": _union(result.validated_on for result in results[k]).tolist(),
                "mu_fit": _union(result.mu_fitted_on for result in results[k]).tolist(),
                "refit": final.rows.tolist(),
            },
            "scored": held[k].tolist(),
        }
        out.append(FoldResult(final.tau, log))
    return out


def fit_fold(
    df: pd.DataFrame,
    folds: np.ndarray,
    k: int,
    seed: int,
    econ: Economics,
    candidates: Sequence[Candidate] = CANDIDATES,
    jobs: int = 1,
) -> FoldResult:
    """Choose, refit and score outer fold k. `df` is the whole file, in its own order."""
    return _fit_folds(df, folds, [k], seed, econ, candidates, jobs)[0]


def cross_fit(
    df: pd.DataFrame,
    folds: np.ndarray,
    seed: int,
    econ: Economics,
    candidates: Sequence[Candidate] = CANDIDATES,
    jobs: int = 1,
) -> CrossFit:
    """Every outer fold, put back in file order. The result doesn't depend on `jobs`."""
    folds = np.asarray(folds)
    results = _fit_folds(df, folds, range(N_OUTER), seed, econ, candidates, jobs)
    tau = np.full(len(df), np.nan)
    for k, result in enumerate(results):
        tau[folds == k] = result.tau
    logs = [result.log for result in results]
    return CrossFit(tau, np.array([log["model_id"] for log in logs])[folds], logs)


# --- saving ---------------------------------------------------------------------------------------------------------


def save_logs(logs: Sequence[dict], directory: str | Path = LOG_DIRECTORY) -> list[Path]:
    """Write one `seed{seed}_fold{k}.json` per log: the files the judge loads."""
    return response.save_logs(logs, directory)


def save_scores(run: CrossFit, folds: np.ndarray, path: str | Path) -> Path:
    """Write the row number, fold, model and score of every customer, and nothing else: never an outcome."""
    missing = int((~np.isfinite(run.tau)).sum())
    if missing:
        raise ValueError(f"{missing} customer(s) have no finite score, so nothing was saved")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    values = (np.arange(run.tau.size), np.asarray(folds), run.model_id, run.tau)
    pd.DataFrame(dict(zip(SCORE_COLUMNS, values, strict=True))).to_parquet(path, index=False)
    return path


def load_scores(path: str | Path, folds: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(tau, model_id) in file order. Refuses a file whose rows or folds aren't the ones given."""
    table = pd.read_parquet(path)
    if not np.array_equal(table["row"], np.arange(len(table))) or not np.array_equal(table["fold"], folds):
        raise ValueError(f"{path}: the rows or folds are not the ones expected")
    return table["tau"].to_numpy(), table["model_id"].to_numpy(dtype=str)
