"""Rehearse a whole campaign on shuffled outcomes, and compare its counts with the Phase 8 brief.

The outcomes are moved to random customers before the model is fitted, so nothing real is learned or shown. The model,
its manifest and the list go to outputs/rehearsal/, where the real job never looks.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate.policy_value import budget_count
from uplift_targeting.features.build import FEATURES
from uplift_targeting.models.official import load_data
from uplift_targeting.models.rehearsal import OUTCOMES, shuffle_outcomes
from uplift_targeting.serve.campaign import ASSIGNMENTS, RUN, run_campaign
from uplift_targeting.serve.final_model import fit_final, save_final_model

FOLDER = Path("outputs/rehearsal/campaign")
CAMPAIGN_ID = "rehearsal"
# The table in the Phase 8 brief: the value and its tolerance
REFERENCE = {
    "Control customers": (6_320, 0),
    "First control customers": ([1, 4, 29, 64, 85, 111], 0),
    "Outside the control group": (57_680, 0),
    "Budget": (17_304, 0),
    "Emailed": (17_304, 0),
    "Scored above zero (%)": (35.3, 0.5),
    "Control customers with would_email": (1_899, 20),
    "Men's emails": (8_736, 90),
}


def table(folder: Path, budget_share: float) -> dict:
    """The rehearsal's own numbers, named as in REFERENCE, read back from the files that were written."""
    counts = json.loads((folder / RUN).read_text())["counts"]
    everyone = pd.read_parquet(folder / ASSIGNMENTS)
    control = sorted(everyone.loc[everyone["group"] == "control", "customer_id"].astype(int))
    return {
        "Control customers": counts["control"],
        "First control customers": control[:6],
        "Outside the control group": counts["eligible"],
        "Budget": budget_count(budget_share, counts["eligible"]),
        "Emailed": counts["emailed"],
        "Scored above zero (%)": 100 * counts["scored_above_zero"] / counts["customers"],
        "Control customers with would_email": counts["control_would_email"],
        "Men's emails": counts["mens"],
    }


def compare_with_reference(numbers: Mapping) -> list[str]:
    """What is outside its tolerance, in words. An empty list means that everything matches."""
    problems = []
    for name, (expected, tolerance) in REFERENCE.items():
        found = numbers[name]
        matches = found == expected if isinstance(expected, list) else abs(found - expected) <= tolerance
        if not matches:
            problems.append(f"{name}: {found}, not {expected} (tolerance {tolerance})")
    return problems


def rehearse(root: Path, *, load_data: Callable[[Path], pd.DataFrame] = load_data) -> list[str]:
    """Run the whole job on shuffled outcomes. Returns what doesn't match the brief."""
    root, econ = Path(root), load_economics()
    real = load_data(root)
    shuffled = shuffle_outcomes(real)
    if shuffled[OUTCOMES].equals(real[OUTCOMES]):
        raise RuntimeError("the shuffle changed nothing: these are the real outcomes, and a rehearsal never uses them")

    shutil.rmtree(root / FOLDER, ignore_errors=True)
    model, manifest = FOLDER / "model.txt", FOLDER / "model.yaml"
    save_final_model(fit_final(shuffled, econ), econ, root / model, root / manifest, commit="rehearsal")
    customers = shuffled[list(FEATURES)].assign(customer_id=np.arange(len(shuffled)))
    folder = run_campaign(root, customers, CAMPAIGN_ID, model=model, manifest=manifest, campaigns=FOLDER / "campaigns")

    numbers = table(folder, econ.budget_share)
    print("\nREHEARSAL: the model was fitted on shuffled outcomes. This list means nothing.\n")
    for name, (expected, _) in REFERENCE.items():
        found = numbers[name]
        print(f"{name:<36}{f'{found:.1f}' if isinstance(found, float) else found}   (brief: {expected})")
    return compare_with_reference(numbers)


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    argparse.ArgumentParser(description="Rehearse a campaign on shuffled outcomes.").parse_args(arguments)
    problems = rehearse(root)
    if problems:
        raise SystemExit("\nDOES NOT MATCH the Phase 8 brief. Stop and ask.\n" + "\n".join(problems))
    print(f"\nMATCHES the Phase 8 brief: all {len(REFERENCE)} rows are within their tolerance")
