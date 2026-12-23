"""Build reports/evaluation.md from the judge's saved numbers. Run with `make evaluation` (D108)."""

from pathlib import Path

from uplift_targeting.evaluate.evaluation import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1])
