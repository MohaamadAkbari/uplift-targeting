# P02 Uplift Targeting — Pull request 8 final review (Phase 7)

*24 December 2026. Manager. Reviewed: the run at `960e0a4`, `reports/decision_policy.md` and `decision_policy.json`, the code
at `cd10e0a` and the updated documents. The same assistant wrote and reviewed this work, so the evidence below is tests,
planted faults and separate code, not a second opinion. Next decision: D130.*

## Verdict

**Approved to merge once CI is green on the last commit.** Phase 7 closes with the merge. The project's verdict is still FAIL:
nothing here could change it, and nothing here tries to.

| Phase 7 is done when | Result |
| --- | --- |
| The owner approved ADR 0005 before `make policy` ran | Met: approved on 23 December, run on 24 December |
| The optimiser matches brute force and respects every limit | Met |
| The rehearsal matches on the Mac; the simulator matches `evaluation.json` | Met: 47 of 47 numbers; the run refuses to save otherwise |
| `make policy` ran once, and its files were committed together | Met: one attempt, at `cd10e0a` |
| The report's first line says that the policy failed; strong words are banned by a test | Met |
| README, model card and limitations updated | Met |
| CI green on Python 3.10 and 3.13 | Green on `cd10e0a`, the code that ran. Owner confirms the last commit |

**Also checked:** I recomputed the per-email values, and most of the simulator, with separate throwaway code. All 48 intervals
that both produce are identical to four decimals. 39 faults were planted in the new code; tests now catch all of them.

## What Phase 7 found

1. **No evidence that choosing the email per customer helps.** Against giving the same customers a random email, the
   difference is −$0.006 per customer [−$0.026, +$0.012]. This was the main question, and the expected answer.
2. **A bigger budget means fewer extra emails than it sounds.** Doubling it from 30% to 60% raises the share emailed from 28.8%
   to 40.4%, because the policy never emails anyone scored at or below zero.
3. **Nothing suggests that a bigger budget would pay.** With the discount, the uplift policy's estimated value is below zero at
   all twelve budgets.
4. **The optimiser works.** Ranking is exact without limits. With at most half of the emails for each version, the linear
   program finds 1.2% of the total score that the greedy rule misses.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| P1 | Medium | **Some budget rows have intervals below zero,** including 5%, 10% and 15%, and the step from 30% to 60%. They are tempting to quote. They come from the same customers as L13's top tenth, so they aren't new evidence, and they are a few of many comparisons | Never quoted as findings (D116, D128) |
| P2 | **High (forward)** | **The plan for Phase 8 promises an "expected incremental value per customer"** in the targeting list, and the README's diagram shows it. L13 says that the scores can't support that | D129. The diagram is corrected |
| P3 | Low | A Phase 6 test rewrote the committed charts whenever the tests ran, which could have blocked `make policy` | Fixed in this pull request |
| P4 | Low | CI now takes about 9 minutes | Accepted. If Phase 8 pushes it past 15, split the slow tests into their own job |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D127 | **Pull request 8 is accepted; Phase 7 closes when it is merged,** once CI is green | Accepted |
| D128 | **How Phase 7 is quoted:** "no evidence that choosing the email per customer helps", with its interval; and the share really emailed at each budget. Values by budget are shown in the report, never quoted as findings | Accepted |
| D129 | **Phase 8 shows no money per customer.** The targeting list holds the decision, the email and the rank. The "what if" API answers only from the measured budgets in `decision_policy.json`, with intervals and the verdict, and never fills in between them | Accepted |

## Next

Pull request 9, Phases 8 and 9: deployment and monitoring (5 hours). It starts with a brief.
