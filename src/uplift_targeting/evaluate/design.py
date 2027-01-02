"""What the next campaign should test, and what it can show (Phase 10 brief, step 1; D161-D166).

Nothing here looks at a customer, a score or a model. Hillstrom's outcomes enter only as the averages and spreads of
whole groups. Chances are worked out exactly from the binomial distribution. Only "how many campaigns until an alert"
needs random draws, because the readings overlap.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil, sqrt

import numpy as np
import pandas as pd
from scipy.stats import binom, norm

from uplift_targeting.config import Economics, customer_profit
from uplift_targeting.data.hillstrom import EMAILS
from uplift_targeting.monitor.lift import newcombe

CUSTOMERS = 64_000
SHARES = (0.05, 0.10, 0.20)  # control groups compared
POWER, LEVEL = 0.80, 0.95
WINDOW = 4  # campaigns read together (D146)
PROFIT_GOAL, POLICY_GAIN = 0.05, 0.02  # USD per customer on the list, and per customer
MULTIPLES = (1.0, 1.25, 1.5, 2.0)  # what the discount might do to the purchase rate
SEED, DRAWS, LONGEST = 0, 20_000, 60  # for the campaigns until an alert
DROP, KEEP, NOT_SETTLED = "drop the discount", "keep the discount", "not settled"
_TAIL = 1e-12  # counts rarer than this are left out of the exact sums

# The brief's table: value and tolerance. Shares are in percent
REFERENCE = {
    "5% control: one campaign misses the average effect": (73, 1.5),
    "10% control: one campaign misses the average effect": (45, 1.5),
    "20% control: one campaign misses the average effect": (16, 1.5),
    "5% control: four campaigns miss it": (10.3, 0.7),
    "10% control: four campaigns miss it": (0.4, 0.7),
    "20% control: four campaigns miss it": (0.0, 0.7),
    "5% control: campaigns to detect $0.05": (41, 1),
    "10% control: campaigns to detect $0.05": (22, 1),
    "20% control: campaigns to detect $0.05": (12, 1),
    "Halved effect, 10% control: campaigns to an 80% chance of an alert": (12, 1),
    "Halved effect, 20% control: campaigns to an 80% chance of an alert": (34, 1),
    "Weaker than expected: a healthy email is flagged": (2.9, 0.7),
    "Weaker than expected: a halved effect is found": (85, 1.5),
    "Discount changes nothing: drop it": (81.4, 1),
    "Discount doubles purchases: keep it": (69.5, 1),
    "Discount just pays for itself: not settled": (95.0, 0.7),
    "Customers per group to see $0.02 from a better policy": (460_000, 1_000),
}


@dataclass(frozen=True)
class Facts:
    """Whole groups of the 2008 campaign: purchase rates, and how much profit varies between customers."""

    rate_none: float
    rate_emailed: float
    rate_mens: float
    rate_womens: float
    spend_none: float  # mean spend, buyers or not
    spend_emailed: float
    variance_none: float  # of profit
    variance_discount: float  # emailed, with the discount
    variance_full: float  # emailed, without it

    @property
    def effect(self) -> float:
        return self.rate_emailed - self.rate_none


def read_facts(df: pd.DataFrame, econ: Economics) -> Facts:
    emailed = df["emailed"].to_numpy(dtype=bool)
    spend, bought = df["spend"].to_numpy(dtype=float), df["conversion"]
    arms = bought.groupby(df["arm"]).mean()
    return Facts(
        rate_none=float(bought[~emailed].mean()),
        rate_emailed=float(bought[emailed].mean()),
        rate_mens=float(arms[EMAILS[0]]),
        rate_womens=float(arms[EMAILS[1]]),
        spend_none=float(spend[~emailed].mean()),
        spend_emailed=float(spend[emailed].mean()),
        variance_none=float(np.var(customer_profit(spend[~emailed], False, econ))),
        variance_discount=float(np.var(customer_profit(spend[emailed], True, econ))),
        variance_full=float(np.var(customer_profit(spend[emailed], True, econ.with_discount(0.0)))),
    )


# --- sample sizes -----------------------------------------------------------------------------------------------------


def _z_sum() -> float:
    """What the true difference must be, in standard errors, to be shown with the wanted power."""
    return float(norm.ppf((1 + LEVEL) / 2) + norm.ppf(POWER))


def customers_per_group(difference: float, variance: float) -> float:
    """To compare two averages: 2 x (1.96 + 0.84)^2 x variance / difference^2."""
    return 2 * _z_sum() ** 2 * variance / difference**2


def group_sizes(share: float, econ: Economics) -> tuple[int, int]:
    """Customers on the list, and control customers who would have been on it, with this control share."""
    return round(econ.budget_share * CUSTOMERS * (1 - share)), round(econ.budget_share * CUSTOMERS * share)


# --- exact chances ----------------------------------------------------------------------------------------------------


def _counts(n: int, rate: float) -> tuple[np.ndarray, np.ndarray]:
    counts = np.arange(binom.ppf(_TAIL, n, rate), binom.ppf(1 - _TAIL, n, rate) + 1)
    return counts, binom.pmf(counts, n, rate)


def _grid(n1: int, rate1: float, n0: int, rate0: float):
    """Every pair of purchase counts that can reasonably happen, and how likely it is."""
    (x1, p1), (x0, p0) = _counts(n1, rate1), _counts(n0, rate0)
    return x1[:, None], x0[None, :], np.outer(p1, p0)


def lift_chances(n1: int, rate1: float, n0: int, rate0: float, expected: float = 0.0) -> tuple[float, float]:
    """The chances of a clear lift, and of a lift that is clearly below `expected`, with the monitor's interval."""
    x1, x0, likely = _grid(n1, rate1, n0, rate0)
    _, low, high = newcombe(x1, n1, x0, n0, LEVEL)
    return float(likely[low > 0].sum()), float(likely[high < expected].sum())


