"""The decision layer's one run (ADR 0005). Run with `make policy`."""

from pathlib import Path

from uplift_targeting.policy.run import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
