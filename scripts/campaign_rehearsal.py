"""Rehearse a campaign on shuffled outcomes. Run with `make campaign-rehearsal`."""

from pathlib import Path

from uplift_targeting.serve.campaign_rehearsal import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
