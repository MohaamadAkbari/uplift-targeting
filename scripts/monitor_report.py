"""Build reports/monitoring.md from the saved numbers. Run with `make monitor-report`."""

from pathlib import Path

from uplift_targeting.monitor.report import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1])
