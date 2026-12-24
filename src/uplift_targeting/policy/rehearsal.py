"""A rehearsal of the decision layer's run, on shuffled outcomes and invented scores (Phase 7 brief, step 4).

The same code as the real run, compared with numbers the manager got from separate code. It never opens the official
scores, so it shows nothing about the real result.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.checks import N_PERMUTATIONS
from uplift_targeting.data.folds import outer_folds
from uplift_targeting.evaluate.gates import N_BOOT, VERDICT_SEED, SeedInputs
from uplift_targeting.evaluate.judge_fits import fit_no_discount, fit_response
from uplift_targeting.evaluate.judge_rehearsal import SCORE_SPREAD, invented_logs
from uplift_targeting.models.official import load_data
from uplift_targeting.models.rehearsal import DIRECTORY, OUTCOMES, shuffle_outcomes
from uplift_targeting.policy.run import DecisionInputs, measure_decisions

RESULTS = DIRECTORY / "decision_policy.json"
LOGS = DIRECTORY / "selection"
# The brief's tables, step 4. Pure noise: they only check the code
REFERENCE: dict[str, tuple[float, float, float]] = {
    "Choice": (-0.0176, -0.0565, 0.0192),
    "Choice - same, random email": (0.0074, -0.0091, 0.0232),
    "Choice - same, men's": (-0.0062, -0.0249, 0.0114),
    "Choice - same, women's": (0.0209, -0.0065, 0.0465),
    "Choice - random, random email": (-0.0043, -0.0376, 0.0272),
    "Choice - judged policy": (0.0057, -0.0390, 0.0493),
    "The same, random email, IPW": (0.0062, -0.0103, 0.0220),
    "10% discount, 5% budget": (0.0028, -0.0039, 0.0096),
    "10% discount, 40% budget": (-0.0247, -0.0616, 0.0089),
    "10% discount, 60% budget": (-0.0223, -0.0623, 0.0165),
    "10% discount, 30% to 60%": (0.0023, -0.0201, 0.0226),
    "0% discount, 5% budget": (-0.0021, -0.0151, 0.0091),
    "0% discount, 40% budget": (0.0274, -0.0130, 0.0638),
    "0% discount, 60% budget": (0.0414, -0.0061, 0.0887),
    "0% discount, 30% to 60%": (0.0333, 0.0029, 0.0624),
}
SHARES = {"share_emailed": 0.300, "share_mens": 0.654}
TOLERANCE = 0.0005


def invented_inputs(df: pd.DataFrame, econ: Economics, logs: Path) -> DecisionInputs:
    shuffled = shuffle_outcomes(df)
    if shuffled[OUTCOMES].equals(df[OUTCOMES]):
        raise RuntimeError("the shuffle changed nothing: these are the real outcomes, and a rehearsal never uses them")
    folds = outer_folds(shuffled, VERDICT_SEED)
    tau = np.random.default_rng(1000 + VERDICT_SEED).normal(0, SCORE_SPREAD, len(df))
    response = fit_response(shuffled, folds, VERDICT_SEED, econ, logs / "response")
    no_discount = fit_no_discount(shuffled, folds, invented_logs(folds), response.logs, econ)
    return DecisionInputs(shuffled, econ, SeedInputs(folds, tau, response), no_discount.tau)


def table(results: Mapping) -> dict[str, list[float]]:
    """The rehearsal's own numbers, named as in REFERENCE."""
    aipw, ipw = results["per_email"]["AIPW"], results["per_email"]["IPW"]
    against = {
        "same_random": "same, random email",
        "same_mens": "same, men's",
        "same_womens": "same, women's",
        "random_random": "random, random email",
        "judged_random": "judged policy",
    }
    rows = {"Choice": aipw["values"]["choice"]}
    rows |= {f"Choice - {label}": aipw["differences"][key] for key, label in against.items()}
    rows["The same, random email, IPW"] = ipw["differences"]["same_random"]
    for discount, simulated in results["simulator"].items():
        rows |= {f"{discount} discount, {b} budget": simulated["budgets"][b]["uplift"] for b in ("5%", "40%", "60%")}
        rows[f"{discount} discount, 30% to 60%"] = simulated["steps"]["30% to 60%"]
    return rows


def compare_with_reference(numbers: Mapping[str, Sequence[float]]) -> list[str]:
    """What is outside the tolerance, in words. An empty list means that everything matches."""
    problems = []
    for name, expected in REFERENCE.items():
        gap = float(np.abs(np.asarray(numbers[name], dtype=float) - np.asarray(expected)).max())
        if not gap <= TOLERANCE:
            problems.append(f"{name}: off by {gap:.4f}, more than {TOLERANCE}")
    return problems


def rehearse(
    root: Path,
    *,
    load_data: Callable[[Path], pd.DataFrame] = load_data,
    n_boot: int = N_BOOT,
    n_permutations: int = N_PERMUTATIONS,
) -> list[str]:
    """Run the rehearsal, save it, and return what doesn't match the brief."""
    root, econ = Path(root), load_economics()
    inputs = invented_inputs(load_data(root), econ, root / LOGS)
    results = {"kind": "rehearsal", **measure_decisions(inputs, n_boot=n_boot, n_permutations=n_permutations)}
    path = root / RESULTS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=1) + "\n")

    if not results["per_email"]["valued"]:
        return ["the shuffle test failed, so nothing per email was valued"]
    print("\nREHEARSAL: shuffled outcomes and invented scores. These numbers are noise.\n")
    numbers = table(results)
    for name, (estimate, low, high) in numbers.items():
        print(f"{name:<32}{estimate:+.4f} [{low:+.4f}, {high:+.4f}]")
    problems = compare_with_reference(numbers)
    for name, expected in SHARES.items():
        found = results["per_email"][name]
        print(f"{name:<32}{found:.3f}")
        if not abs(found - expected) <= TOLERANCE:
            problems.append(f"{name}: {found:.4f}, not {expected}")
    return problems


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    argparse.ArgumentParser(description="Rehearse the decision layer on shuffled outcomes.").parse_args(arguments)
    problems = rehearse(root)
    if problems:
        raise SystemExit("\nDOES NOT MATCH the Phase 7 brief. Stop and ask.\n" + "\n".join(problems))
    count = 3 * len(REFERENCE) + len(SHARES)
    print(f"\nMATCHES the Phase 7 brief: all {count} numbers are within the tolerance")
