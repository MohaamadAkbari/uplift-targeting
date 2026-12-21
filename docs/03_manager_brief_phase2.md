# P02 Uplift Targeting — Status review and Phase 2 brief (pull request 4)

*21 December 2026. Manager. Reviewed: `main` at `f733ea3`, on a clean clone (Python 3.13). Lint passes, 80 unit tests
and the slow real-data test pass, `make data` verifies, and `reports/preliminary_check.md` rebuilds byte-identical. CI
on `f733ea3` is green. I dry-ran the Phase 2 checks on the features, the arms and the pooled spend column only; no
outcome was examined by feature (D26) and no uplift or response model was fitted. Next decision after this brief: D68.*

## Verdict

**Phase 1 is closed, and Phase 2 can start now.** Pull request 3 is merged, and ADR 0003's SHA-256 matches
`configs/protocol_freeze.yaml`.

**Follow this brief where it differs from the [completion plan](01c_manager_completion_plan.md).** The dry run found
two of the plan's Phase 2 checks would not have worked: the capped-spend check changes nothing (H1), and the
randomisation thresholds miss a real fault (H2).

## Amendments after step 1 (21 December 2026)

Step 1 is accepted (`05498c7`, plus the D67 wording). Testing this brief before step 2 found two mistakes of mine:

- **The order was wrong (D66).** The balance checks in step 2 need the 11-column matrix from step 5. **Do step 5 first,
  then steps 2, 3, 4 and 6.**
- **The planted-fault test was too weak (D66).** Deleting rows from one arm also changes the arm sizes. On the real
  file, H2's kind of fault fails the arm-size test at p ≈ 10⁻⁹, so a gate test would pass even with a broken balance
  test. The Tests section below now plants one fault per test.

CI runs only on pull requests and on `main`, so nothing on this branch has been checked by CI yet. Open the pull
request now, as a draft.

## Where the project stands

| Phase | Status |
| --- | --- |
| 0 · Problem | ✅ Closed (D32) |
| 1 · Formulation and frozen protocol | ✅ Closed by this review (D59) |
| **2 · Data checks** | **Starts now: steps 1–4 below** |
| 3 · Pipeline | Same pull request: steps 5–6 below |
| 4–10 | Not started. No learner exists, and nothing has been judged |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| H1 | **High** | **The planned capped-spend sensitivity does nothing.** The 99th percentile of buyer spend is $499.00, which is also the maximum (12 buyers sit exactly there). Capping there changes no customer, so Phase 6 would have reported a "robustness check" that could not fail | Cap at the **95th percentile of buyer spend, $362.20**: 28 buyers are capped and 3.6% of spend is removed (D61) |
| H2 | **High** | **The planned randomisation thresholds are too loose.** I deleted 10% of the new customers from the no-email arm (1,048 rows). The propensity AUC was 0.514 and the largest standardised difference 0.052, so the plan's limits (0.55 and 0.1) pass it. A joint balance test gives p = 0.000003 | The joint test is the gate. AUC is read against a permutation null (D60) |
| H3 | Medium | **The planned leak test names the wrong columns.** It bans `segment`, but the loader renames `segment` to `arm` and adds `emailed`. The treatment could enter the features and the test would still pass | Ban `arm` and `emailed` too, and add a behavioural test (D63) |
| H4 | Medium | **The plan one-hot encodes `history_segment`,** which D39 later dropped | Seven features, 11 columns (D63) |
| H5 | Medium | **Inner folds can easily carry the wrong row numbers.** `StratifiedKFold.split` on a training subset returns positions *within the subset*. The leak guard compares file row numbers, so unmapped positions would raise false alarms or hide real leaks | `inner_folds` returns file row numbers, with a test (step 6) |
| H6 | Low | **ADR 0003 still says "Status: Proposed".** Correcting that line would change its SHA-256 and break the freeze | **Don't edit ADR 0003, not even a typo.** D59 records that it is accepted and frozen. A new unit test checks the real file |
| H7 | Low | **My pull request 3 review missed a bug that CI caught** (run 8): bootstrap results changed in the last digit with the batch size. `32ad9b8` fixed it after the review | Checked now: batch sizes 7 and 50 give identical intervals. Accepted. From now on a review waits for green CI |
| H8 | Low | **Dependabot's #1 has had one CI run, on its old base,** so it was never recreated (D30) | Make its version bumps in pull request 4 (D65) |

