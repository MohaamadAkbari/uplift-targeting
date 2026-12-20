# P02 Uplift Targeting — Phase 1 step 1 manager review (ML formulation)

*19 December 2026. Manager. Reviewed: `docs/02_ml_formulation.md` and decision log sections E–F, as saved on the
owner's Mac. GitHub's `feature/phase1-formulation` is at `ff121bd`, which holds only the completion plan. Facts in
the formulation were re-checked on the Hillstrom file. Next decision: D43.*

## Verdict

**Accepted. No changes to the formulation.** It is precise where it matters. It defines one per-customer quantity
(Γ_i) and builds every business and ML metric on it, so the Qini curve and the profit number can't disagree. It
catches the dataset's real leakage trap: `mens` and `womens` are past purchases, not the emails. It keeps every
protocol choice out, for ADR 0003. Every data fact checks out:
- 42,694 emailed is 0.6671 of 64,000.
- Each `history_segment` bin sits inside its label.
- No customer has both `mens` and `womens` at 0.
- Spend is above zero exactly when a customer converted.
- τ at 0% equals τ at 10% plus 0.10 × E[spend(1) | x].

Two gaps are left for ADR 0003 to close (F1, F2). They are recorded as D43–D44 so step 2 starts from a decision, not
a question.

**The work isn't on GitHub yet.** `02_ml_formulation.md` and the updated `decision_log.md` are on the Mac only. See
the owner instructions below.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| F1 | Medium | **D41 doesn't say how much is refit for the 0% case.** Rerunning nested selection at 0% doubles the most expensive step, and it lets the 0% result pick different learners, which mixes two effects | D43: the 0% case refits **the configurations selected at 10%**, fold by fold, with no reselection. The outcome models for AIPW are refit at 0% too. ADR 0003 states this |
| F2 | Medium | **"Must also beat random and email-everyone" (D09, §8) has no test.** Does it need its own interval above zero, or just a higher point estimate? Left open, it gets decided after the results are seen | D44: only the response-model comparison needs a 95% interval above zero (the D09 verdict). Random and email-everyone need a **higher point estimate**, with their paired intervals reported. ADR 0003 states this |
| F3 | Low | The README still has G4: stale "Open decisions" and "tuned on validation Qini" | PR 3, step 5, as planned |
| F4 | Low | Phase 0's loose ends G2–G3 are still open on GitHub: `feature/phase0-problem` exists, and Dependabot's #1 is still on `5a93c43` | Owner commands below |
| F5 | Note | D33–D38 still await the owner's confirmation. ADR 0003 can't be accepted without D34–D36 | Owner confirms below |

What the engineer did well:
- Checked `history_segment` against `history` before dropping it, rather than assuming.
- Chose propensities (D40) so that a known number is reproduced exactly, which gives step 3 a free test.
- Wrote the leakage rule as a test to build, not a reminder.

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| — | **D39–D42 accepted as written** (drop `history_segment`; observed arm shares as propensities; refit for the 0% discount; all 64,000 eligible) | Accepted |
| D43 | **The 0% discount sensitivity refits the configurations selected at 10%, fold by fold**, including the AIPW outcome models. There is no reselection. It answers "what if the discount went away?" for the same system | Accepted, for ADR 0003 |
| D44 | **The D09 verdict needs only the response-model comparison's 95% interval above zero.** Against random and email-everyone, the uplift policy needs a higher point estimate; their paired intervals are reported | Proposed, owner confirms with ADR 0003 |

## Instructions

### Owner: put Step 1 on GitHub (5 minutes)

The engineer saved files straight into `docs/`. Commit them, and this review, then push:

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git checkout feature/phase1-formulation
git status        # expect: modified decision_log.md; new 02_ml_formulation.md, 02a_manager_review_phase1_step1.md
git add docs/02_ml_formulation.md docs/decision_log.md docs/02a_manager_review_phase1_step1.md
git commit -m "Phase 1 step 1: ML formulation (D39-D42); manager review (D43-D44)"
git push
```

If the pre-commit hooks change a file and stop the commit, run `git add` and `git commit` again.

### Owner: Phase 0 loose ends (if not done yet)

```bash
gh pr edit 2 --title "Phase 0: problem brief, economics, preliminary check" --body-file docs/01_problem_brief.md
git push origin --delete feature/phase0-problem
gh pr comment 1 --body "@dependabot recreate"
```

### Owner: confirm decisions

Reply in chat: **"D33–D38 and D44 confirmed"**, or name the ones to change. The engineer needs D34–D36 and D44 to
write ADR 0003.

### Engineer: Step 2, ADR 0003 (`docs/decisions/0003-evaluation-protocol.md`)

Write it after the owner confirms. Use ADR 0002's five points, D34–D36 and D43–D44, plus:

1. **Outer folds:** 5, stratified by arm (3 levels) × conversion, seed 0. Seeds 1–4 for the stability report only.
2. **Nested selection:** 3 inner folds per outer training fold, with the same stratification. The criterion is the
   inner Qini coefficient on profit from AIPW pseudo-outcomes. The AIPW outcome models are fitted **inside the inner
   training folds**, never on the inner validation fold. Ties go to the simpler learner. Grids are at most 6 settings
   per learner (the grids themselves are listed in PR 6, before it runs).
3. **Outer AIPW outcome models:** fitted on each outer training fold, then applied to its held-out customers. One
   fixed LightGBM configuration, written in the ADR, not tuned. The scored learner and μ̂ never see the customer they
   score.
4. **The bootstrap:** 2,000 resamples of customers, stratified by arm, seed 0. Resample the Γ_i and the policies'
   decisions together, so every comparison is paired. Report the 2.5th and 97.5th percentiles of each difference.
5. **Gate order:** (1) the D09 verdict; (2) random and email-everyone, by D44; (3) the same on conversions; (4) the 0%
   discount (D43) and the 10/20/50% budgets; (5) the seed 1–4 spread.
6. **The freeze:** the ADR is accepted on the pull request before PR 6 runs any learner. Its commit hash is written
   in the header of `reports/evaluation.md`.
7. **The leak guard** (what step 4 builds): the judging run reads a selection log per outer fold and refuses to run
   if any index used for selection or fitting falls in that fold's held-out set.

Then steps 3–5 of PR 3 as planned: `evaluate/policy_value.py` with its tests (including the −$0.046 reproduction
under D40), the leak guard and its test first, and the README fix (F3). Open the pull request when all five are done.

## Step 1 is done when

- [x] `docs/02_ml_formulation.md` defines the estimands, outcomes, features, policies, value and metrics
- [x] D39–D42 logged; D43–D44 added by this review
- [ ] Committed and pushed to `feature/phase1-formulation` (owner, above)
