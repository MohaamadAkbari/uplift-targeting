"""Campaign economics from configs/economics.yaml (decision log D03-D11, ADR 0001).

Loading refuses unset or inconsistent values, so no experiment can run on numbers nobody agreed to.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np
import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "configs" / "economics.yaml"
OBJECTIVES = ("profit", "conversion", "visit")


@dataclass(frozen=True)
class Economics:
    currency: str
    margin_rate: float  # share of spend kept as margin
    discount_rate: float  # share of spend given back to emailed buyers
    discount_sensitivity: tuple[float, ...]
    cost_per_contact: float  # per email
    budget_share: float  # cap on the share of eligible customers emailed
    budget_sensitivity: tuple[float, ...]
    control_share: float  # permanent random control group in production
    objective: str

    def __post_init__(self) -> None:
        if not 0 < self.margin_rate <= 1:
            raise ValueError("margin_rate must be in (0, 1]")
        for rate in (self.discount_rate, *self.discount_sensitivity):
            if not 0 <= rate < self.margin_rate:
                raise ValueError("every discount rate must be >= 0 and below margin_rate")
        if self.cost_per_contact < 0:
            raise ValueError("cost_per_contact must be >= 0")
        for share in (self.budget_share, *self.budget_sensitivity):
            if not 0 < share <= 1:
                raise ValueError("every budget share must be in (0, 1]")
        if not 0 < self.control_share < 1:
            raise ValueError("control_share must be in (0, 1)")
        if self.objective not in OBJECTIVES:
            raise ValueError(f"objective must be one of {OBJECTIVES}")

    def with_discount(self, rate: float) -> Economics:
        """The same economics with another discount: for the D04 sensitivity."""
        return replace(self, discount_rate=rate)


def unset_keys(raw: dict) -> list[str]:
    """Names of the economics values that are missing or null."""
    return [f.name for f in fields(Economics) if raw.get(f.name) is None]


def load_economics(path: str | Path = DEFAULT_PATH) -> Economics:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    missing = unset_keys(raw)
    if missing:
        raise ValueError(f"Economics not set: {', '.join(missing)} in {path}")
    values = {f.name: raw[f.name] for f in fields(Economics)}
    for key in ("discount_sensitivity", "budget_sensitivity"):
        values[key] = tuple(values[key])
    return Economics(**values)


def customer_profit(spend, treated, econ: Economics):
    """Two-week profit from one customer (D03).

    Not emailed: margin_rate x spend. Emailed: (margin_rate - discount_rate) x spend - cost_per_contact,
    because the email costs money and its discount goes to every emailed buyer. Works on scalars and arrays.
    """
    spend = np.asarray(spend, dtype=float)
    treated = np.asarray(treated, dtype=bool)
    emailed = (econ.margin_rate - econ.discount_rate) * spend - econ.cost_per_contact
    result = np.where(treated, emailed, econ.margin_rate * spend)
    return float(result) if result.ndim == 0 else result


def email_value(spend_if_emailed, spend_if_not, econ: Economics):
    """Incremental profit of emailing one customer, given their spend in both worlds."""
    return customer_profit(spend_if_emailed, True, econ) - customer_profit(spend_if_not, False, econ)
