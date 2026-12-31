"""Rebuild the committed results and compare them with git. Run with `make reproduce` (D167)."""

from pathlib import Path

from uplift_targeting.reproduce import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1])
