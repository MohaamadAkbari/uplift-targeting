"""The model that production runs: one fixed S-learner, fitted on every customer (D133, D136).

It is not one of the models that were judged. It has seen every customer's outcome, so its list must never be valued on
Hillstrom outcomes: on shuffled outcomes, where scores can't help, such a value looked like a gain every time (D133).

The model is saved as LightGBM's own text, which holds no code, unlike a pickle. The file isn't committed. Its SHA-256
is, in configs/final_model.yaml, with everything that made it, and a model that doesn't match is refused.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
from collections.abc import Callable, Sequence
from importlib.metadata import version
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import yaml

from uplift_targeting.config import Economics, customer_profit, load_economics
from uplift_targeting.data.hillstrom import SHA256
from uplift_targeting.evaluate.judge_guard import check_clean_tree
from uplift_targeting.features.build import COLUMNS, build_features
from uplift_targeting.models.fitting import Fitted
from uplift_targeting.models.official import check_package, head, load_data
from uplift_targeting.models.uplift import TREATMENT, SLearner, fit_learner

LEARNER, GRID_ROW, SEED = "S", "G4", 0  # chosen most often in Phase 5: 6 of 25 folds (D133)
MODEL = Path("models/final_model.txt")
MANIFEST = Path("configs/final_model.yaml")
MODEL_COLUMNS = (*COLUMNS, TREATMENT)
# What the model's scores depend on. The budget and the control group belong to a campaign, not to the model
MODEL_ECONOMICS = ("currency", "margin_rate", "discount_rate", "cost_per_contact")
LIBRARIES = ("lightgbm", "numpy", "pandas", "pyarrow", "scikit-learn", "scipy")


class FinalModelError(RuntimeError):
    """The model file isn't the recorded one, or it was made for other columns or economics."""


def library_versions() -> dict[str, str]:
    return {"python": platform.python_version(), **{name: version(name) for name in LIBRARIES}}


def _economics(econ: Economics) -> dict:
    return {name: getattr(econ, name) for name in MODEL_ECONOMICS}


def fit_final(df: pd.DataFrame, econ: Economics) -> SLearner:
    """The final model, fitted on every customer in `df`."""
    profit = customer_profit(df["spend"], df["emailed"], econ)
    everyone = np.arange(len(df))
    return fit_learner(
        LEARNER, GRID_ROW, build_features(df), profit, df["conversion"], df["emailed"], everyone, seed=SEED
    )


def _content(learner: SLearner) -> bytes:
    return learner.model.model.booster_.model_to_string().encode()


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(content)
    part.replace(path)  # so that a crash never leaves half a file


def save_final_model(learner: SLearner, econ: Economics, model: Path, manifest: Path, *, commit: str) -> None:
    """Write the model, and the manifest that every later use is checked against."""
    content = _content(learner)
    record = {
        "model_sha256": hashlib.sha256(content).hexdigest(),
        "learner": LEARNER,
        "grid_row": GRID_ROW,
        "seed": SEED,
        "commit": commit,
        "data_sha256": SHA256,
        "customers": int(learner.rows.size),
        "columns": list(learner.model.columns),
        "economics": _economics(econ),
        "machine": f"{platform.system()} {platform.machine()}",
        "versions": library_versions(),
    }
    _write(model, content)
    _write(
        manifest,
        b"# What made the final model, and its SHA-256 (D133, D136). Written by `make final-model`: never edit it.\n"
        + yaml.safe_dump(record, sort_keys=False).encode(),
    )


def load_final_model(model: Path, manifest: Path, econ: Economics) -> SLearner:
    """The recorded model, ready to score. Refuses another file, other columns or other economics."""
    for path in (model, manifest):
        if not Path(path).exists():
            raise FinalModelError(f"{path} doesn't exist: run `make final-model` first")
    record, content = yaml.safe_load(Path(manifest).read_text()), Path(model).read_bytes()
    found = hashlib.sha256(content).hexdigest()
    if found != record["model_sha256"]:
        raise FinalModelError(f"{model} has SHA-256 {found}, not the recorded {record['model_sha256']} (D136)")
    booster = lgb.Booster(model_str=content.decode())
    if not tuple(record["columns"]) == tuple(booster.feature_name()) == MODEL_COLUMNS:
        raise FinalModelError(f"the model's columns aren't the ones this code builds: {list(MODEL_COLUMNS)}")
    wrong = [
        f"{name} is {value}, not {record['economics'].get(name)}"
        for name, value in _economics(econ).items()
        if record["economics"].get(name) != value
    ]
    if wrong:
        raise FinalModelError(f"the model was made for other economics: {'; '.join(wrong)}. Refit it (D136)")
    # The learner's own formula, on the reloaded trees. The rows it was fitted on aren't kept in the file
    return SLearner(Fitted(booster, np.array([], dtype=int), MODEL_COLUMNS))


def make_final_model(root: Path, *, load_data: Callable[[Path], pd.DataFrame] = load_data) -> None:
    """Fit and record the final model. Once it is recorded, only rebuild the same file."""
    root = Path(root)
    check_package(root)
    check_clean_tree(root)
    econ = load_economics()
    learner = fit_final(load_data(root), econ)
    manifest = root / MANIFEST
    if not manifest.exists():
        save_final_model(learner, econ, root / MODEL, manifest, commit=head(root))
        print(f"The model is in {MODEL}. Commit {MANIFEST}")
        return
    content, record = _content(learner), yaml.safe_load(manifest.read_text())
    if hashlib.sha256(content).hexdigest() != record["model_sha256"]:
        raise FinalModelError(
            f"the rebuilt model isn't the recorded one, so nothing was saved. It was made on {record['machine']} with "
            f"{record['versions']}: another machine or version can change the last digit. To replace the model on "
            f"purpose, delete {MANIFEST} and commit that first"
        )
    _write(root / MODEL, content)
    print(f"Rebuilt {MODEL}: identical to the recorded model")


def main(arguments: Sequence[str] | None = None, *, root: Path) -> None:
    argparse.ArgumentParser(description="Fit the final model, or rebuild it (D133, D136).").parse_args(arguments)
    make_final_model(root)
