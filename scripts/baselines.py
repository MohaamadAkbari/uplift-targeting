"""Write reports/baselines.md from the Hillstrom file (Phase 4). Run with `make baselines`."""

from pathlib import Path

from uplift_targeting.config import load_economics
from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME
from uplift_targeting.evaluate.baselines import main

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    main(DEFAULT_DIR / FILENAME, ROOT / "reports" / "baselines.md", load_economics(), ROOT)
