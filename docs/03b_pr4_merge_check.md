# P02 Uplift Targeting — Pull request 4 merge check (Phases 2–3 closed)

*21 December 2026. Manager. Checked: `feature/phase2-data` at `af823f3`, the five merge conditions in
[review 03a](03a_manager_review_pr4.md) only. The twelve changed files are byte-identical to the ones the engineer
tested. On a fresh clone, lint and 170 unit tests pass on Python 3.10 and 3.13, every slow test passes, `make folds`
matches all five SHA-256 values, and ADR 0003 is unchanged. I couldn't read GitHub's CI page; the owner confirms it.*

## Verdict

**Approved to merge once CI is green.** Phases 2 and 3 close with the merge.

| Merge condition (review 03a) | Result |
| --- | --- |
| R1's fault fails the gate, and the real data passes all four tests | Met. The new shuffle test catches the fault that kept the averages (slow test, about 90 seconds); the real data passes with p > 0.10 |
| R2–R4 fixed, each with a test | Met. Each new test failed on the old code; six planted code faults were all caught |
| ADR 0004 approved by the owner, and its Status says so | Met in the ADR (`af823f3`). The owner confirms the comment is on the pull request |
| README, limitations and the two version bumps | Met: Phases 2–3 ✅, L3 reworded, L8 added, Actions v7 |
| CI green on Python 3.10 and 3.13 | Owner confirms |

**One change from my brief, accepted.** The shuffle test's exact p-value moves between scikit-learn versions (0.368 on
1.10, 0.348 on 1.5). The report shows "> 0.10" above 0.10 and the exact value below it, where the verdict could turn,
so the report stays byte-identical across machines.

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D72 | **Pull request 4 is accepted; Phases 2 and 3 close when it is merged.** Carried to later pull requests: D70 (pull request 5) and D71 (pull request 7) | Accepted |
| D73 | **The report shows the shuffle test's p-value as "> 0.10" above 0.10,** and exactly below it | Accepted |

## Next

Pull request 5, the baselines (Phase 4, about 3 hours), on `feature/phase4-baselines` from the new `main`. It starts
with D70, the tighter leak guard, before any model is fitted.
