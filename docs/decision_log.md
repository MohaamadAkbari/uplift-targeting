# Decision log

Every decision that shapes the system: what was decided, why, and what else was considered. Larger decisions also
have an architecture decision record in `docs/decisions/`. Other documents cite decisions by ID (D01…).

**Status values**

| Status | Meaning |
| --- | --- |
| Accepted | Agreed by the business owner and in use |
| Provisional | In use; to be re-confirmed before the final evaluation |
| Proposed | Waiting for sign-off |
| Deferred | Decided later, at the point stated |
| Assumption | A stated value with no real figure behind it; tested by sensitivity analysis, not trusted |

## A. Business problem (Phase 0)

Owner decisions taken on 18 December 2026 (two rounds of questions, then a re-decision of D04 and D09 after the
manager's data check). Record: [`docs/00_phase0_manager_brief.md`](00_phase0_manager_brief.md).

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D01 | **The business:** a mid-size online apparel retailer emails its existing customers about a two-week offer | Matches the Hillstrom data exactly (an e-commerce retailer, past purchasers, a randomised email test), so every number has a real story | An ad platform (fits Criteo); a subscription business (fits neither dataset) | Accepted |
| D02 | **The decision:** for each customer and campaign, send the men's email, the women's email, or nothing. The main analysis is *any email vs none*; Phase 7 chooses the email per customer (multi-treatment) | Hillstrom has two emails; choosing the message per customer is real extra value | One email only; pool both emails into one treatment | Accepted |
| D03 | **Economics:** margin 30% of spend; email cost $0.10 per contact; emailed customers get a 10% discount on what they buy, so their margin is 20% of spend. All amounts in USD per customer over the two-week window | Uses Hillstrom's `spend` column, so profit is measured, not assumed per conversion. Values are illustrative | A flat $25 per conversion and $0.50 per contact; owner-supplied values | Assumption |
| D04 | **The 10% discount stays as the main case; a no-discount case is reported beside it** (re-confirmed after the data check) | With the discount, emailing everyone doesn't pay (−$0.046 per customer [−$0.108, +$0.009]; women's −$0.080, a clear loss; D21), so targeting is essential. That is the uplift story | No discount (emailing everyone pays); a 5% discount | Accepted |
| D05 | **Objective: incremental profit.** Incremental conversions and visits are reported beside it | Profit is what the business keeps; it charges sure things for the discount they didn't need | Conversions (ignores basket size and discount); visits (furthest from money) | Accepted |
| D06 | **Budget: at most 30% of eligible customers per campaign.** A cap, not a quota. Sensitivity at 10%, 20% and 50% | Tight enough that ranking matters | 10%, 50%, no fixed budget | Accepted |
| D07 | **Guardrail: never email a customer whose expected incremental profit is negative**, even if budget is left | Under D03 an email to a sure thing costs about $11.74 | Spend the whole budget regardless | Accepted |
| D08 | **Baselines:** random targeting; email everyone (each email); a response model that emails the customers most likely to buy | The response model is the common mistake that uplift must beat | Random only | Accepted |
| D09 | **Success target:** at the 30% budget, the uplift policy earns more incremental profit than the response-model policy, with a 95% bootstrap interval above zero. It must also beat random and email-everyone. Judged on **5-fold cross-fitted, out-of-fold scores for all 64,000 customers**; incremental conversions are a secondary gate. A failure is reported, not hidden (re-decided after the data check) | Only ~1% of customers buy; a 30% held-out test would hold only about 37 buyers in the no-email arm (corrected from 36, D17), too few for a profit interval. Cross-fitting uses every buyer once for judging. Phase 1 writes the protocol so no score both chooses and judges a model | A 30% held-out test (likely to fail from noise alone); conversions as the primary gate; no target | Accepted |
| D10 | **Datasets:** the full system is built on Hillstrom. Criteo v2.1 is a scale test in Phases 5–6 for the best learners only, judged on incremental conversions (it has no spend column, so profit is not defined there) | Hillstrom is readable and carries spend; Criteo shows the method scales to 14 M rows | Criteo first; Hillstrom only | Accepted; the Criteo test was cut by D101 |
| D11 | **A permanent random control group of 10% in production.** The budget in D06 applies to the remaining 90%. Phase 10 checks the size with a power calculation | Campaigns are small; at 5% too few control buyers to measure lift | 5%; decide in Phase 10 | Accepted |
| D12 | **Deployment: local Docker; no cloud** | No cloud cost; the deployment pattern is shown without it | One short AWS session, as in P01 | Accepted |
| D13 | **Outcome window: the two weeks after the email**, as recorded. Profit is two-week profit; unsubscribes and long-term effects are not observed | That is what the data measures | Modelling lifetime value (no data for it) | Accepted |
| D14 | **Out of scope:** email content and design, send times, other channels, lifetime value, fairness auditing (Hillstrom has no protected attributes) | One decision per system | — | Accepted |
| D15 | **Data version:** Hillstrom through `scikit-uplift` 0.7.1, file `hillstorm_no_indices.csv.gz`, SHA-256 `bab6578f60db5d792f1c2372c502f029152a5249cf5ea84390f3b7f885d7234f`, 64,000 rows | A fixed, checkable release | — | Accepted |
| D16 | **Arithmetic in Phase 0 reports:** a buyer's average basket is $116.36 (mean spend of the 578 customers who bought, 0.90% of 64,000) and is used only to price the four customer types | Makes the value matrix concrete | — | Accepted; reproduced by `make preliminary` (D17) |

