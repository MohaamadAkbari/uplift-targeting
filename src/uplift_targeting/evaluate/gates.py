"""The judge's numbers: every gate, sensitivity, curve and table of the evaluation (ADR 0003 §6-9, ADR 0004).

`measure` turns checked inputs into plain numbers, ready to be saved as JSON. It checks nothing and says nothing about
what the numbers mean: evaluate/judge.py checks the inputs first, and evaluate/evaluation.py words the result.

Intervals are [estimate, low, high]. Profit is in USD per customer; conversions are rates, not percentage points.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics
from uplift_targeting.evaluate.bootstrap import Interval
from uplift_targeting.evaluate.judge_fits import capped_profit
from uplift_targeting.evaluate.policy_value import (
    Q_GRID,
    aipw_pseudo,
    ipw_pseudo,
    paired_bootstrap,
    propensity,
    rank_order,
    top_share_policy,
    uplift_policy,
)
from uplift_targeting.models.response import CrossFit, outcomes

N_BOOT = 2000
VERDICT_SEED = 0
BOOTSTRAP_SEEDS = (1, 2, 3, 4)  # shown beside the verdict's own, 0 (D85)
AGAINST = ("response", "random", "everyone")
AT_K = (0.1, 0.2, 0.3, 0.5)
N_BINS = 10
ON_PURCHASES = "CT"  # class transformation scores the change in the purchase rate, not dollars (D92, D110)


class SeedInputs(NamedTuple):
    folds: np.ndarray
    tau: np.ndarray  # the uplift score of every customer
    response: CrossFit  # the response model's scores, and the outcome models behind AIPW


class Inputs(NamedTuple):
    df: pd.DataFrame  # the whole file, in its own order
    econ: Economics
    seeds: dict[int, SeedInputs]
    choices: Sequence[str]  # seed 0's chosen candidate in each fold, such as "S-G2"
    tau_no_discount: np.ndarray
    mu_capped: tuple[np.ndarray, np.ndarray]


def _plain(interval: Interval) -> list[float]:
    return [float(interval.estimate), float(interval.low), float(interval.high)]


# --- the gates --------------------------------------------------------------------------------------------------------


def policies(tau: np.ndarray, response: np.ndarray, folds: np.ndarray, budget: float) -> dict[str, np.ndarray]:
    """The four policies of ADR 0003 §6. Only the uplift policy has the guardrail (D07, D36)."""
    return {
        "uplift": uplift_policy(tau, budget, folds),
        "response": top_share_policy(response, budget, folds),
        "random": np.full(len(folds), budget),  # the exact expectation, not one draw
        "everyone": np.ones(len(folds)),
    }


def compare(gamma, emailing: dict[str, np.ndarray], emailed, n_boot: int, seed: int = VERDICT_SEED) -> dict:
    """Each policy's value against emailing no one, and uplift minus each other policy, on the same resamples."""
    pairs = [("uplift", other) for other in AGAINST]
    values, differences = paired_bootstrap(gamma, emailing, emailed, pairs, n_boot=n_boot, seed=seed)
    return {
        "share_emailed": {name: float(np.mean(decisions)) for name, decisions in emailing.items()},
        "values": {name: _plain(value) for name, value in values.items()},
        "differences": {other: _plain(differences[("uplift", other)]) for other in AGAINST},
    }


# --- curves -----------------------------------------------------------------------------------------------------------


def ranking_weights(scores: np.ndarray, folds: np.ndarray) -> dict[str, np.ndarray]:
    """The Qini curve, its coefficient and the AUUC as policies with fixed, fractional weights.

    With the ranking fixed, each is a weighted mean of Gamma, so `paired_bootstrap` gives its interval: "q0" to "q100"
    are the curve's points, and "qini" and "auuc" are the trapezoid areas of ADR 0003 §7.
    """
    points = np.array([top_share_policy(scores, q, folds) for q in Q_GRID], dtype=float)
    step = np.diff(Q_GRID)
    trapezoid = np.concatenate([[step[0] / 2], (step[1:] + step[:-1]) / 2, [step[-1] / 2]])
    area = trapezoid @ points
    return {
        **{f"q{i}": row for i, row in enumerate(points)},
        "qini": area - float(trapezoid @ Q_GRID),
        "auuc": area,
    }


def _curve(scores, folds, gamma, emailed, n_boot: int) -> dict:
    values, _ = paired_bootstrap(gamma, ranking_weights(scores, folds), emailed, n_boot=n_boot, seed=VERDICT_SEED)
    at_k = {}
    for k in AT_K:
        top = float(np.mean(top_share_policy(scores, k, folds)))
        at_k[f"{k:.0%}"] = [bound / top for bound in _plain(values[f"q{round(100 * k)}"])]  # per targeted customer
    return {
        "curve": [_plain(values[f"q{i}"]) for i in range(len(Q_GRID))],
        "qini": _plain(values["qini"]),
        "auuc": _plain(values["auuc"]),
        "at_k": at_k,
    }


