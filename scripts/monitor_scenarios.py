"""Run the four monitoring scenarios, once. Run with `make monitor-scenarios`."""

from pathlib import Path

from uplift_targeting.monitor.scenarios import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
