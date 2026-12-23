"""The official scoring run (Phase 5, step 5). Run once, with `make uplift`; then `make uplift-verify`."""

from pathlib import Path

from uplift_targeting.models.official import main

if __name__ == "__main__":  # needed: the worker processes import this file again
    main(root=Path(__file__).resolve().parents[1])