## B. Phase 0 engineering

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D17 | **`make preliminary` reproduces the manager brief.** Every point estimate matches; every interval is within ±$0.01 (a different random stream). One correction: the no-email arm has 122 buyers, so a 30% held-out test keeps about **37**, not 36 (brief and D09 corrected) | The brief's numbers came from a one-off run; a script makes them checkable | — | Accepted |
| D18 | **Bootstrap intervals use one random stream per group**, spawned from the seed, so an interval depends on the seed only, not on how the resamples are batched | A unit test caught the first version changing with the batch size | One shared stream | Accepted |
| D19 | **`make data` downloads Hillstrom straight from the scikit-uplift data release** (`maks-sh/scikit-uplift-data`, release `hillstrom-v1`) with the standard library, and checks the SHA-256 in D15 before the file is used. A file that fails the check is deleted. scikit-uplift is not needed for the data | On Python 3.10 pip installs scikit-uplift 0.5.1 (0.7.1 needs 3.11+), whose S3 link returns 403 Forbidden; the clean-checkout test caught it | Require scikit-uplift (breaks on 3.10); commit the file (Criteo can't be redistributed, and data stays out of git) | Accepted |

## C. Phase 0 review ([`docs/01a_manager_review_phase0.md`](01a_manager_review_phase0.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D20 | **Phase 0 is accepted once F1–F3 (and F7) are fixed and the owner confirms D03–D09** on pull request #2 | The engineering passed review; the headline finding and three smaller items did not | Merge as it stood | Accepted |
| D21 | **The headline finding is "emailing everyone doesn't pay", not "loses money".** The email lifts conversions by +0.50 points [+0.35, +0.64], but emailing everyone changes profit by −$0.046 per customer [−$0.108, +$0.009]: no evidence of a gain, and a clear loss only for the women's email (−$0.080 [−$0.143, −$0.021]). Without the discount it earns +$0.079 [+$0.007, +$0.144]. Reworded in the README, the problem brief, ADR 0001, ADR 0002, the manager brief and D04 | The pooled and men's intervals include zero, so "loses money" overstated the evidence | Keep the original wording | Accepted |
| D22 | **`reports/preliminary_check.md` leads its uplift table with *Any email* (both emails pooled) and adds conversion uplift in points** | D02 makes any email vs none the main comparison | Per-email rows only | Accepted |
| D23 | **`make data` deletes the partial download on any failure**, network errors and interruptions included; tested with a `file://` URL that doesn't exist | D19 promised it, but only a bad checksum was covered | — | Accepted |
| D24 | **Dependabot's pull request #1 is rebased and merged after Phase 0**, once CI is green. Its failure came from its base (`5a93c43`, missing the `models` package), not from its change | The action updates themselves are wanted | Close it | Accepted |
| D25 | **The report reproduces on the owner's Mac:** deleted, rebuilt from a fresh download (SHA-256 verified) and byte-identical on macOS with Python 3.14 (18 Dec 22:34). The first attempt failed to download (D27) and printed a false "identical", because the check compared a report that was never rebuilt; the check now deletes the report first | Shows the result doesn't depend on the engineer's machine | — | Accepted |
| D26 | **The Phase 0 segment table is descriptive only** and informs no feature, model or protocol choice (added to L5) | Outcomes on all the data have been seen, and there is no untouched test set | — | Accepted |
| D27 | **The download's SSL context trusts the system's roots plus `certifi`'s** (`certifi` is now a dependency) | Python from python.org on macOS has no trusted roots, so `make data` failed there; adding certifi's roots, not replacing the system's, keeps proxies with their own root working | Ask every reader to run `Install Certificates.command`; replace the system roots with certifi's (breaks behind such proxies) | Accepted |

## D. Phase 0 closing review ([`docs/01b_phase0_closing_review.md`](01b_phase0_closing_review.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D28 | **Phase 0's engineering is accepted:** F1–F3 and F5–F8 are resolved and checked; CI is green on `d25923f` | Each fix was checked against its finding, and the pushed commit is the tested one | — | Accepted |
| D29 | **Pull request #2 is merged with a merge commit**, titled "Phase 0: problem brief, economics, preliminary check", with the problem brief as its description, once the owner confirms D03–D09 on it | The description is the merge record | Squash-merge (loses the review trail) | Accepted |
| D30 | **Dependabot's pull request #1 is recreated after #2 is merged, then merged when green** (replaces D24's rebase, which Dependabot ignored). If Dependabot doesn't respond within a day, close #1; the monthly run opens a fresh one | Its change (checkout and setup-python to v7; both tags exist) is sound; only its base is stale | Update the branch by hand (Dependabot then stops maintaining it) | Accepted |
| D31 | **Phase 0 closes when #2 and #1 are merged;** the Phase 1 brief follows, starting with the cross-fitting protocol | — | — | Accepted |

## E. Phase 0 final check and completion plan ([`docs/01c_manager_completion_plan.md`](01c_manager_completion_plan.md))

The owner confirmed D33–D38 on 20 December 2026; D34–D36 are written into ADR 0003.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D32 | **Phase 0 is closed** with #2 merged at `9a640fe`. The default merge message is accepted; the pull request page carries the record (title and brief set after the merge). History is not rewritten | Rewriting `main` costs more than a default merge message | Force-push a corrected merge commit | Accepted |
| D33 | **The rest of the project is eight pull requests (Phase 1 to v1.0), about 34 hours.** One brief and one review each; a closing review only after a High finding. A phase 50% over its hours loses its stretch items first | P02 is planned at 35–45 h; P01's review cadence would overrun it | One review round per step, as in P01 | Accepted (owner, 20 Dec 2026) |
| D34 | **The policy value is estimated with AIPW, using the known randomisation propensities; IPW is reported beside it** | Both are unbiased under randomisation; AIPW has lower variance, and variance is the main risk (R1) | IPW only; a difference in means within the targeted group | Accepted (owner, 20 Dec 2026) |
| D35 | **D09 judges "any email vs none"; a policy's "email" sends one of the two emails at random, 50/50, as in the trial.** The per-customer choice of email (Phase 7) is judged separately | Settles ADR 0002 point 5; the pooled treatment is what the trial randomised | Judge the multi-treatment policy as the main result | Accepted (owner, 20 Dec 2026) |
| D36 | **The response-model baseline is P(conversion \| emailed)**, LightGBM fitted on emailed customers inside each training fold, emailing the top 30% with no guardrail; ranking by expected spend is a sensitivity | It is the common "email the likeliest buyers" practice | A model on all customers with T as a feature | Accepted (owner, 20 Dec 2026) |
| D37 | **The Criteo scale test is limited to 3 hours:** a stratified 2-million-row sample, the two best learners, judged on conversions (D10) | Scale is a side result; the budget is tight | All 14 M rows; drop Criteo | Accepted; the Criteo test was cut by D101 |
| D38 | **Production monitoring reads incremental conversions per campaign, and incremental profit pooled across campaigns** | A 10% control on a 64,000-customer campaign detects about $0.14 of profit lift per customer at 80% power, above every effect seen; it detects about 0.34 points of conversion lift (G5) | Read profit per campaign | Accepted (owner, 20 Dec 2026) |

