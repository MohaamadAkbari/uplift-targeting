"""How often the lift rules are right and wrong, on purchase counts alone (Phase 9 brief, step 4).

Each draw is 8 campaigns of buyers, from purchase rates that are known. The rates, the group sizes and the table are the
brief's. The interval and the alert are the ones in lift.py, so a wrong formula, window or limit doesn't match.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence

import numpy as np

from uplift_targeting.monitor.lift import newcombe
from uplift_targeting.monitor.rules import Rules, load_rules

EMAILED, CONTROL = 17_304, 1_808  # demo-001's list, and its control customers who would have been on it
BASE_RATE, EFFECT = 0.005726, 0.004955  # purchases without an email, and what the average email added (Phase 0)
CAMPAIGNS, CHANGE = 8, 5  # what changes in a scenario changes from the fifth campaign on
HEALTHY, DEAD, HALVED = "healthy", "dead", "halved"
# The brief's table, in percent: the value and its tolerance
REFERENCE = {
    "Healthy: one campaign shows no clear lift": (47.2, 1.5),
    "No effect: one campaign shows a lift": (1.6, 0.5),
    "Healthy: 4-campaign false alarm, at any point in 8": (2.3, 0.7),
    "Email dead from campaign 5: alarm at campaign 8": (97.9, 0.7),
    "Effect halved from campaign 5: alarm at campaign 8": (36.4, 1.5),
}


def effects(kind: str) -> np.ndarray:
    """What the email adds to the purchase rate in each campaign."""
    later = {HEALTHY: EFFECT, DEAD: 0.0, HALVED: EFFECT / 2}[kind]
    return np.where(np.arange(1, CAMPAIGNS + 1) < CHANGE, EFFECT, later)


def clear_lift(emailed: np.ndarray, control: np.ndarray, window: int, level: float) -> np.ndarray:
    """For every draw, whether each run of `window` campaigns, pooled, has its interval above zero."""

    def pooled(counts):
        return np.lib.stride_tricks.sliding_window_view(counts, window, axis=1).sum(axis=2)

    low = newcombe(pooled(emailed), window * EMAILED, pooled(control), window * CONTROL, level)[1]
    return low > 0


def measure(rules: Rules) -> dict[str, float]:
    """The table's five rows, in percent."""
    rng, shape = np.random.default_rng(rules.rehearsal_seed), (rules.rehearsal_draws, CAMPAIGNS)

    def draw(effect):
        return rng.binomial(EMAILED, BASE_RATE + effect, shape), rng.binomial(CONTROL, BASE_RATE, shape)

    healthy, nothing = draw(effects(HEALTHY)), draw(0.0)
    dead, halved = draw(effects(DEAD)), draw(effects(HALVED))
    shares = (
        ~clear_lift(*healthy, 1, rules.level),
        clear_lift(*nothing, 1, rules.level),
        (~clear_lift(*healthy, rules.window, rules.level)).any(axis=1),
        ~clear_lift(*dead, rules.window, rules.level)[:, -1],
        ~clear_lift(*halved, rules.window, rules.level)[:, -1],
    )
    return {name: float(100 * share.mean()) for name, share in zip(REFERENCE, shares, strict=True)}


def compare(numbers: Mapping[str, float]) -> list[str]:
    """What is outside its tolerance, in words. An empty list means that everything matches."""
    return [
        f"{name}: {numbers[name]:.1f}%, not {expected}% (tolerance {tolerance})"
        for name, (expected, tolerance) in REFERENCE.items()
        if not abs(numbers[name] - expected) <= tolerance
    ]


def main(arguments: Sequence[str] | None = None) -> None:
    argparse.ArgumentParser(description="Rehearse the lift rules on invented purchase counts.").parse_args(arguments)
    rules = load_rules()
    numbers = measure(rules)
    print(f"{rules.rehearsal_draws:,} draws of {CAMPAIGNS} invented campaigns\n")
    for name, (expected, tolerance) in REFERENCE.items():
        print(f"{name:<52}{numbers[name]:5.1f}%   (brief: {expected}%, tolerance {tolerance})")
    if problems := compare(numbers):
        raise SystemExit("\nDOES NOT MATCH the Phase 9 brief. Stop and ask.\n" + "\n".join(problems))
    print(f"\nMATCHES the Phase 9 brief: all {len(REFERENCE)} rows are within their tolerance")
