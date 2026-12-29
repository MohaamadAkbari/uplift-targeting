"""Write one campaign's targeting list. Run with `make campaign ID=demo-001`."""

from pathlib import Path

from uplift_targeting.serve.campaign import main

if __name__ == "__main__":
    main(root=Path(__file__).resolve().parents[1])