# --- the discount -----------------------------------------------------------------------------------------------------


def break_even(econ: Economics) -> float:
    """How many times as many purchases the discount must bring to pay for itself, with the same average basket."""
    return econ.margin_rate / (econ.margin_rate - econ.discount_rate)


def discount_interval(bought_with, n_with, bought_without, n_without, multiple: float):
    """The purchase rate with the discount minus `multiple` times the rate without it. Also works on arrays.

    The simple interval is right here: each group has about 100 buyers or more. At break-even it is wrong on each side
    about 2.5% of the time, as it should be, which it isn't with the monitor's 10 buyers (Phase 9 brief, Z2).
    """
    with_it, without = bought_with / n_with, bought_without / n_without
    difference = with_it - multiple * without
    error = np.sqrt(with_it * (1 - with_it) / n_with + multiple**2 * without * (1 - without) / n_without)
    half = float(norm.ppf((1 + LEVEL) / 2)) * error
    return difference, difference - half, difference + half


def decide_discount(bought_with: int, n_with: int, bought_without: int, n_without: int, econ: Economics) -> str:
    """The rule in D163, set before any such campaign exists. If it isn't settled, the discount is dropped too."""
    for bought, customers in ((bought_with, n_with), (bought_without, n_without)):
        if not (bought == bought // 1 and customers == customers // 1 and 0 <= bought <= customers and customers > 0):
            raise ValueError(
                f"{bought} buyers among {customers} customers: give whole numbers, and no more buyers than customers"
            )
    _, low, high = discount_interval(bought_with, n_with, bought_without, n_without, break_even(econ))
    return DROP if high < 0 else KEEP if low > 0 else NOT_SETTLED


def discount_chances(n: int, rate: float, multiple: float, econ: Economics) -> dict[str, float]:
    """How likely each answer is, if the discount really multiplies purchases by `multiple`."""
    x1, x0, likely = _grid(n, rate * multiple, n, rate)
    _, low, high = discount_interval(x1, n, x0, n, break_even(econ))
    drop, keep = float(likely[high < 0].sum()), float(likely[low > 0].sum())
    return {DROP: drop, KEEP: keep, NOT_SETTLED: 1 - drop - keep}


# --- campaigns until an alert -----------------------------------------------------------------------------------------


def campaigns_until_alert(n1: int, rate1: float, n0: int, rate0: float) -> int:
    """The first campaign by which the lift alert has come with the wanted chance, reading the last 4 each time."""
    rng = np.random.default_rng(SEED)

    def pooled(n, rate):
        counts = rng.binomial(n, rate, (DRAWS, LONGEST))
        return np.lib.stride_tricks.sliding_window_view(counts, WINDOW, axis=1).sum(axis=2)

    low = newcombe(pooled(n1, rate1), WINDOW * n1, pooled(n0, rate0), WINDOW * n0, LEVEL)[1]
    come = np.maximum.accumulate(low <= 0, axis=1).mean(axis=0)
    if come[-1] < POWER:
        raise ValueError(f"the alert is still too unlikely after {LONGEST} campaigns")
    return WINDOW + int(np.argmax(come >= POWER))


# --- everything together ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Control:
    share: float
    listed: int
    compared: int
    missed_by_one: float
    missed_by_four: float
    campaigns_for_profit: int
    purchases_given_up: float  # per campaign, against today's control share
    halved_alert: int | None  # campaigns until the lift alert notices a halved effect


@dataclass(frozen=True)
class Design:
    facts: Facts
    controls: tuple[Control, ...]
    weaker_healthy: float
    weaker_halved: float
    break_even: float
    per_group: int
    discount: dict[float, dict[str, float]]
    budget_per_group: int  # counting only customers outside the control group (D11)
    budget_drops: float  # the chance that this smaller size drops a useless discount
    profit_settles: float  # the chance that profit alone shows a useless discount to be worse
    email_shown: float  # purchases, without the discount, against no email
    email_profit: float  # what that email earned per customer in 2008
    email_profit_seen: float  # the smallest profit that one campaign can detect
    email_profit_campaigns: int  # campaigns like this one to detect what it earned in 2008
    mens_shown: float
    policy_customers: float


def _control(share: float, facts: Facts, econ: Economics) -> Control:
    listed, compared = group_sizes(share, econ)
    rates = facts.rate_emailed, facts.rate_none

    def missed(campaigns):
        return 1 - lift_chances(campaigns * listed, rates[0], campaigns * compared, rates[1])[0]

    variance = facts.variance_discount / listed + facts.variance_none / compared
    halved = facts.rate_none + facts.effect / 2
    return Control(
        share=share,
        listed=listed,
        compared=compared,
        missed_by_one=missed(1),
        missed_by_four=missed(WINDOW),
        campaigns_for_profit=ceil(_z_sum() ** 2 * variance / PROFIT_GOAL**2),
        purchases_given_up=(share - econ.control_share) * econ.budget_share * CUSTOMERS * facts.effect,
        halved_alert=campaigns_until_alert(listed, halved, compared, rates[1]) if share >= econ.control_share else None,
    )


def make_design(facts: Facts, econ: Economics) -> Design:
    controls = tuple(_control(share, facts, econ) for share in SHARES)
    listed, compared = (WINDOW * size for size in group_sizes(econ.control_share, econ))
    none, effect = facts.rate_none, facts.effect
    n = round(econ.budget_share * CUSTOMERS / 2)
    within = round(econ.budget_share * CUSTOMERS * (1 - econ.control_share) / 2)
    lost = econ.discount_rate * facts.spend_emailed  # what a useless discount costs, per emailed customer
    error = sqrt((facts.variance_discount + facts.variance_full) / n)
    emailed = econ.budget_share
    earned = econ.margin_rate * (facts.spend_emailed - facts.spend_none) - econ.cost_per_contact
    seen = _z_sum() * sqrt(facts.variance_full / n + facts.variance_none / (CUSTOMERS - 2 * n))
    return Design(
        facts=facts,
        controls=controls,
        weaker_healthy=lift_chances(listed, none + effect, compared, none, expected=effect)[1],
        weaker_halved=lift_chances(listed, none + effect / 2, compared, none, expected=effect)[1],
        break_even=break_even(econ),
        per_group=n,
        discount={m: discount_chances(n, facts.rate_emailed, m, econ) for m in MULTIPLES},
        budget_per_group=within,
        budget_drops=discount_chances(within, facts.rate_emailed, 1.0, econ)[DROP],
        profit_settles=float(norm.sf(norm.ppf((1 + LEVEL) / 2) - lost / error)),
        email_shown=lift_chances(n, facts.rate_emailed, CUSTOMERS - 2 * n, none)[0],
        email_profit=earned,
        email_profit_seen=seen,
        email_profit_campaigns=ceil((seen / earned) ** 2),
        mens_shown=lift_chances(n, facts.rate_mens, n, facts.rate_womens)[0],
        policy_customers=customers_per_group(
            POLICY_GAIN, emailed * facts.variance_discount + (1 - emailed) * facts.variance_none
        ),
    )


def numbers(design: Design) -> dict[str, float]:
    """The brief's table, measured. Shares in percent."""
    found = {}
    for control in design.controls:
        name = f"{control.share:.0%} control: "
        found[name + "one campaign misses the average effect"] = 100 * control.missed_by_one
        found[name + "four campaigns miss it"] = 100 * control.missed_by_four
        found[name + "campaigns to detect $0.05"] = control.campaigns_for_profit
        if control.halved_alert is not None:
            words = "campaigns to an 80% chance of an alert"
            found[f"Halved effect, {control.share:.0%} control: {words}"] = control.halved_alert
    found["Weaker than expected: a healthy email is flagged"] = 100 * design.weaker_healthy
    found["Weaker than expected: a halved effect is found"] = 100 * design.weaker_halved
    found["Discount changes nothing: drop it"] = 100 * design.discount[1.0][DROP]
    found["Discount doubles purchases: keep it"] = 100 * design.discount[2.0][KEEP]
    found["Discount just pays for itself: not settled"] = 100 * design.discount[1.5][NOT_SETTLED]
    found["Customers per group to see $0.02 from a better policy"] = design.policy_customers
    return found


def compare(found: Mapping[str, float]) -> list[str]:
    """What is outside its tolerance, in words. An empty list means that everything matches the brief."""
    if found.keys() != REFERENCE.keys():
        raise ValueError(f"not the brief's numbers: {sorted(found.keys() ^ REFERENCE.keys())}")
    return [
        f"{name}: {found[name]:,.1f}, not {expected:,} (tolerance {tolerance:,})"
        for name, (expected, tolerance) in REFERENCE.items()
        if not abs(found[name] - expected) <= tolerance
    ]
