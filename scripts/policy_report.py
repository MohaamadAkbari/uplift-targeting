"""Build reports/decision_policy.md from the saved numbers. Run with `make policy-report` (D124)."""

from pathlib import Path

from uplift_targeting.policy.report import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1])
