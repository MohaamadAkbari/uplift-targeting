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
| D04 | **The 10% discount stays as the main case; a no-discount case is reported beside it** (re-confirmed after the data check) | With the discount, emailing everyone loses money (men's −$0.011, women's −$0.080 per customer), so targeting is essential. That is the uplift story | No discount (emailing everyone pays); a 5% discount | Accepted |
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
