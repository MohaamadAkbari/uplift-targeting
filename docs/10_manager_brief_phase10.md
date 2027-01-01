# P02 Uplift Targeting — Phase 10 brief (pull request 11, the last one)

*30 December 2026. Manager. Reviewed: `feature/phase9-monitoring` at `f304059`, the completion plan and the documents that point to
Phase 10. I worked out the numbers below with throwaway code, and rebuilt the reports from a clean copy. I couldn't open GitHub's
pages, so CI's times and the approvals on pull request 10 are for the owner to confirm. Next decision: D169.*

## Verdict

**Phase 10 can start as soon as pull request 10 is merged.** It isn't yet. This phase answers "what should happen next?" and
releases the project as `v1.0.0`. It fits no model, and changes no result.

| Phase | Status |
| --- | --- |
| 0–8 | ✅ Closed. Verdict: FAIL |
| 9 · Monitoring | Accepted. Closes when pull request 10 is merged |
| **10 · Iteration and release** | **Next. 4 hours** |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| W1 | **High** | **The next campaign should test the discount, not the targeting.** An emailed buyer earns us 20% of the basket with the discount and 30% without it. So the discount must raise purchases by half (1.5 times) just to pay for itself, and nobody has measured what it does (L6). One campaign inside the usual 30% budget can answer that | D162, D163 |
| W2 | **High** | **Testing a slightly better targeting policy is out of reach.** To see a gain of $0.02 per customer in a live test takes about 460,000 customers in each of two groups: 14 or more campaigns of 64,000 | Not planned (D166) |
| W3 | Medium | **Review 09a asked the wrong question about halved effects.** The lift alert asks "is there any effect?". A halved effect is still an effect, so a larger control group makes this alert come *later*: with 10%, it takes about 12 campaigns to reach an 80% chance, and with 20% about 34 | Another rule does it: "weaker than expected" (D164) |
| W4 | Medium | **A clean copy can't be rebuilt by running the commands in any order.** The chart files differ between computers, and that blocks `make final-model`, which refuses uncommitted changes. In the right order, every report and the model rebuild exactly | `make reproduce` (D167) |
| W5 | Low | The README opens with the method. A reader needs a minute to reach the result | Result first (step 4) |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D160 | **Phase 9 closes when pull request 10 is merged,** with CI green in under 8 minutes, and D145, D146 and D156 approved. Pull request 11 uses `feature/phase10-release` | Accepted |
| D161 | **The permanent control group stays at 10%** (confirms D11) | Accepted |
| D162 | **The next campaign tests the discount.** Customers are picked at random, not by the policy that failed | **Proposed, owner confirms** |
| D163 | **The rule is fixed now:** compare the purchase rate with the discount to 1.5 times the rate without it. Interval below zero: drop the discount. Above zero: keep it. Otherwise it isn't settled, and **the discount is dropped, because it is a cost that hasn't been shown to pay** | **Proposed, owner confirms** |
| D164 | **"Weaker than expected" is designed and not built:** a flag when the pooled interval's upper end is below the effect measured in the last experiment | Accepted |
| D165 | **No bandit.** One paragraph says why: two emails, a two-week wait for results, and few purchases per campaign leave little to adapt to | Accepted |
| D166 | **The failed policy isn't tested live,** and no new model is fitted on this data (D115) | Accepted |
| D167 | **`make reproduce` rebuilds every committed result that can be rebuilt,** in the right order, and compares it with git. Charts are compared through their numbers, not their files | Accepted |
| D168 | **`v1.0.0` ends the project.** Whatever isn't done goes into the iteration plan, not into a Phase 11 | Accepted |

### Why 10% (D161)

64,000 customers, and a list of 30% of those outside the control group:

| Control group | One campaign misses the average effect | Four together miss it | Campaigns to detect $0.05 of profit per customer on the list | Purchases given up per campaign, against 10% |
| --- | ---: | ---: | ---: | ---: |
| 5% | 73% | 10% | 41 | −5 |
| **10%** | 45% | **0.4%** | 22 | 0 |
| 20% | 16% | 0.0% | 12 | 10 |

At 5%, a working email would raise too many false alarms. At 20%, the alert gains almost nothing. If profit has to be proven sooner,
the group can grow: it is chosen by a hash limit, so everyone in it today stays in it (D140).

### The next campaign (D162, D163)

| Group, chosen at random | Customers |
| --- | ---: |
| Email with the discount, half men's and half women's | 9,600 |
| Email without the discount, half men's and half women's | 9,600 |
| No email: the permanent control group and everyone else | 44,800 |

| If the discount multiplies purchases by… | Drop it | Keep it | Not settled |
| --- | ---: | ---: | ---: |
| 1.0 (it changes nothing) | 81% | 0% | 19% |
| 1.25 | 27% | 0% | 73% |
| 1.5 (it just pays for itself) | 2% | 3% | 95% |
| 2.0 | 0% | 69% | 31% |

- **Purchases decide, and profit is shown beside them.** A test on profit would settle the first row only 53% of the time, because
  baskets vary so much. The rule assumes that the discount doesn't change the average basket, so the baskets are reported too.
- **The same campaign also shows** whether the email without a discount works at all (over 99% likely, if it is as good as the
  average email in 2008), and whether the men's email beats the women's (about 70% likely, if they differ as in 2008).
- **It is a design for the story's business** (D01). Hillstrom's emails had no discount.

