"""Synthetic campaigns shaped like the Hillstrom file, so unit tests need no data."""

import numpy as np
import pandas as pd
import pytest

from uplift_targeting.data.hillstrom import CONTROL, EMAILS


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
