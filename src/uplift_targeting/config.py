"""Campaign economics from configs/economics.yaml.

Every value starts as null and is set in Phase 0. Loading refuses unset values, so no experiment can run on
numbers nobody agreed to.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "configs" / "economics.yaml"
OUTCOMES = ("conversion", "visit")


@dataclass(frozen=True)
class Economics:
    currency: str
    cost_per_contact: float
    margin_per_conversion: float
    budget_contacts: int
    control_share: float
    outcome: str

    def __post_init__(self) -> None:
        if self.cost_per_contact < 0:
            raise ValueError("cost_per_contact must be >= 0")
        if self.margin_per_conversion <= 0:
            raise ValueError("margin_per_conversion must be > 0")
        if self.budget_contacts <= 0:
            raise ValueError("budget_contacts must be > 0")
        if not 0 < self.control_share < 1:
            raise ValueError("control_share must be between 0 and 1")
        if self.outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")

    @property
    def break_even_uplift(self) -> float:
        """Smallest uplift in conversion probability at which contacting a customer pays for itself."""
        return self.cost_per_contact / self.margin_per_conversion


def unset_keys(raw: dict) -> list[str]:
    """Names of the economics values that are still null."""
    return [k for k in Economics.__dataclass_fields__ if raw.get(k) is None]


def load_economics(path: str | Path = DEFAULT_PATH) -> Economics:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    missing = unset_keys(raw)
    if missing:
        raise ValueError(f"Economics not set yet (decision D03): {', '.join(missing)} in {path}")
    return Economics(**{k: raw[k] for k in Economics.__dataclass_fields__})
