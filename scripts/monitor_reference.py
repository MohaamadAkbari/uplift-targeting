"""Write the drift reference, or check the recorded one (D148). Run with `make monitor-reference`."""

from pathlib import Path

from uplift_targeting.monitor.drift import make_reference

if __name__ == "__main__":
    make_reference(Path(__file__).resolve().parents[1])
