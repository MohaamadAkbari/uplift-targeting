"""Have the customers, or their scores, changed since the model was trained? (D148)

PSI, the population stability index, compares the share of customers in each group with the share in the training data:
the sum of (now - then) x ln(now / then). `recency`, `history` and the score are cut into ten groups at the training
data's tenths. The other features use their own categories.

configs/monitoring_reference.yaml holds the cut points and the shares, and never a customer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from uplift_targeting.config import DEFAULT_PATH as ECONOMICS
from uplift_targeting.config import load_economics
from uplift_targeting.data.hillstrom import FILENAME
from uplift_targeting.evaluate.judge_guard import file_sha256
from uplift_targeting.features.build import CATEGORIES, FEATURES, FLAGS, NUMERIC, build_features
from uplift_targeting.monitor.rules import Rules
from uplift_targeting.serve.campaign import read_hillstrom_customers
from uplift_targeting.serve.final_model import MANIFEST, MODEL, load_final_model

REFERENCE = ECONOMICS.with_name("monitoring_reference.yaml")
SCORE = "score"
LEVELS = {**{name: (0, 1) for name in FLAGS}, **CATEGORIES}
OK, LOOK, ALERT, TOO_FEW = "ok", "look", "alert", "too few to judge"
_SEVERITY = (OK, LOOK, ALERT)


class DriftError(ValueError):
    """The customers can't be compared with the training data."""


@dataclass(frozen=True)
class Drift:
    status: str  # the worst of all, or "too few to judge"
    psi: dict[str, float]
    statuses: dict[str, str]


# --- the groups -------------------------------------------------------------------------------------------------------


def _cuts(values) -> list[float]:
    """The training data's tenths. Repeated cut points, as in whole numbers, are kept once."""
    return [float(cut) for cut in np.unique(np.quantile(values, np.arange(1, 10) / 10))]


def _shares_by_cut(values, cuts) -> list[float]:
    values = np.asarray(values, dtype=float)
    if not np.isfinite(values).all():
        raise DriftError("a value isn't a finite number")
    groups = np.searchsorted(cuts, values, side="left")  # a value on a cut point belongs to the group below it
    return (np.bincount(groups, minlength=len(cuts) + 1) / values.size).tolist()


def _shares_by_level(name: str, values) -> list[float]:
    values = pd.Series(values)
    if unknown := sorted(set(values.unique()) - set(LEVELS[name]), key=str):
        raise DriftError(f"{name} has a category that the training data never had: {unknown}")
    return [float((values == level).mean()) for level in LEVELS[name]]


def psi(then, now, floor: float) -> float:
    then, now = np.maximum(then, floor), np.maximum(now, floor)
    return float(np.sum((now - then) * np.log(now / then)))


# --- the training data ------------------------------------------------------------------------------------------------


def build_reference(customers: pd.DataFrame, scores) -> dict:
    """What the training customers looked like: cut points and shares only."""
    reference = {}
    for name in (*FEATURES, SCORE):
        values = scores if name == SCORE else customers[name]
        if name in (*NUMERIC, SCORE):
            cuts = _cuts(values)
            reference[name] = {"cuts": cuts, "shares": _shares_by_cut(values, cuts)}
        else:
            reference[name] = {"levels": list(LEVELS[name]), "shares": _shares_by_level(name, values)}
    return reference


def load_reference(path: str | Path = REFERENCE) -> dict:
    return yaml.safe_load(Path(path).read_text())


def _same(one, other) -> bool:
    """Equal, apart from the last digits of a number, which can depend on the machine."""
    if isinstance(one, dict) and isinstance(other, dict):
        return one.keys() == other.keys() and all(_same(one[key], other[key]) for key in one)
    if isinstance(one, list) and isinstance(other, list):
        return len(one) == len(other) and all(map(_same, one, other))
    if isinstance(one, float) and isinstance(other, float):
        return bool(np.isclose(one, other, rtol=1e-9, atol=1e-12))
    return one == other


def make_reference(root: Path, path: Path = REFERENCE) -> None:
    """Write the reference once. After that, only check that it can be rebuilt."""
    root = Path(root)
    data = root / "data" / "raw" / FILENAME
    customers = read_hillstrom_customers(data)
    scores = load_final_model(root / MODEL, root / MANIFEST, load_economics()).predict(build_features(customers))
    made = {
        "customers": len(customers),
        "data_sha256": file_sha256(data),
        "model_sha256": file_sha256(root / MODEL),
        "groups": build_reference(customers, scores),
    }
    if path.exists():
        if not _same(load_reference(path), made):
            raise DriftError(f"{path.name} doesn't match this model and data. Delete it to replace it on purpose")
        print(f"Rebuilt {path.name}: the same as the recorded one")
        return
    header = (
        "# The training customers in groups, for drift (D148). Written by `make monitor-reference`: never edit it.\n"
    )
    path.write_text(header + yaml.safe_dump(made, sort_keys=False))
    print(f"Wrote {path.name}: commit it")


# --- one campaign -----------------------------------------------------------------------------------------------------


def read_drift(customers: pd.DataFrame, scores, groups: Mapping, rules: Rules) -> Drift:
    """PSI for the seven features and the score. A category that training never saw is refused, whatever the size."""
    found = {}
    for name, then in groups.items():
        values = scores if name == SCORE else customers[name]
        now = _shares_by_cut(values, then["cuts"]) if "cuts" in then else _shares_by_level(name, values)
        found[name] = psi(then["shares"], now, rules.drift_floor)
    if len(customers) < rules.drift_min_customers:
        return Drift(TOO_FEW, found, dict.fromkeys(found, TOO_FEW))
    statuses = {
        name: ALERT if value >= rules.drift_alert else LOOK if value >= rules.drift_look else OK
        for name, value in found.items()
    }
    return Drift(max(statuses.values(), key=_SEVERITY.index), found, statuses)
