"""The Hillstrom / MineThatData e-mail dataset (decision log D15).

`python -m uplift_targeting.data.hillstrom` (or `make data`) downloads the file into data/raw/ from the
scikit-uplift data release and checks it against the SHA-256 recorded in D15 before it is used.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import ssl
import tempfile
import urllib.request
from pathlib import Path

import certifi
import pandas as pd

FILENAME = "hillstorm_no_indices.csv.gz"  # the publisher's spelling
URL = f"https://github.com/maks-sh/scikit-uplift-data/releases/download/hillstrom-v1/{FILENAME}"
SHA256 = "bab6578f60db5d792f1c2372c502f029152a5249cf5ea84390f3b7f885d7234f"
N_ROWS = 64_000
DEFAULT_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"

CONTROL = "No E-Mail"
EMAILS = ("Mens E-Mail", "Womens E-Mail")
OUTCOMES = ("visit", "conversion", "spend")


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path: str | Path) -> Path:
    """Raise unless the file is the release recorded in D15."""
    path = Path(path)
    found = sha256(path)
    if found != SHA256:
        raise ValueError(f"{path} has SHA-256 {found}, expected {SHA256} (D15). Delete it and run `make data`.")
    return path


def ssl_context() -> ssl.SSLContext:
    """The system's trusted roots plus certifi's (D27).

    Python from python.org on macOS ships without trusted roots, so the system context alone fails there. Adding
    certifi's roots, rather than replacing the system's, keeps working behind proxies that install their own root.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def download(data_dir: str | Path = DEFAULT_DIR, url: str = URL) -> Path:
    """Download the file once and verify it.

    Nothing is left behind on failure: a network error, an interrupted transfer or a failed checksum all delete the
    partial file (D23).
    """
    data_dir = Path(data_dir)
    path = data_dir / FILENAME
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=data_dir, suffix=".part", delete=False) as tmp:
            part = Path(tmp.name)
        try:
            with urllib.request.urlopen(url, timeout=60, context=ssl_context()) as response, open(part, "wb") as out:
                shutil.copyfileobj(response, out)
            verify(part)
        except BaseException:  # also Ctrl-C mid-download
            part.unlink(missing_ok=True)
            raise
        part.replace(path)
    return verify(path)


def load(path: str | Path = DEFAULT_DIR / FILENAME) -> pd.DataFrame:
    """The dataset with the arm named `arm` and a boolean `emailed` column."""
    df = pd.read_csv(path).rename(columns={"segment": "arm"})
    unknown = set(df["arm"]) - {CONTROL, *EMAILS}
    if unknown:
        raise ValueError(f"unexpected arms: {sorted(unknown)}")
    df["emailed"] = df["arm"] != CONTROL
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", nargs="?", default=DEFAULT_DIR, type=Path)
    path = download(parser.parse_args().data_dir)
    rows = len(load(path))
    if rows != N_ROWS:
        raise ValueError(f"{path} has {rows} rows, expected {N_ROWS}")
    print(f"{path}: {rows:,} rows, SHA-256 verified (D15)")


if __name__ == "__main__":
    main()
