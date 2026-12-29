"""Fit the final model, or rebuild the recorded one (D133, D136). Run with `make final-model`."""

from pathlib import Path

from uplift_targeting.serve.final_model import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