## F. Phase 1 formulation ([`docs/02_ml_formulation.md`](02_ml_formulation.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D39 | **`history_segment` is not a feature** | It is `history` in seven bins (every bin's range sits inside its label), so it duplicates `history` | Keep both; keep only the bins | Accepted (review 02a; owner, 20 Dec 2026) |
| D40 | **Policy-value estimators use the observed arm shares as known propensities** (0.6671 for any email; each arm's share per email), not estimated ones | It is the design; IPW for "email everyone" then equals the difference in means exactly | Design values (⅔, ⅓); a fitted propensity model | Accepted (review 02a; owner, 20 Dec 2026) |
| D41 | **The discount sensitivity refits each learner on Y_profit built at 0%**; the 10% scores are not rescaled | τ at 0% is τ at 10% plus 0.10·E[spend(1) \| x], which needs a separate spend model to rescale; a refit keeps one learner per outcome | Model spend per arm and derive τ for any discount | Accepted (review 02a; owner, 20 Dec 2026) |
| D42 | **All 64,000 customers are eligible; the budget is a share of them** | All are past-year buyers who were mailed or held out; the data has no other eligibility rule | Exclude low-history customers | Accepted (review 02a; owner, 20 Dec 2026) |

## G. Phase 1 step 1 review ([`docs/02a_manager_review_phase1_step1.md`](02a_manager_review_phase1_step1.md))

D39–D42 are accepted by this review. The owner confirmed D44 on 20 December 2026.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D43 | **The 0% discount sensitivity refits the configurations selected at 10%, fold by fold** (the AIPW outcome models included), with no reselection | Shows the same system without the discount; reselecting doubles the costliest step and mixes a change of economics with a change of model | Rerun nested selection at 0% | Accepted |
| D44 | **The D09 verdict needs only the response-model comparison's 95% interval above zero.** Against random and email-everyone, the uplift policy needs a higher point estimate; their paired intervals are reported | Fixes before any result what "must also beat" means; one interval gate keeps the verdict from failing on extra tests | An interval above zero for every comparison | Accepted (owner, 20 Dec 2026) |

## H. Phase 1 step 2: evaluation protocol ([ADR 0003](decisions/0003-evaluation-protocol.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D45 | **Nested selection uses the one-standard-error rule** on the mean inner Qini coefficient on profit (3 inner folds), choosing the simplest candidate within one standard error of the best, in a fixed order (S, T, transformed outcome, class transformation, X, DR, causal forest; grid rows in order) | About 30 control buyers per validation fold: differences below the noise should go to the model with less room to overfit | The best mean; an inner policy value at 30% | Amended by D53 |
| D46 | **The response model is selected by inner log-loss on emailed customers**, with the same grid and the same one-standard-error rule | It predicts purchases, so a purchase-prediction criterion fits; selection stays inside the training folds (ADR 0002 point 2) | Select it by profit Qini (it would become an uplift model) | Accepted |
| D47 | **Budgets and rankings are applied within each outer fold** (top ⌊b·n_k⌋ of fold k); ties broken by a fixed random permutation | Five fold models can put τ̂ on different scales; pooling them would rank one model against another | Rank all 64,000 out-of-fold scores together | Accepted |
| D48 | **The conversion gate judges the same policies as the profit gate** (ranked by τ̂ on profit), on Y_conv | D09's second gate asks whether the profit policy also wins on purchases, not whether a separate conversion model would | A separately selected conversion policy | Accepted |
| D49 | **The learner grids are fixed in ADR 0003** (six shared LightGBM rows; a six-row causal forest grid), not written in PR 6 | PR 5's baseline numbers are seen before PR 6; grids fixed now can't be steered by them | Grids written in PR 6 before it runs | Accepted |
| D50 | **The AIPW outcome models use one fixed LightGBM configuration (grid row G3), fitted per arm, not tuned** | A poor μ̂ adds variance, not bias, when e is known; tuning adds a loop for little gain; IPW beside AIPW shows what μ̂ contributes | Tune μ̂ by inner MSE | Accepted |
| D51 | **The judging run is frozen, run once and guarded:** it refuses on a dirty tree or a changed ADR 0003 (SHA-256 in `configs/protocol_freeze.yaml`), refuses a second run without a logged reason, and refuses if any selection or fitting index of fold k is in fold k's held-out set | There is no untouched test set (L5); these checks are the only protection, so they are code, not promises | A written promise not to rerun | Amended by D54 |

## I. Phase 1 step 2 review ([`docs/02b_manager_review_phase1_step2.md`](02b_manager_review_phase1_step2.md))

D46–D50 are accepted by this review. D45 and D51 are amended by D53 and D54, and ADR 0003 carries the amendments. The
owner confirmed D52 on 20 December 2026.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D52 | **The result line reports the share of customers emailed and ΔV̂(uplift) against emailing no one, with its paired interval.** Under 5% emailed, the verdict reads "PASS by abstention"; "targeting earns incremental profit" is claimed only if that interval is above zero | Emailing everyone doesn't pay and the response policy is likely negative, so a policy that emails almost no one can pass gate 1 by doing nothing | Gate 1 alone; require ΔV̂(uplift) > 0 with an interval for a pass | Accepted (owner, 20 Dec 2026) |
| D53 | **The one-standard-error rule compares each candidate with the best on paired per-fold differences** (amends D45) | All candidates share the same inner folds; an unpaired SE counts the shared fold-to-fold swing as noise and picks the simplest model almost always | Unpaired SE (D45 as written); the best mean | Accepted |
| D54 | **The committed `reports/evaluation.md` is the run-once marker;** a rerun needs `--rerun-reason`, written into the report (amends D51) | A marker in the ignored `outputs/` folder disappears on a fresh clone | The `.done` file in `outputs/` | Accepted |
| D55 | **The compute fallback has two fixed steps:** the causal forest grid cut to its first 3 rows; then, if still over 2 hours, `n_estimators=200` for seeds 1–4 only. Both are settled before seed 0's outer scores exist | One step may not be enough on a laptop; seed 0 must never change after its outer scores exist | Drop the forest from seeds 1–4 | Accepted |

## J. Pull request 3 review ([`docs/02c_manager_review_pr3.md`](02c_manager_review_pr3.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D56 | **Pull request 3 is accepted;** Phase 1 closes when it is merged with ADR 0003 frozen | The formulation, protocol, policy-value code and judging guard meet the plan; 80 tests pass on Python 3.10 and 3.13 | — | Accepted |
| D57 | **The paired bootstrap resamples the two treatment groups (emailed, not emailed) separately** (ADR 0003 §8 reworded before the freeze); Phase 7's per-email analysis resamples the three arms | Matches D35 and the code; "each arm" would have read as three arms | Resample the three arms in the main analysis | Accepted |
| D58 | **The freeze is recorded with `record_freeze` as the last commit of pull request 3,** after the owner approves ADR 0003 on the pull request; it writes `configs/protocol_freeze.yaml` | The guard needs a recorded SHA-256; recording it after approval ties the freeze to the approved text | A `make freeze` target (a command used once doesn't need one) | Accepted |

## K. Phase 2 brief ([`docs/03_manager_brief_phase2.md`](03_manager_brief_phase2.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D59 | **Phase 1 is closed** with #3 merged at `f733ea3`; **ADR 0003 is accepted and frozen** at SHA-256 `68912db1…`. Its text is never edited, so its Status line still says "Proposed" | Any edit changes the SHA-256 and breaks the freeze (D51) | Correct the line and freeze again | Accepted |
| D60 | **The randomisation gate is three tests, each needing p ≥ 0.01:** arm sizes against equal thirds, and a joint F-test of the features for emailed vs none and for men's vs women's email. AUC (with a 200-permutation null) and standardised differences are reported beside it; AUC > 0.55 or a difference > 0.1 also stops the project. Set after the manager's dry run showed that the data passes | The plan's limits alone miss a planted fault (10% of new customers deleted from the no-email arm: AUC 0.514, largest difference 0.052, joint p = 0.000003) | AUC ≤ 0.55 and differences < 0.1 only | Amended by D69 |
| D61 | **The capped-spend sensitivity caps spend at $362.20, the 95th percentile of all 578 buyers** (replaces the 99th). Scores and policies don't change; Γ is rebuilt on capped profit, with μ̂ refitted on it (ADR 0003 §5). Gates 1 and 1b at the main settings; reported only. Recorded as [ADR 0004](decisions/0004-capped-spend-sensitivity.md) | The 99th percentile is $499.00, the maximum, so that cap changes nothing; the 95th caps 28 buyers and removes 3.6% of spend. Chosen from the pooled spend distribution only | The 90th percentile (removes 10.5%); the 97.5th (1.1%); no cap | Accepted; the owner approves ADR 0004 on pull request 4 |
| D62 | **The propensity check uses scikit-learn's `HistGradientBoostingClassifier`,** not LightGBM | A diagnostic, not a candidate; CI doesn't install LightGBM, which arrives in pull request 5 | Install the `uplift` extra in CI now | Accepted |
| D63 | **The feature matrix is an allow-list of seven features in 11 fixed columns;** categories are written in the code, and an unknown one raises an error. Leak tests also cover `arm` and `emailed` | The loader renames `segment` to `arm` and adds `emailed`, so a test on `segment` alone misses the treatment; fixed categories give every fold and production the same columns | Learn the categories from each training fold | Accepted |
| D64 | **The SHA-256 of each seed's outer folds is committed in `configs/folds.yaml`;** the judge rebuilds the folds from the seed and refuses on a mismatch | The fold files sit in the ignored `outputs/` folder; the hashes match on scikit-learn 1.5.2 and 1.10.0 | Trust the saved file | Accepted |
| D65 | **Dependabot #1's version bumps are made in pull request 4,** and #1 is then closed (replaces D30) | It was never rebuilt on the new `main`; two changed lines don't need their own pull request | Keep asking Dependabot to recreate it | Accepted |

### After step 1 (amendments in the same brief)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D66 | **`features/build.py` is built before the data checks, and each randomisation test gets its own planted fault** (random deletion for arm sizes; swaps that keep the sizes equal for the two balance tests) | The balance checks need the feature matrix. One deletion fault also fails the arm-size test (p ≈ 10⁻⁹ on the real file), which would hide a broken balance test | One planted fault for the whole gate, as the brief first said | Accepted |
| D67 | **ADR 0004 is accepted for the owner's approval with two wording changes:** capped incremental profit can be higher or lower than the main result, not only lower; and the fixed conclusion covers gate 1b as well as gate 1 | Capping a buyer in the no-email arm raises incremental profit; gate 1b carries the "earns money" claim, so its reading must also be fixed in advance | Leave the wording as committed | Accepted |

## L. Pull request 4 review ([`docs/03a_manager_review_pr4.md`](03a_manager_review_pr4.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D68 | **The spend profile pools all arms;** the cap's effect by arm is never shown | It would hint at the capped result, which ADR 0004 keeps inside `make judge` | A descriptive split by arm, which the brief allowed | Accepted |
| D69 | **The randomisation gate has a fourth test: the AUC's permutation p-value must be ≥ 0.01** (amends D60), from the 200 shuffles already run. With no shuffles, the gate doesn't pass. Men's vs women's email gets the same test in pull request 8. Set after the manager saw that the data passes (p = 0.37) | The F-tests compare averages. A planted swap of 500 customers with extreme recency against 500 with middling recency passed all three tests (p = 0.54), with an AUC of 0.525 against a maximum of 0.511 in 200 shuffles | Lower the 0.55 limit; add squared and binned features to the F-test | Accepted |
| D70 | **Pull request 5 tightens the leak guard:** no empty role, and `refit` must be exactly the fold's allowed training rows | The guard accepts a log that records no rows, so forgetting to log looks honest | Trust the logs | Accepted |
| D71 | **The judge loads and verifies the data file itself** (D15) and builds its paths from the repository root, in pull request 7 | `preflight` takes the data frame on trust: a frame with every spend doubled passes the fold check | Hash the data frame | Accepted |

## M. Pull request 4 merge check ([`docs/03b_pr4_merge_check.md`](03b_pr4_merge_check.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D72 | **Pull request 4 is accepted; Phases 2 and 3 close when it is merged** | All five merge conditions of review 03a are met; the fixes were checked on a fresh clone on Python 3.10 and 3.13 | Another full review (D33 asks for one review per pull request) | Accepted |
| D73 | **The data checks report shows the shuffle test's p-value as "> 0.10" above 0.10, and exactly below it** | Its exact value moves between scikit-learn versions (0.368 on 1.10, 0.348 on 1.5), which would make the report differ by machine; below 0.10, where the verdict could turn, it is exact | Pin scikit-learn; show the value and accept the difference | Accepted |

## N. Phase 4 brief ([`docs/04_manager_brief_phase4.md`](04_manager_brief_phase4.md))

D76 and D77 were set before the manager's dry run of the baselines; the others after it. No uplift learner had been
fitted.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D74 | **LightGBM is a main dependency; every fit uses `n_jobs=1` and `force_row_wise=True`** | CI installs only the `dev` extra, so unit tests couldn't fit a model. The run settings keep results repeatable and leave ADR 0003's model settings alone | Install the `uplift` extra in CI | Accepted |
| D75 | **Every role in a selection log must equal its allowed rows exactly** (extends D70). Uplift logs: all training rows for all four roles. Response logs: the emailed training rows, except `mu_fit`, which is all training rows (the outer outcome models). Response logs are saved in `outputs/selection/response/` | An exact check on `refit` alone lets a nearly empty log pass. The response model uses no μ̂ for selection, so D70 as written would refuse an honest log. A shared folder would make the judge load both kinds | Exact check on `refit` only; allow an empty `mu_fit` | Accepted |
| D76 | **The one-standard-error rule uses the sample standard deviation (`ddof=1`);** for log-loss a candidate qualifies if its mean loss minus the best one's is at most sd/√3. Log-loss is averaged over each inner fold's emailed validation customers | ADR 0003 §3 leaves both open, and a wrong sign would pick the worst row | `ddof=0` (a smaller standard error from three folds) | Accepted |
| D77 | **The expected-spend sensitivity reuses the response model's grid row in each fold;** "email everyone" per email quotes the preliminary check | A sensitivity doesn't need its own selection loop; the per-email estimators belong to pull request 8 | Select it by squared error; build per-email AIPW now | Accepted |
| D78 | **AIPW stays the primary estimator** although it doesn't lower the variance here (standard deviation of Γ on profit: $7.27, against $7.26 for IPW) | The protocol is frozen and both estimators are unbiased; switching after seeing results is what the freeze prevents | Make IPW primary; tune the outcome models | Accepted |
| D79 | **The baseline results change nothing in the target, budgets, grids or protocol.** At 30%, the response policy is worth −$0.031 per customer [−0.076, +0.010]; gate 1 needs a difference of about $0.04 to pass if the two rankings are unrelated | The baselines were seen before the uplift learners, as ADR 0003 §10 allows, on the condition that they steer nothing (D49) | Judge at 20%, where the response model looks best | Accepted |
| D80 | **Reports say "loses", "beats" or "worse" only when the 95% interval excludes zero;** otherwise "no evidence of a difference", with the interval | Same reason as D21 | Describe point estimates | Accepted |
| D81 | **The leak guard also refuses a role it doesn't know, a row number that isn't a whole number, and a model ID shared by two folds.** Every fit is logged under one of the four roles; the expected-spend regressor's rows go under `refit`, combined with the response model's. Fixed before step 4 writes the first real log | Step 1's review: held-out rows logged under an extra role such as `spend_fit` were accepted without a check, 0.9 was read as row 0, and shared IDs hide swapped scores | Ignore extra roles; add a fifth role for the regressor (ADR 0003 names four) | Accepted |
| D82 | **`fit_outcome_models` sorts its rows, refuses non-finite outcomes in them, and refuses to predict on columns in another order.** The response model and the expected-spend regressor follow the same three rules | Step 3's review: the same customers in another order gave a different model (predictions moved by up to 0.07 standard deviations of the outcome on synthetic data), while the log looked identical because it is sorted; reordered columns gave wrong predictions without an error | Trust every caller to pass sorted rows and fixed columns | Accepted |
| D83 | **Step 4 tests the inner folds itself:** no customer is in both parts of an inner split, and one fold's inner log-losses are recomputed independently. The selection log also stores the row with the best mean beside the row chosen | The leak guard compares rows with the *outer* held-out fold only. A model scored on its own inner training rows would pass it, and would favour the most flexible grid row | Add inner splits to the guard's log format (ADR 0003 names four roles) | Accepted |
| D84 | **The response model's 20% result is never quoted as a finding.** With bootstrap seed 0, response minus email everyone is +$0.046 [+0.001, +0.092]; with seeds 1, 2 and 3 the interval includes zero | A result that depends on the bootstrap seed isn't evidence, and 20% is a sensitivity, not the main budget. The report keeps the row as computed | Remove the row; use more resamples (the protocol fixes 2,000) | Accepted |
| D85 | **Pull request 7 also shows gate 1's interval with bootstrap seeds 1–4,** beside the verdict. The verdict stays on seed 0 with 2,000 resamples (ADR 0003 §8). If any of the four falls on the other side of zero, the report calls the verdict borderline. Set before any uplift learner exists | D84 shows that a bound close to zero can cross it with the seed alone. A reader should see whether the verdict does | Change the verdict's rule (the protocol is frozen); say nothing | Accepted |

## O. Pull request 5 final review ([`docs/04a_manager_review_pr5.md`](04a_manager_review_pr5.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D86 | **Pull request 5 is accepted; Phase 4 closes when it is merged.** Carried to pull request 7: D71, D85 and D87 | Every condition in the Phase 4 brief is met; the owner confirms CI | — | Accepted |
| D87 | **The judge checks both sets of selection logs before computing anything:** the uplift logs, and the response logs with `eligible=emailed` and their own model IDs. Built in pull request 7 | Gate 1 compares two policies. `preflight` checks only one set of logs, so a leak in the response model would reach the verdict unchecked | Rely on `make baselines` having checked them | Accepted |

## P. Phase 5 brief ([`docs/05_manager_brief_phase5.md`](05_manager_brief_phase5.md))

All set before any uplift learner was fitted on real outcomes. The manager's trial runs used shuffled or invented ones.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D88 | **Phase 4 is closed** with #5 merged at `d93e1c8`. Pull request 6 uses `feature/phase5-models` | Every condition of review 04a is met; the owner confirms CI | — | Accepted |
| D89 | **EconML is pinned at 0.17.1 in the `uplift` extra,** replacing scikit-uplift; CI installs `.[dev,uplift]` | The forest's defaults are part of the result, so its version is fixed. EconML needs scikit-learn below 1.10; the fold hashes, unit tests, baselines and data checks don't change with it. Nothing imports scikit-uplift (D19) | A main dependency, as for LightGBM (D74), which would put EconML in the Phase 8 image whichever learner wins; skip the forest's tests in CI | Accepted |
| D90 | **Settings ADR 0003 leaves open.** DR-learner: two nested folds stratified by emailed × conversion, seeded with the outer seed. Causal forest: one G3 outcome model for both groups together, the known propensity, EconML's defaults otherwise, and grid rows F1–F6 with `min_samples_leaf` 400, 100, 20 and, within each, `max_samples` 0.2 then 0.45. The X-learner reuses the T-learner's models | The forest's method needs E[profit \| x] over everyone, while §5 describes one model per group. Fixing these now stops them from being chosen on results | Leave them to the engineer | Accepted |
| D91 | **Every fit runs on one thread; folds and inner splits run in parallel processes.** D55's 2 hours is the waiting time on the owner's Mac, run that way | On two threads, two identical forest runs differed in the last digit; on one thread they were identical. On one core, five seeds would take about 2.8 hours | Threads inside the forest, with rounded scores | Accepted |
| D92 | **Class transformation keeps the guardrail as ADR 0003 §6 writes it:** a score above zero, on conversions. If a fold chooses it, the report says that D07 isn't enforced on profit there | The protocol is frozen, and no result has been seen that would justify a new ADR | Convert the score to profit; drop the learner | Accepted |
| D93 | **Timing and the reproduction check use shuffled outcomes** (permutation seed 12345) | The compute is the same, and no real inner score exists before the settings and D55's steps are final | Time on the real outcomes, which ADR 0003 allows | Accepted |
| D94 | **Pull request 6 scores all five seeds and commits the SHA-256 of each seed's scores** in `configs/scores.yaml`, with the library versions. The judge refuses scores that don't match (pull request 7). The official run is on the owner's Mac | The scores sit in the ignored `outputs/` folder, so nothing else ties the scores judged to the scores made here | Commit the scores; refit inside `make judge` | Accepted |
| D95 | **Inner scores are never reported as performance.** `reports/experiments.md` may describe the outer scores alone, never beside an outcome | The winner of 42 candidates looks better than it is, and ADR 0003 §10 forbids the rest until `make judge` | Report the winner's inner Qini as a preview | Accepted |
| D96 | **The Criteo test (D37) comes last and is cut first.** It uses the two learners chosen most often over the 25 folds; ties, or a missing second learner, go to the one that most often had the best mean | One learner may win every fold, so "the two best" needs a rule. The verdict doesn't depend on Criteo | Choose after seeing the selections; drop Criteo now | Accepted |
| D97 | **The manager's simulation changes nothing** in the learners, grids, budgets or target. The completion plan's profit-weighted class transformation and MLflow are dropped | The protocol is frozen. The first isn't in ADR 0003's candidates, and the selection logs already hold every inner score | Add the variant with a new ADR | Accepted |

### After step 3 (rules for the official run)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D98 | **The full grid is kept: all 42 candidates, for all five seeds.** Neither of D55's steps is used | On shuffled outcomes, seed 0's fold 0 took 79 seconds on the owner's Mac (3 processes, 14 cores, Python 3.14.6). At that rate the five seeds take about 33 minutes, against ADR 0003's limit of about 2 hours. Settled before any real uplift score exists | Cut the forest's grid anyway, to save time | Accepted |
| D99 | **An interrupted official run may be restarted,** on the same commit with the same settings. No code or setting changes after seed 0's scores exist | The scores depend only on the data, the code and the seed (D91), so a restart gives the same result and isn't a second try. "Run it once" was meant to stop changes, not restarts | Never restart, which would let a sleeping laptop end the project | Accepted |

### After step 5 (the official run)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D100 | **The official scoring run is accepted** (commit `74e84b4`, hashes in `configs/scores.yaml`). Nothing about seed 0 changes from here. Seed 0 chose the S-learner in 3 folds, the transformed outcome in 1 and class transformation in 1, and would email 28.8% of customers at the 30% budget | All five seeds passed the leak guard, seed 0 was rebuilt with an identical hash, and all 25 choices were recomputed from the logs. At 28.8%, D52's "PASS by abstention" can't occur | — | Accepted |
| D101 | **The Criteo scale test is cut** (ends D37 and the Criteo part of D10) | It would take over 2 more hours when about 5.5 of Phase 5's 7 hours were used, and it can't affect the verdict (D96) | Run it now; run it after v1.0, which stays possible | Accepted (owner, 22 Dec 2026) |

## Q. Pull request 6 final review ([`docs/05a_manager_review_pr6.md`](05a_manager_review_pr6.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D102 | **Pull request 6 is accepted; Phase 5 closes when it is merged.** Carried to pull request 7: D71, D85, D87, D94 and D103 | Every condition in the Phase 5 brief is met; the owner confirms CI | — | Accepted |
| D103 | **The judge fits the 0% discount scores itself,** for seed 0 only: each fold's chosen candidate, refitted on profit without the discount, with its own logs, checked by the leak guard before any value is computed. No reselection (D43) | Gate 4 needs these scores, and the official run made scores at the 10% discount only, so the hashes in `configs/scores.yaml` don't cover them. Set before any uplift score has been valued | A second official run for the 0% discount; drop the sensitivity (ADR 0003 requires it) | Accepted |

## R. Phase 6 brief ([`docs/06_manager_brief_phase6.md`](06_manager_brief_phase6.md))

All set before any real uplift score met an outcome. The manager's trial run used shuffled outcomes and invented scores.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D104 | **Phase 5 is closed** with #6 merged at `2aa9e1a`. Pull request 7 uses `feature/phase6-evaluation` | Every condition of review 05a is met; the owner confirms CI | — | Accepted |
| D105 | **The judge's code is reviewed before it runs:** `make judge` needs the manager's written go (one check more than D33 allows) | The run can't be repeated, so a bug found afterwards would cost the verdict its credibility | One review after the run | Accepted |
| D106 | **A rehearsal comes first:** the same code on shuffled outcomes (permutation seed 12345) and invented scores. It must match the brief's table within 0.0005 (0.005 points for conversions), and it can't read the official scores | It tests the whole judge without showing anything about the real result | Unit tests only; a rehearsal with the real scores on shuffled outcomes | Accepted |
| D107 | **The judge proves its set-up before it values any uplift score:** it rebuilds `reports/baselines.md` byte for byte, and refuses library versions other than those in `configs/scores.yaml` | A wrong set-up shows up on numbers already known, before the verdict is touched. The 0% scores are fitted during the run, so no hash covers them | Trust the unit tests | Accepted |
| D108 | **The judge saves its numbers once, in `reports/evaluation.json`, and prints none;** the report and charts are built from that file. A crash before the file exists may be restarted on the same commit (as D99). Both files are committed together (extends D54) | The committed report is the only marker, so deleting an uncommitted one would allow a silent second run. Fixing a sentence shouldn't need a second judging run | One script that computes and writes the report | Accepted |
| D109 | **0% discount logs take their selection rows from the fold's official log,** and the other rows from the new fits (completes D103). **Gate 4 changes one setting at a time:** the 0% discount at 30%, and the other budgets at the 10% discount | The leak guard needs every role filled, and the official selection is what made the choice. ADR 0003 lists the two sensitivities separately | Relax the guard; cross every budget with both discounts | Accepted |
| D110 | **Calibration uses deciles made inside each fold, and only the folds scored in dollars** (0–3 in seed 0) | Fold 4 chose class transformation, whose score is a change in the purchase rate, so comparing it with profit means nothing | Pool all five folds; convert the score to dollars | Accepted |
| D111 | **"Beats", "earns", "loses" and similar words are used only for gates 1, 1b, 2 and 3 at the main settings.** Sensitivities, seeds, deciles and curves get numbers and intervals only (narrows D80) | In the rehearsal, three comparisons of pure noise with random targeting had intervals that excluded zero | Keep D80 for every table; adjust for multiple comparisons, which the frozen protocol doesn't do | Accepted |
| D112 | **The sentences after the result line are fixed in the brief's step 4:** how a FAIL is worded, the smallest detectable difference (2.8 × interval width ÷ 3.92), and what is said if gate 1 passes and gate 2 fails (the result line stays) | ADR 0003 §9 fixes the result line, but not these cases. Wording chosen after the result could soften it | Write them after the run | Accepted |

## S. Review before the judging run ([`docs/06a_manager_prerun_review.md`](06a_manager_prerun_review.md))

Set before any real uplift score met an outcome.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D113 | **The manager's go (D105): `make judge` may run once,** on a commit whose code is that of `bbe10fb`. Only documents may differ | The rehearsal matches on the Mac, CI is green, every planted fault is caught, and the real files pass every check up to the first valued score | Another review round | Accepted |
| D114 | **Whatever the judge says is committed before it is discussed.** If it stops with an error, nothing is edited or deleted, and the owner sends the message | A result seen first and committed later could be quietly dropped or rerun | Review the result, then commit it | Accepted |

## T. The verdict, and pull request 7's final review ([`docs/06b_manager_review_verdict.md`](06b_manager_review_verdict.md))

Set after the judging run. None of them changes the protocol or the result.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D115 | **The verdict is FAIL and final for this project:** uplift minus response is +$0.0195 per customer [−$0.0146, +$0.0560]. No learner, grid, budget or target changes because of it | The rules were fixed so that a FAIL would be reported (D09). There is no untouched data left to test a new idea on (L5) | Try other learners or features, which would be fitting to the test | Accepted |
| D116 | **How the result is quoted:** with its interval, the words "no evidence of a difference", and the comparison with random targeting (+$0.003 [−$0.027, +$0.029]). Results by budget, seed or tenth are never quoted as findings (extends D84) | About $0.017 of the $0.0195 is the response model's estimate falling below random targeting, so the number alone flatters uplift | Quote the estimate alone | Accepted |
| D117 | **The decision layer goes ahead as a demonstration of the method.** Its value figures come from measured policy values with intervals, never from the scores. Every output that names customers says that the policy failed its test | The scores don't match measured profit (L13), and later phases still show how such a system is built and run | Stop the project here; show the scores as expected profit | Accepted |
| D118 | **Pull request 7 is accepted; Phase 6 closes when it is merged,** once CI is green | Every condition in the Phase 6 brief is met | — | Accepted |

## U. Phase 7 brief ([`docs/07_manager_brief_phase7.md`](07_manager_brief_phase7.md)) and [ADR 0005](decisions/0005-decision-layer.md)

All set before any per-email model met a real outcome. The manager's trial run used shuffled outcomes and invented scores.
The owner approved D120, D121 and D123 on pull request 8.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D119 | **Phase 6 is closed** with #7 merged at `f259698`. Pull request 8 uses `feature/phase7-decision-layer` | Every condition of review 06b is met; the owner confirms CI | — | Accepted |
| D120 | **ADR 0005 fixes the per-email analysis and the simulator before they run.** Scores come from S-learners on row G4, with no selection. Both analyses are descriptive | The data has already been judged on (L5). S-G4 was chosen most often in Phase 5 (6 of 25 folds), so no result decided it. The analysis was planned in D02 and D35, so D115 doesn't rule it out | Nested selection per email; drop the analysis | Accepted (owner, 23 Dec 2026) |
| D121 | **The main per-email comparison is *choice* minus *same customers, random email*** | Only the choice of email differs. The men's email did better on average, so other comparisons mix that with who is emailed | Choice minus the judged policy; choice minus men's for all, which was picked after seeing the averages | Accepted (owner, 23 Dec 2026) |
| D122 | **The optimiser ranks when there are no per-email limits, and otherwise solves a linear program with SciPy.** Results under limits are never valued on outcomes | In the trial, the whole-number version took 166 seconds for 64,000 customers; a linear program of the same shape took 4 and gave whole numbers. Tied scores make the solver's choice of customers depend on the machine | PuLP or OR-Tools (new dependencies); greedy (lost 1.2% with limits) | Accepted |
| D123 | **The simulator covers budgets from 5% to 60% at both discounts,** for the judged policy, and must reproduce the values in `evaluation.json` | It answers "if the budget doubles" with measured values (D117), and the known points prove the set-up | Use the scores as expected profit (L13) | Accepted (owner, 23 Dec 2026) |
| D124 | **`make policy` runs once** and saves `reports/decision_policy.json`; the report is built from that file | Same reason as D108 | Rebuild freely | Accepted |
| D125 | **The report uses numbers and intervals only,** and its first line says that the policy failed its test (extends D111) | A descriptive analysis on used data can't support words like "better" | D80's wording | Accepted |
| D126 | **No customer list is produced in Phase 7.** Phase 8 does that, with D117's warning on every list | The production list needs the final model and the control group, which don't exist yet | An example list now | Accepted |

## V. Pull request 8 final review ([`docs/07a_manager_review_pr8.md`](07a_manager_review_pr8.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D127 | **Pull request 8 is accepted; Phase 7 closes when it is merged,** once CI is green | Every condition in the Phase 7 brief is met | — | Accepted |
| D128 | **How Phase 7 is quoted:** "no evidence that choosing the email per customer helps" (−$0.006 per customer [−$0.026, +$0.012]), and the share really emailed at each budget. Values by budget are never quoted as findings (applies D116) | Some budget rows have intervals below zero, but they are a few of many comparisons on data already judged on | Quote the budget rows | Accepted |
| D129 | **Phase 8 shows no money per customer.** The targeting list holds the decision, the email and the rank. The "what if" API answers only from the measured budgets in `decision_policy.json`, with intervals and the verdict, and never fills in between them | The completion plan promised an expected value per customer, which the scores can't support (L13, D117) | Show scores as expected profit; interpolate between budgets | Accepted |

## W. Phase 8 brief ([`docs/08_manager_brief_phase8.md`](08_manager_brief_phase8.md))

All set before the final model was fitted on real outcomes. The manager's trial run used shuffled outcomes.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D130 | **Phase 7 is closed** with #8 merged at `93f1552`. Pull request 9 uses `feature/phase8-deployment` | Every condition of review 07a is met; the owner confirms CI | — | Accepted |
| D131 | **Phases 8 and 9 get separate pull requests** (changes D33): 3 hours and 2 hours. The release becomes pull request 11 | The plan's monitoring design would report a false success (D133), so it needs its own rules before it is built. The total hours don't change | One pull request for both, as planned | Accepted (owner, 25 Dec 2026) |
| D132 | **No Prefect.** The batch job is a plain command, `make campaign`, with a documented schedule | The current version adds about 100 packages, needs Python 3.11 and sends usage data by default. An empty flow took 15 seconds; the whole job takes about 3 | Prefect, as planned; Airflow | Accepted (owner, 25 Dec 2026) |
| D133 | **The final model is an S-learner on row G4, any email against none, seed 0, fitted on all 64,000 customers. Its list is never valued on Hillstrom outcomes** | S-G4 was chosen most often in Phase 5 (6 of 25 folds). On 20 shuffles, where scores can't help, a model valued on its own training customers looked $0.088 per customer better than random targeting every time; cross-fitted scores averaged −$0.005 | Keep the five judged models and average them; choose again on all the data | Accepted |
| D134 | **Control, ties and the email come from hashes of the customer ID. Everyone is scored, and control customers get `would_email`** (completes D11) | Hashes don't depend on file order or machine. Emailed customers are picked by score, so the fair comparison is with the control customers who would have been picked | Random draws with a seed; compare with the whole control group | Accepted |
| D135 | **The list sends the men's or women's email at random, 50/50** (as D35) | Choosing by score showed no benefit (L14), and random emails let a later campaign measure the difference | Each customer's higher-scoring email; men's for all | Accepted |
| D136 | **The model file isn't committed; its SHA-256, settings and versions are,** in `configs/final_model.yaml`. The job refuses a model or economics that don't match | It is rebuilt in seconds, and the repo holds no model files. The hash ties a list to its model (as D94) | Commit the model; an MLflow registry | Accepted |
| D137 | **The API describes the judged policy, not the final model's list,** and says so in every answer | Its numbers come from the cross-fitted models; the final model has never been judged | Leave the difference to the documents | Accepted |
| D138 | **A campaign is written once.** The same ID with the same inputs gives identical files; with different inputs, the job refuses | Two lists under one ID would make the campaign's result unreadable | Overwrite; add a timestamp to each run | Accepted |

## X. Pull request 9 final review ([`docs/08a_manager_review_pr9.md`](08a_manager_review_pr9.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D139 | **Pull request 9 is accepted; Phase 8 closes when it is merged,** once CI is green | Every condition in the Phase 8 brief is met | — | Accepted |
| D140 | **The control group is never redrawn,** even when a count looks unlucky | In `demo-001`, 1,808 control customers would have been emailed, against about 1,896 expected: about a 2% chance. Redrawing until it looks right would mean choosing the group by its scores | A new salt | Accepted |
| D141 | **The image's size is the files inside it, at most 1,000 MB** (832 MB now) | Newer Docker versions add the compressed download to the unpacked files, so their figure depends on the version | Docker's own figure; a higher limit | Accepted |
| D142 | **Pull request 10 starts by running CI's tests in parallel,** with a target under 8 minutes, and adds the base image to Dependabot | CI takes about 15 minutes, the limit in review 07a. The older tests take most of it. A pinned image gets no security updates by itself | Split the slow tests into their own job; accept the wait | Accepted |

## Y. Phase 9 brief ([`docs/09_manager_brief_phase9.md`](09_manager_brief_phase9.md))

All set before any monitoring code was written. The manager's trial used invented outcomes only.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D143 | **Phase 8 is closed** with #9 merged at `576d72d`. Pull request 10 uses `feature/phase9-monitoring` | Every condition of review 08a is met; the owner confirms CI | — | Accepted |
| D144 | **Monitoring is a command, `make monitor ID=…`,** that reads a campaign's folder and a results file | The batch job is a command too (D132), and there is one reading per campaign | A dashboard; a service | Accepted |
| D145 | **Simulated campaigns use the production model and invented outcomes,** never a Hillstrom customer's own outcome (replaces the note in review 08a; D133 still holds) | The false success in L15 comes from outcomes the model has seen. With invented ones the true effect is known, so the monitors can be checked | Replay real outcomes with cross-fitted scores, which repeats the judged result and looks like new evidence | Accepted (owner, 1 Jan 2027) |
| D146 | **The lift alert pools the last 4 campaigns:** purchase rate of emailed customers minus control customers with `would_email`, Newcombe's 95% interval, alert if its lower end is not above zero. One campaign never alerts | One campaign misses the average effect 47% of the time. Over 8 healthy campaigns, a window of 4 gives a false alarm 2% of the time, and a window of 3 gives 13%. With no effect, the simple interval shows a lift 5.7% of the time instead of 2.5% | An alert per campaign; a window of 3; the simple interval | Accepted (owner, 1 Jan 2027) |
| D147 | **Broken-experiment checks come first and stop the reading:** a control customer emailed, someone off the list emailed, results missing, or group sizes off at p < 0.001 | A broken comparison gives a wrong lift. `demo-001`'s permanent groups have p = 0.013, so a 5% limit would raise the same false alarm every campaign | A 5% limit; show the lift with a warning | Accepted |
| D148 | **Drift is PSI on the seven features and the score,** against the 64,000 training customers: 0.10 "look", 0.25 "alert", no verdict below 1,000 customers | Replacing 40% of customers moved `channel` by 0.21 and the score by only 0.06, so the score alone isn't enough | The score only; significance tests, which flag tiny changes at this size | Accepted |
| D149 | **Profit is reported and never alerted on,** pooled over all campaigns with its interval (applies D38) | One campaign can only detect about $0.24 per emailed customer | An alert on profit | Accepted |
| D150 | **No alert changes anything by itself.** It names a page in the runbook, and a person decides | An automatic retrain could hide a broken send | Automatic retraining or pausing | Accepted |
| D151 | **Rules, thresholds and seeds are fixed before the scenarios run.** A missed alert is reported as a miss | Tuning until every scenario passes would prove nothing | Choose seeds that show the alerts | Accepted |

### During the build (steps 2 to 4)

Agreed with the owner on 29 December 2026, before any scenario ran. The engineer's dry run of the scenarios used another seed
(777), not the recorded one.

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D152 | **"The last 4 campaigns" are the last 4 in the order they were first read,** kept in `outputs/readings/history.json`. Other results for a campaign already read need a written reason, which is kept | Campaigns carry no date, and adding one would change files that must be identical when rebuilt (D138) | A date in `run.json`; the files' own dates, which change when they are copied | Accepted (owner, 29 Dec 2026) |
| D153 | **Profit is shown from 4 campaigns on** (completes D149) | With one campaign, its interval sits too high 11% of the time instead of 2.5%. With four, it covers the truth about 93% of the time instead of 95% | Show it from the first campaign with a warning | Accepted (owner, 29 Dec 2026) |
| D154 | **A broken campaign gets no lift or profit, and later readings leave it out and say so. Emails that were never sent are counted and shown, but raise no alert** (completes D147) | One unfair comparison would spoil four readings. Unsent emails leave the comparison fair, because the list decides who is compared, but make the lift smaller | Count a broken campaign as one of the four; drop customers whose email failed, who may differ from the others | Accepted (owner, 29 Dec 2026) |

## Z. Pull request 10 review ([`docs/09a_manager_review_pr10.md`](09a_manager_review_pr10.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D155 | **Pull request 10 is accepted once V1–V5 are fixed,** D145, D146 and D156 are confirmed by the owner, and CI is green in under 8 minutes. No second review, unless a fix changes a saved number | The official run was rebuilt with no difference, and separate code agrees with every number. The findings are about mistakes that go unnoticed, not about wrong results | Merge now and fix in pull request 11 | Accepted |
| D156 | **A `send` alert:** more than 5% of the list got no email, or more than 5% got the other one. The lift is still shown (changes D154) | A campaign where nobody was emailed, and one read with another campaign's results, both said "No alerts". Some emails always bounce, so the limit can't be near zero. 5% is a judgement | Only count them (D154); treat them as a broken experiment, although the comparison stays fair | Accepted (owner, 1 Jan 2027) |
| D157 | **After a correction, the command names every later campaign whose reading is out of date,** and doesn't rewrite them by itself | Later readings pool the corrected campaign, and nothing said that they had changed | Rewrite them silently; forbid corrections | Accepted |
| D158 | **The false-alarm rate is always quoted with its number of campaigns:** 2% in 8, 9% in 26, 19% in 52. The window stays at 4 | "About 2%" alone would mislead a weekly programme | A longer window, which finds a dead email later | Accepted |
| D159 | **The scenarios are not run again** for the `send` alert, and the report says that it was added afterwards | In all 32 readings every email was sent as planned, so none of them changes. A rerun would weaken D151 | Rerun with a reason; add a fifth scenario | Accepted |

## AA. Phase 10 brief ([`docs/10_manager_brief_phase10.md`](10_manager_brief_phase10.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D160 | **Phase 9 closes when pull request 10 is merged,** with CI green in under 8 minutes, and D145, D146 and D156 approved. Pull request 11 uses `feature/phase10-release` | V1–V5 are fixed at `f304059`, and no saved number changed | — | Accepted |
| D161 | **The permanent control group stays at 10%** (confirms D11) | Four campaigns together miss the average effect 0.4% of the time, against 10% with a 5% group. A 20% group gains almost nothing for the alert, and gives up about 10 purchases a campaign | 5%; 20%, which would detect $0.05 of profit in 12 campaigns instead of 22 | Accepted |
| D162 | **The next campaign tests the discount,** on customers picked at random | The discount must raise purchases 1.5 times to pay for itself, and its effect was never measured (L6). One campaign within the 30% budget can answer that | Test the targeting policy again (D166); test the men's against the women's email only | Accepted (owner, 1 Jan 2027) |
| D163 | **Its rule:** the purchase rate with the discount minus 1.5 times the rate without it, 95% interval. Below zero: drop the discount. Above zero: keep it. Not settled: drop it, because it is a cost that hasn't been shown to pay | Set before any such campaign exists. If the discount changes nothing, purchases settle it 81% of the time and profit only 53% | Decide on profit; keep the discount if it isn't settled; run until it is settled, which raises false answers | Accepted (owner, 1 Jan 2027) |
| D164 | **"Weaker than expected" is designed and not built:** a flag when the pooled interval's upper end is below the effect measured in the last experiment | With 4 campaigns it finds a halved effect 85% of the time, and flags a healthy one 3% of the time. The lift alert can't do this: a halved effect is still an effect, and a larger control group makes that alert later (corrects review 09a) | Build it now, without a measured effect to compare with; a larger control group | Accepted |
| D165 | **No bandit.** The iteration plan says why in one paragraph | Two emails, a two-week wait and few purchases per campaign leave little to adapt to | A simulated bandit | Accepted |
| D166 | **The failed policy isn't tested live, and no new model is fitted on this data** (applies D115) | A gain of $0.02 per customer needs about 460,000 customers in each group | A smaller test that would most likely settle nothing | Accepted |
| D167 | **`make reproduce` rebuilds every committed result that can be rebuilt and compares it with git.** Charts are compared through their numbers | From a clean copy, everything rebuilt exactly, but only in the right order. Chart files differ between computers, and that blocked the next command | List the commands in the README; commit no charts | Accepted |
| D168 | **`v1.0.0` ends the project.** What isn't done goes into the iteration plan | The plan's hours are nearly used, and more work on this data can't change the verdict | A Phase 11 | Accepted |

### During the build (step 2)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D169 | **The next campaign keeps 9,600 emails in each group, as a one-time exception to the budget.** The two groups are 33% of the customers outside the control group, where the limit is 30% (D11). Corrects D162, which said that the campaign fits the budget | It drops a useless discount 82% of the time instead of 77%, for about $192 more in emails | 8,640 in each group, inside the budget | Accepted (owner, 31 Dec 2026) |

### During the build (step 4)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D170 | **The write-up, the README and L17 say that one AI assistant played the manager and the engineer,** and that this isn't an independent review | A reader who trusts the reviews should know who wrote them | Say it in the write-up only | Accepted |
| D171 | **The empty `notebooks/` folder goes, with the Jupyter packages that only it needed** | No result came from a notebook | Keep them for later | Accepted |

### During the build (step 5)

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D172 | **The official scores are checked with the code of their time,** at commit `e0ca1f3`, and CONTRIBUTING.md says how. Corrects the brief's step 3, which sent readers to `make uplift-verify` | It refuses to run on today's code, which is right. And the recorded commit `74e84b4` came before the scores file, so the check can't run there either. Tried on Linux: 6 of 64,000 scores differ, in the last digit, and the chosen models and the 30% list are the same | Let it run on changed code: it would no longer check the official run | Accepted |

## AB. Closing review ([`docs/10a_manager_closing_review.md`](10a_manager_closing_review.md))

| ID | Decision | Rationale | Alternatives considered | Status |
| --- | --- | --- | --- | --- |
| D173 | **Pull request 11 is accepted once X1–X3 are fixed** and CI is green in under 8 minutes. No second review, unless a saved result changes | The findings are about the text, one missing check on input and three open rows, not about results | Merge now and fix after the release | Accepted |
| D174 | **The README, the write-up and the model card say that the 2008 emails had no discount, and give both results without it,** with intervals: emailing everyone, and uplift minus response. A test checks that they are there | "Emailing everyone doesn't pay" depends on a discount we assumed. Without it, the email earned +$0.079 [+$0.007, +$0.144]. L1 and D04 promise both cases | Show it in the reports only, as before | Accepted |
| D175 | **`v1.0.0` is tagged on the merge commit,** and the release text is the changelog's entry. Phase 10 and the project close with it | The tag then names what is on `main` | Tag the branch before the merge | Accepted |
| D176 | **The fixes for X1–X3 go into a pull request of their own, and the tag `v1.0.0` moves to its merge commit** (completes D173 and D175) | Pull request 11 was merged and tagged before the fixes were committed. No release had been published from the tag | Keep the tag and release the fixes as 1.0.1 | Accepted (by merging that pull request) |
