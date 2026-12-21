# Data card

The data is **not committed**. This card says where it comes from, what each column means and how it was checked.
Every number about its quality comes from [`reports/data_checks.md`](../reports/data_checks.md) (`make eda`).

## Sources

| Dataset | Rows | Features | Treatment | Outcomes | Use |
| --- | --- | --- | --- | --- | --- |
| [Hillstrom / MineThatData e-mail](https://blog.minethatdata.com/2008/03/minethatdata-e-mail-analytics-and-data.html) | 64,000 | 8 columns, 7 used | 3 arms: men's email, women's email, no email | visit, conversion, spend | The full system |
| [Criteo Uplift v2.1](https://ailab.criteo.com/criteo-uplift-prediction-dataset/) | ~13.98 M | 12 anonymised (f0–f11) | ~85% treated / ~15% control; also exposure | visit (~4.7%), conversion (~0.29%) | A scale test only (D10, D37) |

Both are published through scikit-uplift's data releases
([`maks-sh/scikit-uplift-data`](https://github.com/maks-sh/scikit-uplift-data)).

## Recorded releases

| Dataset | File | Source | SHA-256 | First downloaded |
| --- | --- | --- | --- | --- |
| Hillstrom | `data/raw/hillstorm_no_indices.csv.gz` (the publisher's spelling) | [`scikit-uplift-data`](https://github.com/maks-sh/scikit-uplift-data/releases/tag/hillstrom-v1), release `hillstrom-v1` (the file scikit-uplift 0.7.1 fetches) | `bab6578f60db5d792f1c2372c502f029152a5249cf5ea84390f3b7f885d7234f` | 18 December 2026 |
| Criteo | Recorded in pull request 6, when it is first downloaded | | | |

`make data` downloads the Hillstrom file once and refuses to go on if its SHA-256 differs from this one; a file that
fails is deleted (D15, D19).

## Hillstrom: the campaign

Kevin Hillstrom published this file on his MineThatData blog in March 2008, as a public analytics challenge. It covers
64,000 customers of a retailer who had bought within the previous twelve months. They were split at random into
three equal groups: an email featuring men's merchandise, an email featuring women's merchandise, or no email. Their
activity was recorded for the two weeks after the send.

The publisher doesn't describe how the random split was made. [`make eda`](../reports/data_checks.md) finds no sign
that it failed.

**The emails carried no discount.** The 10% discount in this project is our own assumption (D03, L6).

## Hillstrom: the columns

One row is one customer. No value is missing, and there is **no customer ID**.

| Column | Meaning | Type | Values in the file | Role |
| --- | --- | --- | --- | --- |
| `recency` | Months since the last purchase | integer | 1–12 | Feature |
| `history` | Spend in the past year, USD | decimal | 29.99–3,345.93 | Feature |
| `history_segment` | `history` in seven bands | text | `1) $0 - $100` … `7) $1,000 +` | Not used: it duplicates `history` (D39) |
| `mens` | Bought men's merchandise in the past year | 0/1 | 0, 1 | Feature. **Not the men's email** |
| `womens` | Bought women's merchandise in the past year | 0/1 | 0, 1 | Feature. **Not the women's email** |
| `zip_code` | Type of area | text | `Rural`, `Surburban` (the file's spelling), `Urban` | Feature |
| `newbie` | New customer in the past twelve months | 0/1 | 0, 1 | Feature |
| `channel` | Channels bought through in the past year | text | `Phone`, `Web`, `Multichannel` | Feature |
| `segment` | The email received | text | `No E-Mail`, `Mens E-Mail`, `Womens E-Mail` | Treatment |
| `visit` | Visited the website within two weeks | 0/1 | 0, 1 | Outcome |
| `conversion` | Bought within two weeks | 0/1 | 0, 1 | Outcome |
| `spend` | Spend within two weeks, USD | decimal | 0, or 29.99–499.00 | Outcome |

The loader renames `segment` to `arm` and adds `emailed` (true for either email). Models see the seven features as 11
fixed columns, built by name in `features/build.py`; the treatment and the outcomes can't enter (D63).

## Hillstrom: what to know before using it

- **The data rules are code.** `check_contract` in `data/checks.py` stops the run if any rule breaks. For example, spend
  must be above 0 exactly when `conversion` is 1, and every buyer must have visited.
- **The random split holds up.** All four randomisation tests pass (D60, D69).
- **Buyers are rare:** 578 of 64,000 (0.90%). The largest spend is $499.00, shared by 12 buyers. The noise comes from
  having few buyers, not from a few huge orders.
- **Identical rows are kept.** 8,211 customers share all seven features with someone else. Of those, 7,947 are at the
  minimum `history` of $29.99, so this looks like coincidence, not copied rows. Without a customer ID, it can't be
  proved.
- **Don't explore outcomes by feature.** There is no untouched test set, so a plot of purchases by feature would steer
  the models before they are judged (L5). The one exception is the segment table in the Phase 0
  [preliminary check](../reports/preliminary_check.md): it is descriptive only and informs no choice (D26). Outcome
  rates by arm are in the same report.

## Terms of use

- **Hillstrom:** the publisher's post states no licence or terms. It offers the file to readers to analyse for the
  2008 challenge. The hosting repository says each dataset keeps its provider's terms. This project uses the file for
  research and learning and doesn't redistribute it. Ask the publisher before any other use.
- **Criteo:** [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): credit the authors,
  non-commercial use only, and share adaptations under the same licence.