**H1 also corrects risk R3.** Spend here is rare, not heavy-tailed: it stops at $499, and the top 1% of buyers hold
4.5% of it. The noise comes from having only 578 buyers. Update L3's wording once your report confirms this.

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D59 | **Phase 1 is closed; ADR 0003 is accepted and frozen** at SHA-256 `68912db1…`. Its text is never edited, the Status line included | Accepted |
| D60 | **The randomisation gate is three tests, each needing p ≥ 0.01:** arm sizes against equal thirds (chi-squared), and a joint F-test of the features for (a) emailed vs none and (b) men's vs women's email. AUC (with a 200-permutation null) and standardised differences are reported beside it; AUC > 0.55 or a difference > 0.1 also stops the project | Accepted. Set *after* I saw that the data passes; the reason is H2's planted fault |
| D61 | **The capped-spend sensitivity caps spend at $362.20,** the 95th percentile of all 578 buyers. The scores and policies don't change; only Γ is rebuilt on capped profit, with μ̂ refitted on it under ADR 0003 §5. It covers gates 1 and 1b at the main settings. It is reported only and can't change the result line | Accepted; recorded as ADR 0004 |
| D62 | **The propensity check uses scikit-learn's `HistGradientBoostingClassifier`,** not LightGBM. CI doesn't install LightGBM, and this is a diagnostic, not a candidate. LightGBM arrives in pull request 5 | Accepted |
| D63 | **The feature matrix is an allow-list of seven features in 11 fixed columns.** Categories are written in the code, not learned from the data; an unknown category raises an error | Accepted |
| D64 | **The SHA-256 of each seed's outer folds is committed in `configs/folds.yaml`.** The judge rebuilds the folds from the seed and refuses on any mismatch (review 02c, F4) | Accepted |
| D65 | **Dependabot #1's version bumps are made in pull request 4,** and #1 is then closed (replaces D30) | Accepted |

## Instructions: owner (5 minutes)

