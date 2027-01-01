"""Write reports/test_design.md: what the next campaign should test (Phase 10). Run with `make test-design`."""

from pathlib import Path

from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME
from uplift_targeting.evaluate.design_report import main

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    main(DEFAULT_DIR / FILENAME, ROOT / "reports" / "test_design.md")
