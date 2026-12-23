"""Write reports/experiments.md from the official run's logs and scores (Phase 5). Run with `make experiments`."""

from pathlib import Path

from uplift_targeting.evaluate.experiments import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1])