This brief and the decision-log entries are already in your repo folder, uncommitted.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git fetch --prune
git switch -c feature/phase2-data
git add docs/03_manager_brief_phase2.md docs/decision_log.md
git commit -m "Phase 1 closed; Phase 2 manager brief (D59-D65)"
git push -u origin feature/phase2-data
git branch -d feature/phase0-problem      # stale local branch, already merged
```

Nothing here needs your decision before work starts. You approve ADR 0004 (D61) on the pull request.

## Instructions: engineer

**The rule for the whole phase:** no table, plot, test or notebook may show an outcome (`visit`, `conversion`, `spend`,
profit) broken down by a feature. Ordinary EDA does exactly this, and here it would steer the models before they are
judged (D26, L5). Enforce it in the code: balance functions receive features and arm only; the spend function receives
spend and arm only.

### Phase 2: data checks

**Step 1 · ADR 0004 first.** Half a page: D61's rule, why the 99th percentile fails, and what had been seen (the pooled
spend distribution; no model, no outcome by feature). Commit it before any other code.

**Step 2 · `src/uplift_targeting/data/checks.py`**

1. `check_contract(df)` raises an error unless all of these hold: 64,000 rows; no missing values; `recency` 1–12; the
   flags are 0/1; `mens` or `womens` is 1; only known categories; `spend > 0` exactly when `conversion = 1`;
   `conversion = 1` only when `visit = 1`.
2. `arm_sizes(arm)`: the chi-squared test against equal thirds.
3. `balance(X, arm)`: standardised differences for four contrasts (any vs none, men's vs none, women's vs none, men's
   vs women's), and the two joint F-tests in D60. Drop one level per category for the F-tests, or the matrix is
   singular.
4. `propensity_auc(X, emailed)`: the mean AUC over 5 folds (seed 0) with `max_iter=100, max_leaf_nodes=7,
   min_samples_leaf=200, learning_rate=0.05, early_stopping=False, random_state=0`, plus 200 permutations of `emailed`.
   The permutations took me about 4 minutes on two cores.
5. `spend_profile(spend, arm)`: buyers, median, 90th/95th/99th percentiles, maximum, the top 1% of buyers' share of
   spend, and the cap's effect. If you split buyers by arm, label it descriptive: buyers in different arms are not
   comparable groups.
6. `duplicates(X)`: customers who share an identical feature row.

**Step 3 · `make eda`** writes `reports/data_checks.md` through `scripts/data_checks.py`. The first line is the
randomisation verdict. Round so the file is byte-identical across machines (AUC to 3 decimals). Link to
`preliminary_check.md` for outcome rates by arm; don't repeat them.

**Step 4 · `data/README.md`.** Add each column's meaning, type and values; the 2008 campaign context; Hillstrom's terms
of use; and the duplicates note below. Criteo's release and checksum move to pull request 6, when it is downloaded.

*Duplicates:* the file has no customer ID, and 8,211 customers share a feature row with someone else. Of those, 7,947
are the customers at the minimum `history` of $29.99, so this looks like coincidence, not copied rows. **Keep every
row**: the protocol is frozen on all 64,000.

**Your report should reproduce these numbers.** If one differs beyond rounding, stop and tell me before continuing.

| Check | Expected |
| --- | --- |
| Arm sizes | 21,306 / 21,307 / 21,387, p = 0.904 |
| Joint test, any email vs none | F = 0.516, p = 0.864 |
| Joint test, men's vs women's | F = 0.716, p = 0.695 |
| Largest standardised difference | 0.009 (any vs none); 0.017 (men's vs women's) |
| Propensity AUC, any vs none | 0.501; permutation null 0.494–0.506 (95%) |
| Buyer spend | Median $80.80; 95th percentile $362.20; 99th percentile and maximum $499.00 |
| Cap at $362.20 | 28 buyers capped, 3.6% of spend removed |

### Phase 3: pipeline (same pull request)

**Step 5 · `features/build.py`.** `build_features(df)` returns 11 columns in a fixed order: `recency`, `history`,
`mens`, `womens`, `newbie`, three for `zip_code` (keep the publisher's "Surburban") and three for `channel`.

**Step 6 · `data/folds.py`**

- `outer_folds(df, seed)` and `inner_folds(df, folds, k, seed)`, exactly as in ADR 0003 §2 and §3. Inner folds return
  **file row numbers**: `train_rows[positions]`, never `positions` (H5).
- `make folds` writes `outputs/folds_seed{0–4}.parquet`. `configs/folds.yaml` holds the SHA-256 of each seed's fold
  numbers (an `int8` array in file order). I got the same values with scikit-learn 1.5.2 on Python 3.10 and 1.10.0 on
  Python 3.13:

| Seed | SHA-256 |
| --- | --- |
| 0 | `98d52e49af64e1d00dc421e15b3b6b5bd5c9c4bafd9c6f147dbcfba90e66ae2b` |
| 1 | `309e43cd24e5e4ac3b58e6c440a98d24f2e9202ff365b4d1752963c694add472` |
| 2 | `c27886aa65700f68896fec0809315b2e55593a6173303ee2ad47b06350be7e62` |
| 3 | `a85695866532c06df7943eb28334ba555614b8fef7eebdf04494f673765a26b7` |
| 4 | `1c80fe888995eec630d6f139f8bab692e85232478b97a774ac25124fb7929c7d` |

- Add the fold check to `preflight` in `judge_guard.py` (D64): rebuild from the seed, compare, refuse on a mismatch.

### Tests

Unit tests use synthetic data, so CI runs them without the download:

- **Planted faults, one per test (D66),** on 64,000 synthetic rows with a fixed seed. Each fault must fail its own test
  and leave the other two at p ≥ 0.01; the clean version must pass all three:
  - *arm sizes:* delete 1,000 random rows from one arm;
  - *emailed vs none:* swap 500 new customers in the no-email arm with 500 existing customers, half from each email
    arm, so the sizes don't change;
  - *men's vs women's:* the same swap between the two email arms.
- Each contract rule rejects a frame that breaks it.
- `arm`, `emailed`, `segment`, `visit`, `conversion` and `spend` never appear in the feature matrix.
- **Behavioural leak test:** scrambling the arm and every outcome leaves the feature matrix byte-identical.
- A frame with only one category still gives all 11 columns; an unknown category raises an error.
- Folds are stratified, don't overlap and repeat exactly. Inner rows never include the outer held-out fold.
- A fold file with one changed row is refused by `preflight`.
- `check_freeze` passes on the repository's real ADR 0003 (H6).

Mark the tests on the real file `slow`: the table above and the five fold hashes.

### Finish the pull request

1. Bump the two GitHub Actions as in Dependabot's #1 (D65).
2. Log any new decision from D68. Update L3 (see H1) and add a limitation for the missing customer ID.
3. README: Phases 2 and 3 to ✅, the status line and badge, and `make eda` / `make folds` under Getting started.
4. Run `make check`, then `python -m pytest -m slow`. Push, and open the pull request **"Phases 2-3: data checks,
   features and folds"**.
5. When CI is green on both Python versions, ask for the review.

**Budget: 4 hours** (D33). If it runs over, cut the duplicates table and the report's formatting first. Never cut the
planted-fault test, the leak tests or the fold hashes.

## Stop and ask me if

- any randomisation test has p < 0.01, AUC is above 0.55 or a standardised difference is above 0.1;
- a number in the expected-values table doesn't reproduce, or a fold hash differs;
- something seems to need a change to ADR 0003.

## Phase 2 is done when

- [ ] ADR 0004 is committed before the code, and approved by the owner on the pull request
- [ ] `make eda` rebuilds `reports/data_checks.md`, and its first line gives the randomisation verdict
- [ ] Each planted fault fails its own test, and the real data passes all three
- [ ] `data/README.md` has no "To be completed" section
- [ ] No outcome appears by feature anywhere in the pull request

**Phase 3 is done when**, in addition, the leak tests pass, all five fold hashes match, and `preflight` rebuilds the
folds. Then comes pull request 5, the baselines.