## Instructions: owner (10 minutes)

**First finish Phase 9.** Merge only if both `test` jobs are green and under 8 minutes:

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
gh pr checks 10                    # both test jobs: green, under 8 minutes
gh pr view 10 --comments           # your approval of D145, D146 and D156 must be there
gh pr ready 10
gh pr merge 10 --merge
git fetch origin
```

Read D162 and D163. Posting the comment below is your approval, so change the wording if you disagree.

```bash
git switch --no-track -c feature/phase10-release origin/main
git add docs/10_manager_brief_phase10.md docs/decision_log.md
git commit -m "Phase 10 manager brief (D160-D168)"
git push -u origin feature/phase10-release
gh pr create --draft --base main --title "Phase 10: iteration plan and v1.0.0" --body "Brief: docs/10_manager_brief_phase10.md"
gh pr comment --body "Owner: D162 (the next campaign tests the discount) and D163 (its rule, and no discount if it isn't settled) approved."
```

Then tell the engineer: **"Be the engineer. Do step 1 of docs/10."**

## Instructions: engineer

One commit per step, tests first.

### Step 1 · The test design (60 min)

`evaluate/design.py` and `make test-design`, which write `reports/test_design.md`. Use the project's own interval
(`monitor/lift.py`) and economics. Outcomes enter only as the averages and spreads of whole groups. The numbers must match:

| Number | Expected | Tolerance |
| --- | ---: | --- |
| 5 / 10 / 20% control: one campaign misses the average effect | 73 / 45 / 16% | ±1.5 points |
| 5 / 10 / 20% control: four campaigns miss it | 10.3 / 0.4 / 0.0% | ±0.7 |
| 5 / 10 / 20% control: campaigns to detect $0.05 | 41 / 22 / 12 | ±1 |
| Halved effect, 10 / 20% control: first campaign with an 80% chance of a lift alert | 12 / 34 | ±1 |
| "Weaker than expected", 10% control, 4 campaigns: healthy flagged / halved found | 2.9 / 85% | ±0.7 / ±1.5 |
| Discount changes nothing: drop it | 81.4% | ±1 |
| Discount doubles purchases: keep it | 69.5% | ±1 |
| Discount just pays: not settled | 95.0% | ±0.7 |
| Customers per group to see $0.02 from a better policy | 460,000 | ±1,000 |

*Tests:* a rule with 1.0 in place of 1.5 doesn't match; the sample sizes agree with a published formula; a larger control group
contains the smaller one.

### Step 2 · The iteration plan (35 min)

`docs/iteration_plan.md`, two pages at most, in this order: the next campaign and its rule; what each of the three answers leads to;
the control group; "weaker than expected"; when to train again; what isn't planned, and why (D165, D166).

**When to train again:** only on new randomised results, with its own protocol and one judging run, as in ADR 0003. Never because of
drift alone (D150).

### Step 3 · `make reproduce` (30 min)

1. The order that works: data, folds, production model, drift reference, preliminary check, baselines, then the evaluation,
   decision-layer, monitoring and test-design reports. It takes about 3 minutes. Data checks take longer, so
   `make reproduce ALL=1` adds them.
2. It ends with a list, one line per result: "the same" or "DIFFERENT". Any difference fails the command. Restore the chart files
   afterwards, so that the tree stays clean.
3. **It says what it can't rebuild:** the official scores (over half an hour, `make uplift-verify` checks one seed) and the runs that
   happened once.

*Tests:* one changed digit in a report is caught; a changed chart file alone isn't a failure; the tree is clean afterwards.

### Step 4 · The write-up and the README (80 min)

1. `docs/writeup.md`, two pages at most, for a hiring manager: the problem; why "email the likeliest buyers" can lose money; how the
   test was protected from ourselves; **the verdict, FAIL, in the first paragraph**; what broke on the way; what comes next.
2. **README:** the result and one chart in the first screen, then three commands (`make install-uplift`, `make data`,
   `make reproduce`), then the rest, shorter. Every phase ✅.
3. Final pass on `docs/limitations.md` and the model card. Remove the empty `notebooks/` folder.
4. **Every number in the write-up and the README must appear in a report,** and a test checks that.
5. Use D116's and D128's wording for the results. An AI assistant played the manager and the engineer: the write-up says so.

### Step 5 · Ready for release (35 min)

Version 1.0.0 in `pyproject.toml`, `CHANGELOG.md` with one entry, all links checked, and a fresh clone that installs, passes the
tests and reproduces on the owner's Mac. **The tag comes after my closing review,** on the merge commit.

**Budget: 4 hours** (D33). If it runs over, cut the chart in the README first, then `ALL=1`. Never cut step 1's numbers, the
number check in step 4 or the fresh clone in step 5.

## Stop and ask me if

- a number in step 1 is outside its tolerance, or `make reproduce` finds a difference;
- you want to fit a model, change a saved result, or soften the verdict's wording. The answer is no.

## Phase 10 is done when

- [ ] Pull request 10 is merged, and the owner approved D162 and D163
- [ ] `make test-design` matches, and the iteration plan follows from it
- [ ] `make reproduce` says "the same" for every result, on the owner's Mac and in a clean copy on Linux
- [ ] The write-up and README lead with the verdict, and every number is traced by a test
- [ ] CI is green in under 8 minutes on Python 3.10 and 3.13
- [ ] The closing review checks the project against the plan, and `v1.0.0` is tagged
