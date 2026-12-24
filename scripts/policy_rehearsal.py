"""Rehearse the decision layer on shuffled outcomes. Run with `make policy-rehearsal`."""

from pathlib import Path

from uplift_targeting.policy.rehearsal import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
