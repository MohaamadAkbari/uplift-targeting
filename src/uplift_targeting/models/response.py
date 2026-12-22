"""The response model, "email the likeliest buyers", cross-fitted (ADR 0003 §3 and §5; D36, D46, D75, D77, D83).

For each outer fold k, using only the customers outside it:

1. the six grid rows are compared on the inner folds, by log-loss on emailed customers, and one is chosen;
2. it is refitted on every emailed training customer, and scores everyone in fold k;
3. an expected-spend regressor on the same grid row does the same (the D36 sensitivity);
4. the outcome models mu0 and mu1 are fitted for each outcome, for the AIPW pseudo-outcomes of fold k.

Each fold leaves a selection log. Its rows are taken from the fits and predictions themselves, not worked out again, so
the leak guard checks what happened. This module computes no policy value: that comes after the guard has passed.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import log_loss

from uplift_targeting.config import Economics, customer_profit
from uplift_targeting.data.folds import N_OUTER, inner_folds
from uplift_targeting.evaluate.judge_guard import LeakError
from uplift_targeting.evaluate.selection import one_standard_error
from uplift_targeting.features.build import build_features
from uplift_targeting.models.fitting import fit
from uplift_targeting.models.lgbm import GRID, classifier, regressor
from uplift_targeting.models.outcome import fit_outcome_models

LOG_DIRECTORY = Path("outputs/selection/response")  # apart from the uplift logs, which the judge loads (D75)
OUTCOMES = ("profit", "profit_no_discount", "conversion")

Pair = tuple[np.ndarray, np.ndarray]


@dataclass(frozen=True)
class FoldResult:
    """What fold k's models say about fold k's customers, in file order, and the fold's selection log."""

    response: np.ndarray  # P(conversion | emailed)
    spend: np.ndarray  # expected spend if emailed
    mu: dict[str, Pair]  # outcome -> (mu0, mu1)
    log: dict


@dataclass(frozen=True)
class CrossFit:
    """The same for all customers, in file order: each value comes from a model that never saw that customer."""

    response: np.ndarray
    spend: np.ndarray
    mu: dict[str, Pair]
    model_id: np.ndarray  # the response model behind each customer's score
    logs: list[dict]


def outcomes(df: pd.DataFrame, econ: Economics) -> dict[str, np.ndarray]:
    """The outcomes the baselines are valued on: profit, profit without the discount (D43), and conversion."""
    spend, emailed = df["spend"].to_numpy(), df["emailed"].to_numpy()
    return {
        "profit": np.asarray(customer_profit(spend, emailed, econ)),
        "profit_no_discount": np.asarray(customer_profit(spend, emailed, econ.with_discount(0.0))),
        "conversion": df["conversion"].to_numpy(),
    }


def _union(parts) -> list[int]:
    return np.unique(np.concatenate(list(parts))).tolist()


def fit_fold(df: pd.DataFrame, folds: np.ndarray, k: int, seed: int, econ: Economics) -> FoldResult:
    """Choose, fit and score outer fold k. `df` is the whole file, in its own order."""
    folds = np.asarray(folds)
    X = build_features(df)
    emailed = df["emailed"].to_numpy(dtype=bool)
    bought = df["conversion"].to_numpy()
    held = np.flatnonzero(folds == k)
    train = np.flatnonzero(folds != k)

    # 1. Compare the grid rows on the inner folds, emailed customers only
    splits = inner_folds(df, folds, k, seed)
    scores = np.empty((len(GRID), len(splits)))
    constant = []
    fitted_on, validated_on = [], []
    for j, split in enumerate(splits):
        fit_rows = split.fit[emailed[split.fit]]
        validation = split.validation[emailed[split.validation]]
        for c, row in enumerate(GRID):
            candidate = fit(classifier(row, seed), X, bought, fit_rows)
            scores[c, j] = log_loss(bought[validation], candidate.predict(X.iloc[validation]), labels=[0, 1])
            fitted_on.append(candidate.rows)
            validated_on.append(validation)
        rate = np.full(validation.size, bought[fit_rows].mean())
        constant.append(float(log_loss(bought[validation], rate, labels=[0, 1])))
    picked = one_standard_error(scores, higher_is_better=False)
    names = list(GRID)
    choice = names[picked.choice]

    # 2 and 3. Refit on every emailed training customer, and score everyone in fold k
    learners = train[emailed[train]]
    response = fit(classifier(choice, seed), X, bought, learners)
    spend = fit(regressor(choice, seed), X, df["spend"].to_numpy(), learners)

    # 4. The outcome models behind AIPW, on every training customer
    mu = {
        name: fit_outcome_models(X, y, emailed, train, "conversion" if name == "conversion" else "profit", seed)
        for name, y in outcomes(df, econ).items()
    }
    mu_rows = mu[OUTCOMES[0]].rows
    if not all(np.array_equal(models.rows, mu_rows) for models in mu.values()):
        raise LeakError(f"fold {k}: the outcome models were not all fitted on the same customers")

    X_held = X.iloc[held]
    log = {
        "seed": seed,
        "outer_fold": k,
        "model_id": f"response-seed{seed}-fold{k}-{choice}",
        "criterion": "log_loss",
        "inner_scores": dict(zip(names, scores.tolist(), strict=True)),
        "constant_scores": constant,  # the same criterion for "everyone buys at the average rate"
        "mean_difference": dict(zip(names, picked.mean_difference.tolist(), strict=True)),
        "standard_error": dict(zip(names, picked.standard_error.tolist(), strict=True)),
        "best": names[picked.best],
        "choice": choice,
        "indices": {
            "inner_fit": _union(fitted_on),
            "selection": _union(validated_on),
            "mu_fit": mu_rows.tolist(),
            "refit": _union([response.rows, spend.rows]),
        },
        "scored": held.tolist(),
    }
    return FoldResult(
        response=response.predict(X_held),
        spend=spend.predict(X_held),
        mu={name: models.predict(X_held) for name, models in mu.items()},
        log=log,
    )


def cross_fit(df: pd.DataFrame, folds: np.ndarray, seed: int, econ: Economics) -> CrossFit:
    """Run every outer fold and put the results back in file order."""
    folds = np.asarray(folds)
    results = [fit_fold(df, folds, k, seed, econ) for k in range(N_OUTER)]

    def in_file_order(values) -> np.ndarray:
        out = np.full(len(df), np.nan)
        for k, part in enumerate(values):
            out[folds == k] = part
        return out

    logs = [result.log for result in results]
    return CrossFit(
        response=in_file_order(r.response for r in results),
        spend=in_file_order(r.spend for r in results),
        mu={
            name: (in_file_order(r.mu[name][0] for r in results), in_file_order(r.mu[name][1] for r in results))
            for name in OUTCOMES
        },
        model_id=np.array([log["model_id"] for log in logs])[folds],
        logs=logs,
    )


def save_logs(logs: Sequence[dict], directory: str | Path = LOG_DIRECTORY) -> list[Path]:
    """Write one `seed{seed}_fold{k}.json` per log, the names `load_selection_logs` reads."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for log in logs:
        path = directory / f"seed{log['seed']}_fold{log['outer_fold']}.json"
        path.write_text(json.dumps(log) + "\n")
        paths.append(path)
    return paths