# --- calibration ------------------------------------------------------------------------------------------------------


def dollar_folds(choices: Sequence[str]) -> list[int]:
    """The folds whose uplift scores are in dollars (D110)."""
    return [k for k, choice in enumerate(choices) if choice.split("-")[0] != ON_PURCHASES]


def _calibration(run: SeedInputs, choices: Sequence[str], gamma, emailed, n_boot: int) -> dict:
    """Predicted against measured uplift, by tenths ranked inside each fold. Tenth 1 is the highest."""
    kept = dollar_folds(choices)
    if not kept:
        return {"folds": [], "deciles": []}
    bins = np.full(run.folds.size, -1)
    for k in kept:
        rows = np.flatnonzero(run.folds == k)
        bins[rows[rank_order(run.tau[rows])]] = np.arange(rows.size) * N_BINS // rows.size
    members = {str(b): bins == b for b in range(N_BINS)}
    weights = {name: inside / inside.mean() for name, inside in members.items()}  # so that a value is a mean per member
    values, _ = paired_bootstrap(gamma, weights, emailed, n_boot=n_boot, seed=VERDICT_SEED)
    return {
        "folds": kept,
        "deciles": [
            {
                "customers": int(inside.sum()),
                "mean_score": float(run.tau[inside].mean()),
                "value": _plain(values[name]),
            }
            for name, inside in members.items()
        ],
    }


# --- everything -------------------------------------------------------------------------------------------------------


def measure(inputs: Inputs, n_boot: int = N_BOOT) -> dict:
    """Every number of the evaluation. Gate 4 changes one setting at a time (D109)."""
    df, econ, main = inputs.df, inputs.econ, inputs.seeds[VERDICT_SEED]
    emailed = df["emailed"].to_numpy()
    e = propensity(emailed)
    y = outcomes(df, econ)
    budget = econ.budget_share

    def gamma(outcome: str, run: SeedInputs = main) -> np.ndarray:
        return aipw_pseudo(y[outcome], emailed, e, *run.response.mu[outcome])

    def at(share: float, tau: np.ndarray = main.tau, run: SeedInputs = main) -> dict[str, np.ndarray]:
        return policies(tau, run.response.response, run.folds, share)

    chosen = at(budget)
    profit, conversion = gamma("profit"), gamma("conversion")
    capped = capped_profit(df, econ)
    no_discount = at(budget, inputs.tau_no_discount)
    main_profit = compare(profit, chosen, emailed, n_boot)
    return {
        "settings": {
            "customers": len(df),
            "buyers": int(df["conversion"].sum()),
            "propensity": e,
            "budget": budget,
            "discount": econ.discount_rate,
            "resamples": n_boot,
            "choices": list(inputs.choices),
        },
        "main": {
            "profit": {
                "AIPW": main_profit,
                "IPW": compare(ipw_pseudo(y["profit"], emailed, e), chosen, emailed, n_boot),
            },
            "conversion": {
                "AIPW": compare(conversion, chosen, emailed, n_boot),
                "IPW": compare(ipw_pseudo(y["conversion"], emailed, e), chosen, emailed, n_boot),
            },
        },
        "overlap": float((chosen["uplift"] & chosen["response"]).sum() / chosen["response"].sum()),
        "bootstrap_seeds": {str(s): compare(profit, chosen, emailed, n_boot, seed=s) for s in BOOTSTRAP_SEEDS},
        "budgets": {
            f"{share:.0%}": {
                "profit": compare(profit, at(share), emailed, n_boot),
                "conversion": compare(conversion, at(share), emailed, n_boot),
            }
            for share in sorted(set(econ.budget_sensitivity) - {budget})
        },
        "no_discount": {
            "profit": compare(gamma("profit_no_discount"), no_discount, emailed, n_boot),
            "conversion": compare(conversion, no_discount, emailed, n_boot),
        },
        "capped": {
            "AIPW": compare(aipw_pseudo(capped, emailed, e, *inputs.mu_capped), chosen, emailed, n_boot),
            "IPW": compare(ipw_pseudo(capped, emailed, e), chosen, emailed, n_boot),
        },
        "seeds": {
            str(seed): main_profit
            if seed == VERDICT_SEED
            else compare(gamma("profit", run), at(budget, run.tau, run), emailed, n_boot)
            for seed, run in inputs.seeds.items()
        },
        "curves": {
            outcome: {
                "uplift": _curve(main.tau, main.folds, values, emailed, n_boot),
                "response": _curve(main.response.response, main.folds, values, emailed, n_boot),
            }
            for outcome, values in (("profit", profit), ("conversion", conversion))
        },
        "calibration": _calibration(main, inputs.choices, profit, emailed, n_boot),
    }
