"""Synthetic campaigns shaped like the Hillstrom file, so unit tests need no data."""

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from uplift_targeting.config import load_economics
from uplift_targeting.data.hillstrom import CONTROL, EMAILS

# After a commit, git tidies up in the background. In a throwaway repository, its lock file can vanish while a test
# copies the folder, which fails the copy. These variables turn it off for every git command that a test starts.
os.environ.update(
    GIT_CONFIG_COUNT="2",
    GIT_CONFIG_KEY_0="maintenance.auto",
    GIT_CONFIG_VALUE_0="false",
    GIT_CONFIG_KEY_1="gc.auto",
    GIT_CONFIG_VALUE_1="0",
)


def make_campaign(n: int, seed: int = 0) -> pd.DataFrame:
    """A cleanly randomised campaign with equal arms, shaped like `hillstrom.load`, that meets the data contract."""
    rng = np.random.default_rng(seed)
    arm = rng.permutation(np.resize(np.array([CONTROL, *EMAILS]), n))
    mens = rng.integers(0, 2, n)
    buys = rng.random(n) < 0.01
    return pd.DataFrame(
        {
            "recency": rng.integers(1, 13, n),
            "history_segment": "1) $0 - $100",
            "history": (29.99 + rng.exponential(200, n)).round(2),
            "mens": mens,
            "womens": np.where(mens == 0, 1, rng.integers(0, 2, n)),
            "zip_code": rng.choice(["Rural", "Surburban", "Urban"], n, p=[0.15, 0.45, 0.40]),
            "newbie": rng.integers(0, 2, n),
            "channel": rng.choice(["Multichannel", "Phone", "Web"], n, p=[0.12, 0.44, 0.44]),
            "arm": arm,
            "visit": (buys | (rng.random(n) < 0.15)).astype(int),
            "conversion": buys.astype(int),
            "spend": np.where(buys, (29.99 + rng.exponential(90, n)).round(2), 0.0),
            "emailed": arm != CONTROL,
        }
    )


def make_buying_campaign(n: int, seed: int = 0) -> pd.DataFrame:
    """The same, with many more buyers: new customers buy far more often when emailed. For tests that fit models."""
    frame = make_campaign(n, seed)
    rng = np.random.default_rng(seed + 1)
    buys = rng.random(n) < np.where((frame["newbie"] == 1) & frame["emailed"], 0.4, 0.05)
    frame["conversion"] = buys.astype(int)
    frame["visit"] = np.maximum(frame["visit"], frame["conversion"])
    frame["spend"] = np.where(buys, (29.99 + rng.exponential(90, n)).round(2), 0.0)
    return frame


@pytest.fixture
def campaign() -> pd.DataFrame:
    return make_campaign(3_000)


@pytest.fixture(scope="session")
def full_campaign() -> pd.DataFrame:
    """As many customers as Hillstrom, for tests that depend on statistical power. Copy it before changing it."""
    return make_campaign(64_000)


# --- a throwaway repository with an official scoring run, for the runs that can happen once ---

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


@pytest.fixture(scope="session")
def buying_campaign() -> pd.DataFrame:
    return make_buying_campaign(1_500)


@pytest.fixture(scope="session")
def scored_repo(tmp_path_factory, buying_campaign):
    """A repository as pull request 6 leaves it: frozen protocol, five seeds of scores, and the baselines report."""
    from uplift_targeting.data.folds import SEEDS, fold_path, fold_sha256, outer_folds, save_folds
    from uplift_targeting.evaluate import baselines, judge
    from uplift_targeting.evaluate.judge_guard import record_freeze
    from uplift_targeting.models import official

    root = tmp_path_factory.mktemp("scored") / "repo"
    for folder in ("docs/decisions", "configs", "src", "reports"):
        (root / folder).mkdir(parents=True)
    (root / "src" / "code.py").write_text("version = 1\n")
    (root / ".gitignore").write_text("/outputs/\n/data/\n")
    (root / official.ADR).write_text("the protocol\n")
    record_freeze(root / official.ADR, root / official.FREEZE)
    folds = {seed: outer_folds(buying_campaign, seed) for seed in SEEDS}
    hashes = {seed: fold_sha256(values) for seed, values in folds.items()}
    (root / official.FOLD_HASHES).write_text(yaml.safe_dump({"outer_folds_sha256": hashes}))
    shutil.copy(ROOT / baselines.PRELIMINARY, root / baselines.PRELIMINARY)
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")
    commit(root, "start")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(official, "check_package", lambda root: None)
        official.run_official(root, load_data=lambda root: buying_campaign, candidates=[("S", "G1")], jobs=1)
        patch.setattr(baselines, "check_folds", lambda *a: None)  # it reads this repository's own hashes
        results, logs = baselines.run_checked(
            buying_campaign, load_economics(), root, root / "outputs" / "selection" / "response"
        )
    report = baselines.build_report(results, logs, (root / baselines.PRELIMINARY).read_text(), load_economics())
    (root / judge.BASELINES).write_text(report)
    for seed in SEEDS:
        save_folds(folds[seed], fold_path(seed, root / "outputs"))
    commit(root, "phase 5")
    return root
