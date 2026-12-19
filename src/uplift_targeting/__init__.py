"""Retention campaign targeting with uplift modelling."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("uplift-targeting")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0.0.0"
