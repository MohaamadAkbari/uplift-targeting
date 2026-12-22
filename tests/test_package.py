import importlib
import re
from importlib.metadata import version
from pathlib import Path

import pytest

import uplift_targeting

ROOT = Path(__file__).resolve().parents[1]
SUBPACKAGES = ["data", "features", "models", "evaluate", "policy", "serve", "monitor"]


def test_version_matches_pyproject():
    # tomllib only exists from Python 3.11, and we support 3.10
    expected = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    assert uplift_targeting.__version__ == expected


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackages_import(name):
    assert importlib.import_module(f"uplift_targeting.{name}").__doc__


def test_econml_is_installed_at_the_pinned_version():
    # The causal forest uses EconML's default settings, so another version could change the scores (D89, D90)
    pin = re.search(r'"econml==([^"]+)"', (ROOT / "pyproject.toml").read_text())
    assert pin, "pyproject.toml must pin econml to one version"
    assert version("econml") == pin.group(1), "run `make install-uplift`"
