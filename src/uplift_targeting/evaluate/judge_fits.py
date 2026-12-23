"""The fits the judge makes itself (ADR 0003 §5 and §9, ADR 0004; D43, D87, D103, D109).

The uplift scores that decide the verdict were made in Phase 5. Three things are fitted during the judging run:

- the response model and the outcome models, for every seed;
- seed 0's uplift scores without the discount: each fold's official choice, refitted, with no new selection;
- seed 0's outcome models on capped spend.

No policy is valued here. Each fit's rows are checked, from the logs as they stand on disk, before anything is.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from uplift_targeting.config import Economics, customer_profit
from uplift_targeting.data.folds import N_OUTER
from uplift_targeting.evaluate.judge_guard import LeakError, check_no_leak, load_selection_logs
from uplift_targeting.features.build import build_features
from uplift_targeting.models import nested, response
from uplift_targeting.models.outcome import fit_outcome_models
from uplift_targeting.models.response import save_logs

CAP = 362.20  # USD of spend: the 95th percentile of all 578 buyers. Fixed, never recomputed (ADR 0004)
SEED = 0  # the extra fits are for the verdict's run only
NO_DISCOUNT_LOGS = nested.LOG_DIRECTORY / "no_discount"


def fit_response(df: pd.DataFrame, folds: np.ndarray, seed: int, econ: Economics, directory: Path) -> response.CrossFit:
    """The response model and outcome models of one seed, after the leak guard has passed their saved logs (D87)."""
    run = response.cross_fit(df, folds, seed, econ)
    save_logs(run.logs, directory)
    logs = load_selection_logs(directory, seed)
    check_no_leak(folds, logs, seed=seed, score_model=run.model_id, eligible=df["emailed"].to_numpy(dtype=bool))
    return run


def fit_no_discount(
    df: pd.DataFrame, folds: np.ndarray, logs: Sequence[dict], response_logs: Sequence[dict], econ: Economics
) -> nested.CrossFit:
    """Seed 0's official choices, refitted on profit without the discount (D43, D103).

    logs, response_logs: seed 0's, one per fold, in order. Nothing is selected here, so the selection rows in the new
    logs are those of the official selection, which made the choice. The outcome models' rows are those of the response
    run, which fits the no-discount outcome models too (D109).
    """
    folds = np.asarray(folds)
    data = nested.prepare(df, econ.with_discount(0.0))
    tau = np.full(len(df), np.nan)
    new_logs = []
    for k in range(N_OUTER):
        held, train = np.flatnonzero(folds == k), np.flatnonzero(folds != k)
        choice = logs[k]["choice"]
        with threadpool_limits(limits=1):
            final = nested.refit(data.visible(train), train, held, SEED, tuple(choice.split("-")))
        tau[held] = final.tau
        new_logs.append(
            {
                "seed": SEED,
                "outer_fold": k,
                "model_id": f"uplift-nodiscount-seed{SEED}-fold{k}-{choice}",
                "choice": choice,
                "indices": {
                    "inner_fit": logs[k]["indices"]["inner_fit"],
                    "selection": logs[k]["indices"]["selection"],
                    "mu_fit": response_logs[k]["indices"]["mu_fit"],
                    "refit": final.rows.tolist(),
                },
                "scored": held.tolist(),
            }
        )
    return nested.CrossFit(tau, np.array([log["model_id"] for log in new_logs])[folds], new_logs)


def capped_profit(df: pd.DataFrame, econ: Economics) -> np.ndarray:
    """Profit with every customer's spend capped the same way, emailed or not (ADR 0004)."""
    return np.asarray(customer_profit(np.minimum(df["spend"].to_numpy(), CAP), df["emailed"].to_numpy(), econ))


def capped_outcome_models(
    df: pd.DataFrame, folds: np.ndarray, response_logs: Sequence[dict], econ: Economics
) -> tuple[np.ndarray, np.ndarray]:
    """(mu0, mu1) on capped profit, cross-fitted on the same customers as the main outcome models."""
    folds = np.asarray(folds)
    X, y, emailed = build_features(df), capped_profit(df, econ), df["emailed"].to_numpy()
    mu0, mu1 = np.full(len(df), np.nan), np.full(len(df), np.nan)
    for k in range(N_OUTER):
        held, train = np.flatnonzero(folds == k), np.flatnonzero(folds != k)
        models = fit_outcome_models(X, y, emailed, train, "profit", SEED)
        if models.rows.tolist() != response_logs[k]["indices"]["mu_fit"]:
            raise LeakError(f"fold {k}: the capped outcome models and the main ones used different customers")
        mu0[held], mu1[held] = models.predict(X.iloc[held])
    return mu0, mu1
