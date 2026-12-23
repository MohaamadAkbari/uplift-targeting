"""A rehearsal of the judging run on shuffled outcomes and invented scores (D106).

It runs the judge's own fits and numbers, and compares them with the ones the manager got from separate code (Phase 6
brief, step 3). The outcomes are moved to random customers first, whatever file is given, and the uplift scores are
random numbers. **It never opens the official scores,** so it shows nothing about the real result.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.folds import N_OUTER, SEEDS, outer_folds
from uplift_targeting.evaluate.evaluation import write_report
from uplift_targeting.evaluate.gates import N_BOOT, VERDICT_SEED, Inputs, SeedInputs, measure
from uplift_targeting.evaluate.judge_fits import capped_outcome_models, fit_no_discount, fit_response
from uplift_targeting.evaluate.judge_guard import check_no_leak
from uplift_targeting.models.official import load_data
from uplift_targeting.models.rehearsal import DIRECTORY, OUTCOMES, shuffle_outcomes

RESULTS = DIRECTORY / "evaluation.json"
LOGS = DIRECTORY / "selection"
CHOICES = (
    "TO-G2",
    "S-G3",
    "S-G2",
    "S-G2",
    "CT-G1",
)  # as in seed 0's official run, so that the same learners are fitted
SCORE_SPREAD = 0.05

Row = tuple[tuple[float, float, float], tuple[float, float, float]]
# The brief's table: uplift minus response, and the uplift policy alone. Pure noise: it only checks the code
REFERENCE: dict[str, Row] = {
    "Profit, AIPW": ((-0.0049, -0.0368, 0.0271), (-0.0246, -0.0579, 0.0066)),
    "Profit, IPW": ((-0.0043, -0.0358, 0.0279), (-0.0263, -0.0598, 0.0051)),
    "Profit, bootstrap seed 1": ((-0.0049, -0.0366, 0.0254), (-0.0246, -0.0576, 0.0054)),
    "Conversions, in points": ((-0.0648, -0.1642, 0.0263), (0.0731, -0.0123, 0.1539)),
    "10% budget": ((-0.0047, -0.0253, 0.0146), (-0.0067, -0.0273, 0.0118)),
    "20% budget": ((-0.0217, -0.0501, 0.0051), (-0.0329, -0.0621, -0.0076)),
    "50% budget": ((0.0097, -0.0290, 0.0466), (-0.0223, -0.0623, 0.0165)),
    "0% discount": ((-0.0035, -0.0400, 0.0306), (0.0081, -0.0287, 0.0409)),
    "Capped spend": ((-0.0060, -0.0365, 0.0258), (-0.0266, -0.0592, 0.0034)),
    "Seed 1": ((0.0216, -0.0111, 0.0548), (0.0012, -0.0236, 0.0262)),
    "Seed 4": ((0.0239, -0.0120, 0.0606), (-0.0001, -0.0320, 0.0295)),
    "Qini, uplift and response": ((-0.0036, -0.0203, 0.0128), (-0.0053, -0.0207, 0.0107)),
}
TOLERANCE = 0.0005
TOLERANCES = {"Conversions, in points": 0.005}


def invented_logs(folds: np.ndarray) -> list[dict]:
    """What an honest selection would have logged, with CHOICES as the outcome. Nothing is selected here."""
    logs = []
    for k in range(N_OUTER):
        train = np.flatnonzero(folds != k).tolist()
        logs.append(
            {
                "seed": VERDICT_SEED,
                "outer_fold": k,
                "model_id": f"invented-fold{k}",
                "choice": CHOICES[k],
                "indices": {role: train for role in ("inner_fit", "selection", "mu_fit", "refit")},
                "scored": np.flatnonzero(folds == k).tolist(),
            }
        )
    return logs


def invented_inputs(df: pd.DataFrame, econ: Economics, logs: Path) -> Inputs:
    """The judge's inputs, with the outcomes shuffled and every uplift score made up."""
    shuffled = shuffle_outcomes(df)
    if shuffled[OUTCOMES].equals(df[OUTCOMES]):
        raise RuntimeError("the shuffle changed nothing: these are the real outcomes, and a rehearsal never uses them")
    seeds = {}
    for seed in SEEDS:
        folds = outer_folds(shuffled, seed)  # not the frozen folds: the arms and purchases have moved
        tau = np.random.default_rng(1000 + seed).normal(0, SCORE_SPREAD, len(df))
        seeds[seed] = SeedInputs(folds, tau, fit_response(shuffled, folds, seed, econ, logs / "response"))
        print(f"rehearsal, seed {seed}: models fitted", flush=True)
    main = seeds[VERDICT_SEED]
    response_logs = main.response.logs
    no_discount = fit_no_discount(shuffled, main.folds, invented_logs(main.folds), response_logs, econ)
    check_no_leak(main.folds, no_discount.logs, seed=VERDICT_SEED, score_model=no_discount.model_id)
    capped = capped_outcome_models(shuffled, main.folds, response_logs, econ)
    return Inputs(shuffled, econ, seeds, CHOICES, no_discount.tau, capped)


