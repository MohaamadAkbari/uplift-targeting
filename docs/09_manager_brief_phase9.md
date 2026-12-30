# P02 Uplift Targeting — Phase 9 brief (pull request 10)

*28 December 2026. Manager. Reviewed: `main` at `576d72d` (the merge of pull request #9), the completion plan and the code
Phase 9 builds on. I tested the design with throwaway code: the real batch job, the rebuilt production model and **invented
outcomes**. I couldn't read CI from here. Next decision: D152.*

## Verdict

**Phase 8 is closed, and Phase 9 can start now.** This phase answers one question after each campaign: *is the system still
working, and if not, what do we do?*

**It tests the monitors, not the policy.** Every outcome is invented, so nothing here can say that the policy earns money. Its
verdict stays FAIL.

| Phase | Status |
| --- | --- |
| 0–8 | ✅ Closed. Verdict: FAIL |
| **9 · Monitoring** | **Starts now. 2 hours** |
| 10 · Iteration and release | Next, pull request 11 |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| Z1 | **High** | **One campaign can't tell a working email from a dead one.** With the average effect measured in Phase 0 (+0.50 points), a single campaign shows no clear lift 47% of the time. An alert on each campaign would fire at least once in 8 healthy campaigns 99% of the time. Even at +0.66 points, the figure in the Phase 8 brief, one campaign misses it 24% of the time | The alert reads the last 4 campaigns together (D146) |
| Z2 | **High** | **The usual interval is wrong here.** Only about 10 of the 1,808 comparison customers buy per campaign. With no effect at all, the simple interval still shows a lift 5.7% of the time, where 2.5% is intended. Newcombe's interval does so 1.6% of the time | Newcombe's interval for conversions (D146) |
| Z3 | Medium | **Review 08a said that the production model can't be used in simulations. It can, if the outcomes are invented.** The false success (L15) comes from outcomes the model has already seen. Replaying real outcomes with other scores would only repeat the judged result, and look like new evidence | Invented outcomes with a known effect, and the real batch job (D145). This also tests the real files |
| Z4 | Medium | **An ordinary check would call the control group broken.** `demo-001` has 1,808 control customers where about 1,911 would match the emailed group (p = 0.013). The group is permanent, so a 5% limit would raise the same false alarm every campaign | The limit is p < 0.001 (D147) |
| Z5 | Medium | **Score drift can miss a big change in customers.** I replaced 40% of customers with recent web customers. The features moved (PSI 0.17 for `newbie`, 0.21 for `channel`), but the scores hardly did (0.06) | Watch both. From 0.10 is "look", from 0.25 is "alert" (D148) |
| Z6 | Low | **The control group is the same people every time.** Their habits, and the effect of many emails in a row, don't average out over campaigns | New limitation, L16 |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D143 | **Phase 8 is closed,** with #9 merged at `576d72d`. Pull request 10 uses `feature/phase9-monitoring` | Accepted |
| D144 | **Monitoring is a command, `make monitor ID=…`,** that reads a campaign's folder and a results file. No dashboard and no service | Accepted |
| D145 | **Simulated campaigns use the production model and invented outcomes,** never a Hillstrom customer's own outcome (replaces the note in review 08a; D133 still holds) | **Proposed, owner confirms** |
| D146 | **The lift alert:** purchase rate of emailed customers minus control customers with `would_email`, the last 4 campaigns pooled, Newcombe's 95% interval. Alert if its lower end is not above zero. A single campaign is shown but never alerts | **Proposed, owner confirms** |
| D147 | **Broken-experiment checks come first and stop the reading:** a control customer was emailed, someone off the list was emailed, results are missing, or the group sizes are off at p < 0.001 | Accepted |
| D148 | **Drift** is PSI on the seven features and the score, against the 64,000 training customers: 0.10 "look", 0.25 "alert". Below 1,000 customers it says "too few to judge" | Accepted |
| D149 | **Profit is reported, never alerted on,** pooled over all campaigns with its interval (D38) | Accepted |
| D150 | **No alert changes anything by itself.** It names a page in the runbook, and a person decides | Accepted |
| D151 | **Rules, thresholds and seeds are fixed before the scenarios run.** A scenario that misses its alert is reported as a miss. Nobody changes a seed or a threshold to fix it | Accepted |

**Why 4 campaigns and not 3:**

| Situation over 8 campaigns | Window of 3 | **Window of 4** |
| --- | ---: | ---: |
| Healthy: a false alarm at any point | 13% | **2%** |
| Email stops working from campaign 5: alarm by campaign 8 | 99.6% | **98%** |
| Effect halves from campaign 5: alarm by campaign 8 | 69% | **41%** |

**The cost:** a dead email takes 2 to 4 campaigns to show, and a halved effect is missed more often than not. The runbook must say
so. These figures assume that customers' purchases in different campaigns are independent.

## Instructions: owner (10 minutes)

Read D145 and D146 first. Posting the comment is your approval, so change the wording if you disagree.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
git switch main && git pull && git fetch --prune
gh run list --branch main --limit 1              # must be green
git switch -c feature/phase9-monitoring
git add docs/09_manager_brief_phase9.md docs/decision_log.md
git commit -m "Phase 9 manager brief (D143-D151)"
git push -u origin feature/phase9-monitoring
gh pr create --draft --base main --title "Phase 9: monitoring" --body "Brief: docs/09_manager_brief_phase9.md"
gh pr comment --body "Owner: D145 (invented outcomes) and D146 (4-campaign lift alert) approved."
```

Then tell the engineer: **"Be the engineer. Do step 1 of docs/09."**

## Instructions: engineer

One commit per step, tests first.

### Step 1 · Faster CI (15 min, D142)

1. Add `pytest-xdist` to `dev`. CI runs the tests with `-n auto --dist worksteal` and `OMP_NUM_THREADS=1`.
2. Add the `docker` ecosystem to `.github/dependabot.yml`, monthly.
3. Push and read the time. **Target: under 8 minutes.** With these settings all 919 tests passed in 6
   minutes on my 2-processor machine. If it misses the target, start with `test_policy_run.py` and `test_per_email.py`, which hold most of the slowest tests. Never delete a test for speed.

### Step 2 · Results file and broken-experiment checks (25 min)

`monitor/results.py`. One row per customer: `customer_id, sent, converted, spend`. `sent` is `mens`, `womens` or empty.

- Refuse the file if it has repeated or unknown IDs, missing customers, negative spend, or spend without a purchase.
- Refuse a campaign whose files don't match the hashes in `run.json`.
- D147's checks. If one fails, the lift and profit are **not calculated**.

*Tests:* one control customer with `sent` filled is caught; `demo-001`'s counts (1,808 and 17,304) pass; one missing row is refused.

### Step 3 · Lift and drift (30 min)

`monitor/lift.py`, `monitor/drift.py` and `configs/monitoring.yaml` (window, limits, seeds).

1. **Lift** as in D146. Before campaign 4 the status is "not enough campaigns yet".
2. **Profit** as in D149, with `customer_profit`. Group each customer's campaigns together when working out the interval,
   because the same people return.
3. **PSI:** `recency`, `history` and the score in ten groups cut at the training tenths; the others by category. Empty groups
   count as 0.0001. Commit only the reference shares and cut points, never customer rows. **A category that training never saw is refused.**

*Tests:* Newcombe matches a published example; comparing with the whole control group gives a different answer in a test where it
should; identical data gives PSI 0; fewer than 1,000 customers gives no verdict.

### Step 4 · Rehearsal, then scenarios (30 min)

`make monitor-rehearsal` draws purchase counts only, 20,000 times: 17,304 emailed, 1,808 comparison customers, base rate
0.5726%, and an effect of 0.4955 points.

| Rehearsal | Expected | Tolerance |
| --- | ---: | --- |
| Healthy: one campaign shows no clear lift | 47.2% | ±1.5 points |
| No effect: one campaign shows a lift | 1.6% | ±0.5 |
| Healthy: 4-campaign false alarm, at any point in 8 | 2.3% | ±0.7 |
| Email dead from campaign 5: alarm at campaign 8 | 97.9% | ±0.7 |
| Effect halved from campaign 5: alarm at campaign 8 | 36.4% | ±1.5 |

**Stop if a row is outside its tolerance.** If all match, `make monitor-scenarios` runs 8 campaigns for each of these, once, through
the real batch job:

| Scenario | From campaign 5 | What should happen |
| --- | --- | --- |
| S0 Healthy | Nothing changes | No alert |
| S1 Dead email | The effect is zero | Lift alert by campaign 8 (about 98% likely) |
| S2 New customers | 40% are replaced by new IDs with the features of recent web customers | "Look" on `newbie` and `channel`. No drift alert |
| S3 Broken send | 10% of control customers are emailed | Broken-experiment alert. No lift is shown |

- **Outcomes:** each purchase is drawn from the rates above, whatever the customer's features. A buyer's spend is drawn from the 578
  real amounts, with no link to who spent it.
- The files go to `outputs/monitoring/`, never to `outputs/campaigns/`.

### Step 5 · Report and runbook (20 min)

1. `reports/monitoring.md`, built by the run. **First line:** "Every outcome here is invented. This tests the monitors, not the
   policy, which failed its test." Then the scenarios against the table above, misses included.
2. `docs/runbook.md`, one page. For each alert: what it means, what to check first, who decides, and what to do.
   - **Broken experiment:** stop sending, and don't read the campaign's results.
   - **Lift alert:** check the send, then pause the campaign. Don't retrain first.
   - **Drift:** find out which customers changed. Drift alone is no reason to retrain.
   - **Rollback:** point to `docs/deployment.md`.
3. Add L16 (Z6) to the limitations. README: Phase 9 to ✅, and remove the empty `monitoring/` folder (the code is in
   `src/uplift_targeting/monitor/`). Update the model card's monitoring line.

**Budget: 2 hours** (D33). If it runs over, cut S2's run first and keep its unit tests. Never cut step 2, the rehearsal or S0.

## Stop and ask me if

- a rehearsal number is outside its tolerance;
- S0 raises an alert, or S3 doesn't. S1 missing its alert is a result, not a bug, if the rehearsal matched;
- you want to use a real customer's outcome, or change a threshold after a scenario has run. The answer is no (D145, D151).

## Phase 9 is done when

- [ ] The owner approved D145 and D146
- [ ] CI takes under 8 minutes and is green on Python 3.10 and 3.13
- [ ] The rehearsal matches on the owner's Mac
- [ ] The four scenarios ran once, and the report shows every result, misses included
- [ ] A broken experiment stops the lift from being shown
- [ ] The runbook has a page for every alert; README, model card and L16 are updated

## Carried to Phase 10

- **Profit needs many campaigns.** Per emailed customer, one campaign can detect about $0.24, and it takes about 6 campaigns to detect
  $0.10 and 23 to detect $0.05, at 80% power. This is a best case, because of Z6. Phase 10 does the full calculation.
- **Whether 10% is the right control share** (D11). The comparison group, not the emailed group, limits what can be seen.

Then comes pull request 11: iteration and the release.
