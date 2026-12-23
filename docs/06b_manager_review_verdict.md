# P02 Uplift Targeting — Review of the verdict, and final review of pull request 7 (Phase 6)

*23 December 2026. Manager. Reviewed: the judging run at `8c8fd76`, `reports/evaluation.md` and `evaluation.json`, and the
step 6 documents. The same assistant wrote the code, the documents and this review. Next decision: D119.*

## Verdict

**The result is FAIL, and it is accepted as it stands. Nothing is retuned.** Pull request 7 is approved to merge once CI is
green, and Phase 6 closes with it.

> At the 30% budget, uplift targeting minus the response model is +$0.0195 of profit per customer [−$0.0146, +$0.0560].
> There is no evidence of a difference between the two policies.

## Can the run be trusted?

| Check | Result |
| --- | --- |
| Judged once, on the approved code | Yes: one attempt, at `1add7c1`, which differs from `bbe10fb` in documents only |
| Committed before it was discussed (D114) | Yes. The committed numbers are the judge's own file, byte for byte |
| The response model's value is the one already known | Yes: −$0.031 [−$0.076, +$0.010], as in the baselines report |
| Checked with code that shares nothing with the project | Yes: from the raw data and the scores, the uplift policy's IPW estimates agree to 15 decimal places |
| Another random seed for the bootstrap | Same outcome with all four |

The separate check recomputed numbers already in the report. It produced no new ones, so it isn't a second judging run.

## What the result means

1. **Uplift targeting looks like random targeting.** It is +$0.003 per customer above random [−$0.027, +$0.029], and the
   Qini coefficient is −0.005 [−0.025, +0.015]. This is the most important line in the report.
2. **Most of the +$0.0195 isn't uplift's doing.** About $0.017 of it is the response model's estimate falling below random
   targeting, and only $0.003 is uplift rising above it. Neither gap can be told apart from zero.
3. **No policy we tested shows a profit** at the main settings. Every estimate is below zero, with zero inside the interval.
4. **It isn't bad luck with one seed.** Gate 1 fails for all five, with estimates from +$0.003 to +$0.038.
5. **"No evidence" isn't "no effect".** The test could detect a gap of about $0.050. If the true gap were $0.02, a test
   would need about 400,000 customers like these. *(My arithmetic; Phase 10 does it properly.)*

**In business terms:** with these illustrative economics, this data gives no reason to target by uplift score, or by
likelihood to buy, in order to earn profit. Emailing does add purchases; it just hasn't been shown to pay for itself.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| V1 | **High (forward)** | **The scores can't be read as dollars.** The tenth with the highest scores has a mean score of +$0.20, and its measured uplift is −$0.37 [−$0.74, −$0.05]. One tenth proves nothing (D111), but nothing in the table supports using a score as an expected profit | D117; new limitation L13 |
| V2 | Medium | **The +$0.0195 is easy to misquote** as "uplift earned 2 cents more" | D116 |
| V3 | Low | The README said "targeting is the whole game", which reads like a promise this result doesn't keep | Reworded |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D115 | **The verdict is FAIL and final for this project.** No learner, grid, budget or target changes because of it. A new idea needs new data, not another look at this data | Accepted |
| D116 | **How the result is quoted:** always with its interval and the words "no evidence of a difference", and with the comparison against random targeting beside it. Results by budget, seed or tenth are never quoted as findings (extends D84) | Accepted |
| D117 | **The decision layer (Phase 7) goes ahead as a demonstration of the method.** Its value figures come from measured policy values with intervals, never from the scores. Every output that names customers says that the policy failed its test | Accepted |
| D118 | **Pull request 7 is accepted; Phase 6 closes when it is merged,** once CI is green | Accepted |

## Phase 6 is done when

| Condition | Result |
| --- | --- |
| Every check refuses its planted fault | Met |
| The rehearsal matched on the Mac, and the go was given in writing | Met (06a) |
| `make judge` ran once, and its files were committed together | Met |
| The report's first line is ADR 0003's result line | Met |
| Model card, limitations and README | Met: [model card](model_card.md), L12 and L13, README |
| CI green on Python 3.10 and 3.13 | Owner confirms before merging |

## Next

Pull request 8, Phase 7: the decision layer (4 hours). It starts with a brief, which will settle what a budget optimiser can
honestly show after a FAIL (D117).
