# Data card

The data is **not committed**. This card records where it comes from and how it was checked. Phase 2 completes it.

## Sources

| Dataset | Rows | Features | Treatment | Outcomes | Use |
| --- | --- | --- | --- | --- | --- |
| Hillstrom / MineThatData e-mail | 64,000 | 8 (recency, history, channel, …) | 3 arms: men's email, women's email, no email | visit, conversion, spend | First pass, write-up |
| [Criteo Uplift v2.1](https://ailab.criteo.com/criteo-uplift-prediction-dataset/) | ~13.98 M | 12 anonymised (f0–f11) | ~85% treated / ~15% control; also exposure | visit (~4.7%), conversion (~0.29%) | Scale |

Both are published through scikit-uplift's data releases (`maks-sh/scikit-uplift-data` on GitHub).

## Recorded releases

| Dataset | File | Source | SHA-256 | First downloaded |
| --- | --- | --- | --- | --- |
| Hillstrom | `data/raw/hillstorm_no_indices.csv.gz` (the publisher's spelling) | [`scikit-uplift-data`](https://github.com/maks-sh/scikit-uplift-data/releases/tag/hillstrom-v1), release `hillstrom-v1` (the file scikit-uplift 0.7.1 fetches) | `bab6578f60db5d792f1c2372c502f029152a5249cf5ea84390f3b7f885d7234f` | 18 December 2026 |

`make data` downloads the file once and refuses to go on if its SHA-256 differs from this one; a file that fails is deleted (D15, D19). Columns:
`recency`, `history_segment`, `history`, `mens`, `womens`, `zip_code`, `newbie`, `channel`, `segment` (the arm),
`visit`, `conversion`, `spend`. The loader renames `segment` to `arm` and adds `emailed`.

## To be completed in Phase 2

- Criteo's release and checksum
- Randomisation check: a propensity model's ROC-AUC (expected about 0.5)
- Treatment balance and outcome rates by arm
- Licence and terms of use
