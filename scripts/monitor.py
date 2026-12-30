"""Read one campaign after its results are in. Run with `make monitor ID=demo-001`."""

from pathlib import Path

from uplift_targeting.monitor.run import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
