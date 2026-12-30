"""The monitoring rules in configs/monitoring.yaml (D146-D151, D156)."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

import yaml

from uplift_targeting.config import DEFAULT_PATH as ECONOMICS

DEFAULT_PATH = ECONOMICS.with_name("monitoring.yaml")
WHOLE = ("window", "drift_min_customers", "rehearsal_seed", "rehearsal_draws", "scenario_seed")


@dataclass(frozen=True)
class Rules:
    window: int
    level: float
    size_limit: float
    send_limit: float
    drift_look: float
    drift_alert: float
    drift_min_customers: int
    drift_floor: float
    rehearsal_seed: int
    rehearsal_draws: int
    scenario_seed: int

    def __post_init__(self) -> None:
        for name in WHOLE:
            if type(getattr(self, name)) is not int:
                raise ValueError(f"{name} must be a whole number")
        if min(self.window, self.drift_min_customers, self.rehearsal_draws) < 1:
            raise ValueError("window, drift_min_customers and rehearsal_draws must be at least 1")
        for name in ("level", "size_limit", "send_limit", "drift_floor"):
            if not 0 < getattr(self, name) < 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if not 0 < self.drift_look < self.drift_alert:
            raise ValueError("drift_look must be above 0 and below drift_alert")


def load_rules(path: str | Path = DEFAULT_PATH) -> Rules:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    names = {field.name for field in fields(Rules)}
    if wrong := names ^ set(raw):
        raise ValueError(f"missing or unknown monitoring rules in {path}: {', '.join(sorted(wrong))}")
    return Rules(**raw)