# --- against the brief ------------------------------------------------------------------------------------------------


def table(results: Mapping) -> dict[str, list[list[float]]]:
    """The rehearsal's own numbers, laid out like REFERENCE."""

    def row(block: Mapping, scale: float = 1) -> list[list[float]]:
        pair = (block["differences"]["response"], block["values"]["uplift"])
        return [[scale * bound for bound in interval] for interval in pair]

    main, curves = results["main"], results["curves"]["profit"]
    return {
        "Profit, AIPW": row(main["profit"]["AIPW"]),
        "Profit, IPW": row(main["profit"]["IPW"]),
        "Profit, bootstrap seed 1": row(results["bootstrap_seeds"]["1"]),
        "Conversions, in points": row(main["conversion"]["AIPW"], 100),
        **{f"{share} budget": row(results["budgets"][share]["profit"]) for share in ("10%", "20%", "50%")},
        "0% discount": row(results["no_discount"]["profit"]),
        "Capped spend": row(results["capped"]["AIPW"]),
        "Seed 1": row(results["seeds"]["1"]),
        "Seed 4": row(results["seeds"]["4"]),
        "Qini, uplift and response": [curves["uplift"]["qini"], curves["response"]["qini"]],
    }


def compare_with_reference(numbers: Mapping[str, Sequence[Sequence[float]]]) -> list[str]:
    """What is outside the tolerance, in words. An empty list means that everything matches."""
    problems = []
    for name, expected in REFERENCE.items():
        limit = TOLERANCES.get(name, TOLERANCE)
        gap = float(np.abs(np.asarray(numbers[name], dtype=float) - np.asarray(expected)).max())
        if not gap <= limit:  # written this way so that NaN is a problem too
            problems.append(f"{name}: off by {gap:.4f}, more than {limit}")
    return problems


def rehearse(root: Path, *, load_data: Callable[[Path], pd.DataFrame] = load_data, n_boot: int = N_BOOT) -> list[str]:
    """Run the rehearsal, save it, and return what doesn't match the brief."""
    root, econ = Path(root), load_economics()
    results = {"kind": "rehearsal"}
    results |= measure(invented_inputs(load_data(root), econ, root / LOGS), n_boot=n_boot)
    path = root / RESULTS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=1) + "\n")
    write_report(results, path.parent, econ)

    numbers = table(results)
    print("\nREHEARSAL: shuffled outcomes and invented scores. These numbers are noise.\n")
    for name, row in numbers.items():
        cells = "   ".join(f"{estimate:+.4f} [{low:+.4f}, {high:+.4f}]" for estimate, low, high in row)
        print(f"{name:<27}{cells}")
    return compare_with_reference(numbers)


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    argparse.ArgumentParser(description="Rehearse the judging run on shuffled outcomes (D106).").parse_args(arguments)
    problems = rehearse(root)
    if problems:
        raise SystemExit("\nDOES NOT MATCH the Phase 6 brief. Stop and ask.\n" + "\n".join(problems))
    print(f"\nMATCHES the Phase 6 brief: all {6 * len(REFERENCE)} numbers are within the tolerance")
