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
| D10 | **Datasets:** the full system is built on Hillstrom. Criteo v2.1 is a scale test in Phases 5–6 for the best learners only, judged on incremental conversions (it has no spend column, so profit is not defined there) | Hillstrom is readable and carries spend; Criteo shows the method scales to 14 M rows | Criteo first; Hillstrom only | Accepted |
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
