"""The judging run (Phase 6, step 5). Run once, with `make judge`, after the manager's written go (D105)."""

from pathlib import Path

from uplift_targeting.evaluate.judge import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
