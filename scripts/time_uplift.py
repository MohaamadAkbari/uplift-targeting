"""Time one fold of nested selection on shuffled outcomes (Phase 5, step 4)."""

from uplift_targeting.models.rehearsal import main

if __name__ == "__main__":  # needed: the worker processes import this file again
    main()
