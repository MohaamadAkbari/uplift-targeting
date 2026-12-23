# P02 Uplift Targeting — Pull request 5 final review (Phase 4)

*22 December 2026. Manager. Reviewed: pull request #5, `feature/phase4-baselines` at `e955e3c`, from a fresh clone with a
clean install. 24 files changed; the branch is up to date with `main` and has no conflicts. I couldn't read GitHub's CI
page; the owner confirms it. The same assistant wrote and reviewed this code, so the evidence below is tests, planted
faults and recomputed numbers, not a second opinion. Next decision: D88.*

## Verdict

**Approved to merge once CI is green on Python 3.10 and 3.13.** Phase 4 closes with the merge.

| Phase 4 is done when | Result |
| --- | --- |
| The guard refuses empty, partial and wrong-customer logs | Met, with unknown roles, bad row numbers and shared model IDs added (D81) |
| The behavioural leak test passes | Met in all five folds; every planted leak was caught |
| `make baselines` is byte-identical and matches the brief's table | Met on Intel and on the owner's Mac |
| No uplift learner in the pull request | Met: none is fitted or imported |
| The wording follows D80 | Met; the words come from the intervals, in code |
| README, L9 and L10 | Met. L9's and the README's numbers match the report |
| CI green on Python 3.10 and 3.13 | Owner confirms. Locally, 315 unit tests pass on both, and all 8 slow tests pass |

ADR 0003 and the `configs/` folder are unchanged.

## What Phase 4 found

At the 30% budget, emailing the likeliest buyers has an estimated profit of −$0.031 per customer [−0.076, +0.010]. Random
targeting has −$0.015 [−0.032, +0.001]. There is no evidence of a difference between them, at any budget.

## Finding for pull request 7

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| W1 | Medium | **The judge's `preflight` checks one set of logs, as uplift logs.** Gate 1 compares two policies, so a leak in the response model would affect the verdict without being checked. Nothing is judged yet, so it does no harm today | `preflight` also checks the response logs, with `eligible=emailed` and their own model IDs (D87) |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D86 | **Pull request 5 is accepted; Phase 4 closes when it is merged.** Carried to pull request 7: D71, D85 and D87 | Accepted |
| D87 | **The judge checks both sets of selection logs before computing anything:** the uplift logs and the response logs | Accepted |

## Next

Pull request 6, Phase 5: the uplift learners and nested selection (7 hours). It starts with a brief, and with timing one
fold's inner selection before anything is scored (ADR 0003, D55). **Forbidden until `make judge`:** combining any uplift
learner's outer scores with Γ, in any summary.
