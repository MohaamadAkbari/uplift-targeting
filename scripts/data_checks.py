"""Write reports/data_checks.md from the Hillstrom file (Phase 2). Run with `make eda`."""

import sys
from pathlib import Path

from uplift_targeting.data.checks_report import main
from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    sys.exit(main(DEFAULT_DIR / FILENAME, ROOT / "reports" / "data_checks.md"))
