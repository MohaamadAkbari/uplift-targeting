# Data card

The data is **not committed**. This card records where it comes from and how it was checked. Phase 2 completes it.

## Sources

| Dataset | Rows | Features | Treatment | Outcomes | Use |
| --- | --- | --- | --- | --- | --- |
| Hillstrom / MineThatData e-mail | 64,000 | 8 (recency, history, channel, …) | 3 arms: men's email, women's email, no email | visit, conversion, spend | First pass, write-up |
| [Criteo Uplift v2.1](https://ailab.criteo.com/criteo-uplift-prediction-dataset/) | ~13.98 M | 12 anonymised (f0–f11) | ~85% treated / ~15% control; also exposure | visit (~4.7%), conversion (~0.29%) | Scale |

Both load through `scikit-uplift` (`sklift.datasets.fetch_hillstrom`, `sklift.datasets.fetch_criteo`).

## To be completed in Phase 2

- Download date, release and checksum of each file
- Randomisation check: a propensity model's ROC-AUC (expected about 0.5)
- Treatment balance and outcome rates by arm
- Licence and terms of use
