"""What the email changed: purchases, with an alert, and profit, without one (D146, D149).

Both compare the customers on the list with the control customers who *would have been* on it. The list decides, not
who the email reached: customers whose email failed may differ from the others, so leaving them out would be unfair.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy.stats import norm

from uplift_targeting.config import Economics, customer_profit
from uplift_targeting.evaluate.bootstrap import Interval

OK, ALERT, TOO_FEW, NO_COMPARISON = "ok", "alert", "not enough campaigns yet", "nobody to compare"


class Buyers(NamedTuple):
    """Purchases on each side of the comparison."""

    emailed: int
    emailed_bought: int
    control: int
    control_bought: int

    def both_sides(self) -> bool:
        return self.emailed > 0 and self.control > 0


@dataclass(frozen=True)
class Lift:
    status: str
    campaigns: int
    buyers: Buyers
    interval: Interval | None  # a difference in purchase rates: 0.005 is half a percentage point


@dataclass(frozen=True)
class Profit:
    status: str
    campaigns: int
    interval: Interval | None  # USD per customer on the list, per campaign


def sides(customers: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """The customers on the list, and the control customers who would have been (D134)."""
    listed = customers["email"].notna().to_numpy()
    control = ((customers["group"] == "control") & customers["would_email"]).to_numpy(dtype=bool)
    return listed, control


def count_buyers(customers: pd.DataFrame) -> Buyers:
    listed, control = sides(customers)
    bought = customers["converted"].to_numpy()
    return Buyers(int(listed.sum()), int(bought[listed].sum()), int(control.sum()), int(bought[control].sum()))


# --- purchases --------------------------------------------------------------------------------------------------------


def _wilson(bought, n, z: float):
    p, square = bought / n, z * z
    centre = (p + square / (2 * n)) / (1 + square / n)
    half = z * np.sqrt(p * (1 - p) / n + square / (4 * n * n)) / (1 + square / n)
    return centre - half, centre + half


def newcombe(emailed_bought, emailed, control_bought, control, level: float):
    """The difference between two purchase rates, with Newcombe's interval (1998, method 10). Also works on arrays.

    With about 10 buyers in the control group, the simple interval shows a lift that isn't there more than twice as
    often as it should (Phase 9 brief, Z2).
    """
    z = float(norm.ppf((1 + level) / 2))
    p1, p0 = emailed_bought / emailed, control_bought / control
    low1, high1 = _wilson(emailed_bought, emailed, z)
    low0, high0 = _wilson(control_bought, control, z)
    difference = p1 - p0
    return (
        difference,
        difference - np.sqrt((p1 - low1) ** 2 + (high0 - p0) ** 2),
        difference + np.sqrt((high1 - p1) ** 2 + (p0 - low0) ** 2),
    )


def _interval(buyers: Buyers, level: float) -> Interval:
    found = newcombe(buyers.emailed_bought, buyers.emailed, buyers.control_bought, buyers.control, level)
    return Interval(*(float(value) for value in found))


def one_campaign(buyers: Buyers, level: float) -> Lift:
    """A single campaign: shown, and never an alert. It misses a working email about half the time (Z1)."""
    if not buyers.both_sides():
        return Lift(NO_COMPARISON, 1, buyers, None)
    return Lift(OK, 1, buyers, _interval(buyers, level))


def pooled_lift(campaigns: Sequence[Buyers], window: int, level: float) -> Lift:
    """The last `window` campaigns together, oldest first. An alert if the interval's lower end isn't above zero."""
    last = campaigns[-window:]
    pooled = Buyers(*(sum(values) for values in zip(*last, strict=True))) if last else Buyers(0, 0, 0, 0)
    if len(last) < window:
        return Lift(TOO_FEW, len(last), pooled, None)
    if not pooled.both_sides():
        return Lift(NO_COMPARISON, len(last), pooled, None)
    interval = _interval(pooled, level)
    return Lift(OK if interval.low > 0 else ALERT, len(last), pooled, interval)


# --- profit -----------------------------------------------------------------------------------------------------------


def profit_rows(customers: pd.DataFrame, econ: Economics) -> pd.DataFrame:
    """Each compared customer's two-week profit. An email that wasn't sent costs nothing and gives no discount."""
    listed, control = sides(customers)
    kept = listed | control
    profit = customer_profit(customers["spend"], customers["sent"] != "", econ)
    return pd.DataFrame(
        {"customer_id": customers["customer_id"].to_numpy()[kept], "listed": listed[kept], "profit": profit[kept]}
    )


def _mean_and_variance(rows: pd.DataFrame) -> tuple[float, float]:
    """The mean profit, and its variance with each customer's campaigns kept together: the same people come back."""
    per_customer = rows.groupby("customer_id")["profit"].agg(["sum", "size"])
    mean, customers = rows["profit"].mean(), len(per_customer)
    if customers < 2:
        return float(mean), float("nan")
    residual = per_customer["sum"] - mean * per_customer["size"]
    return float(mean), float((residual**2).sum() / len(rows) ** 2 * customers / (customers - 1))


def pooled_profit(campaigns: Sequence[pd.DataFrame], window: int, level: float) -> Profit:
    """Profit per customer on the list, against the comparison group, over every campaign. Never an alert (D149).

    Shown from `window` campaigns on. With one campaign, so few control customers buy that the interval sits too high
    about 11% of the time instead of 2.5%. With four, it covers the truth about 93% of the time instead of 95%.
    """
    if len(campaigns) < window:
        return Profit(TOO_FEW, len(campaigns), None)
    rows = pd.concat(campaigns, ignore_index=True)
    listed, control = rows[rows["listed"]], rows[~rows["listed"]]
    if listed.empty or control.empty:
        return Profit(NO_COMPARISON, len(campaigns), None)
    (with_email, variance1), (without, variance0) = _mean_and_variance(listed), _mean_and_variance(control)
    half = float(norm.ppf((1 + level) / 2)) * float(np.sqrt(variance1 + variance0))
    if not np.isfinite(half):
        return Profit(NO_COMPARISON, len(campaigns), None)
    difference = with_email - without
    return Profit(OK, len(campaigns), Interval(difference, difference - half, difference + half))
