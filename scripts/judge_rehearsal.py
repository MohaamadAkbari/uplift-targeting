"""Rehearse the judging run on shuffled outcomes and invented scores. Run with `make judge-rehearsal` (D106)."""

from pathlib import Path

from uplift_targeting.evaluate.judge_rehearsal import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
