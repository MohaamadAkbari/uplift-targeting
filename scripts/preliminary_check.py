"""Write reports/preliminary_check.md from the Hillstrom file (Phase 0). Run with `make preliminary`."""

from pathlib import Path

from uplift_targeting.config import load_economics
from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME
from uplift_targeting.evaluate.preliminary import main

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    main(DEFAULT_DIR / FILENAME, ROOT / "reports" / "preliminary_check.md", load_economics())
