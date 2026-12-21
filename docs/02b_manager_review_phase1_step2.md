# P02 Uplift Targeting — Phase 1 step 2 manager review (ADR 0003)

*20 December 2026. Manager. Reviewed: `docs/decisions/0003-evaluation-protocol.md` and decision log section H, at
`b01fb13` on `feature/phase1-formulation`. No model has been fitted, and nothing here comes from a result. Next
decision: D52.*

## Verdict

**Strong protocol, not ready to freeze. One High finding changes what a "pass" means, and two Medium findings close
holes in the rules.** The ADR does the hard things right:
- It settles every point ADR 0002 left open, and adds none of its own.
- It fixes the grids before anyone sees a baseline (D49).
- It ranks within folds, which a pooled ranking would have got wrong (D47).
- It puts the safeguards in code, not in promises (D51).
- It caught that class transformation needs reweighting when two-thirds of customers were emailed.

Fix F1–F5 in the ADR, on the same branch, before the freeze. That is about an hour. F1 needs the owner's answer.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| F1 | **High** | **The uplift policy can pass by emailing almost no one.** Emailing everyone doesn't pay (−$0.046), and the response policy emails mostly sure things, so its ΔV̂ is likely negative. The guardrail lets the uplift policy stop wherever τ̂ ≤ 0. A policy that emails 0.5% of customers has ΔV̂ ≈ 0, which can beat a negative response policy with an interval above zero. Gate 1 would then read "PASS" while the claim "uplift targeting earns more" rests on doing nothing. Abstaining is a real business result, but it must not be reported as a targeting win | D52: gate 1 keeps its test. **The result line always shows (a) the share of customers emailed and (b) ΔV̂(uplift) against emailing no one, with its paired interval.** If the uplift policy emails under 5% of customers, the result reads **"PASS by abstention"**, not "PASS". The claim "targeting earns incremental profit" is made only if (b)'s interval is above zero. Owner confirms (D09 is the owner's) |
| F2 | Medium | **The one-standard-error rule uses an unpaired error, so it will nearly always pick the simplest model.** All 42 candidates are scored on the same 3 inner folds. A fold with a few large baskets raises or lowers *every* candidate's Qini together. The standard deviation of each candidate's own 3 scores includes that shared swing, which is mostly noise, so most candidates fall "within one SE" and the S-learner on G1 wins by default. An S-learner with shallow, heavily regularised trees often never splits on T, gives τ̂ ≈ 0 everywhere, and leads straight into F1 | D53 (amends D45): **compare each candidate with the best on paired differences.** A candidate is within one SE if mean(Q_c − Q_best) ≥ −sd(Q_c − Q_best)/√3, using the three per-fold differences. Then choose the simplest, as before. The selection log records each candidate's paired difference and SE |
| F3 | Medium | **"Run once" can be bypassed by cloning.** The marker `outputs/judge_seed0.done` lives in `outputs/`, which `.gitignore` excludes, so a fresh clone or `make clean` deletes it and the judge reruns silently | D54 (amends D51): **the marker is the committed report.** `make judge` refuses if `reports/evaluation.md` is tracked by git, unless it is given `--rerun-reason`. A rerun also writes its reason into the report's header |
| F4 | Low | **§10 forbids looking at "outer Γ", but pull request 5 needs it.** Baseline values are averages of outer Γ | Reword §10: outer Γ and baseline values may be computed and read. What is forbidden is combining any **uplift learner's outer τ̂** with Γ (a policy value, a Qini curve or a decile table) before `make judge` |
| F5 | Low | **The compute fallback can still fail.** Cutting the causal forest grid to 3 rows may not bring five seeds under 2 hours on a laptop. Each forest is 500 trees on about 34,000 rows, fitted 45 times per seed even after the cut | D55: a second fixed step. If the cut grid still exceeds 2 hours, seeds 1–4 (stability only) use `n_estimators=200` for the forest. **Seed 0 never changes after its timing run.** Both steps are applied, and recorded, before seed 0's outer scores exist |
| F6 | Note | EconML's `CausalForestDML` estimates the propensity unless it is given one | For pull request 6: pass `discrete_treatment=True` and a small classifier that always predicts e = 0.6671 (D40), not one fitted per fold |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| — | **D46–D50 accepted as written** (response model by inner log-loss; within-fold budgets; the conversion gate on the same policies; grids fixed in the ADR; fixed μ̂) | Accepted |
| D52 | **The result line reports the share emailed and ΔV̂(uplift) against emailing no one, with its paired interval.** Under 5% emailed, the verdict reads "PASS by abstention". "Targeting earns incremental profit" is claimed only if that interval is above zero | Proposed: **owner confirms** |
| D53 | **The one-standard-error rule uses paired differences against the best candidate** (amends D45) | Accepted |
| D54 | **The committed `reports/evaluation.md` is the run-once marker;** a rerun needs `--rerun-reason`, which is written into the report (amends D51) | Accepted |
| D55 | **The compute fallback has two fixed steps** (the forest grid cut to 3 rows; then 200 trees for seeds 1–4 only), both settled before seed 0's outer scores exist | Accepted |

## Instructions

### Owner (2 minutes)

The branch is pushed (`b01fb13`). Answer one question in chat:

> **D52:** if the uplift model's best move is to email almost no one, should the report call that "PASS by abstention"
> and make the "targeting earns money" claim only when emailing beats doing nothing? **Yes / change it.**

Commit this review now:

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git add docs/02b_manager_review_phase1_step2.md docs/decision_log.md
git commit -m "Phase 1 step 2 manager review (D52-D55)"
git push
```

### Engineer: amend ADR 0003 (about 1 hour), after the owner answers D52

1. **F1:** in §9, add gate 1b, "ΔV̂(uplift) against emailing no one: reported with its paired interval; makes the
   earns-money claim when the interval is above zero". Rewrite the result-line rule per D52. Add the share emailed to
   every gate's table.
2. **F2:** in §3 step 4, replace the SE with D53's paired rule, and add the paired differences to the selection log.
3. **F3:** in §10, replace the `.done` marker with D54.
4. **F4:** reword §10's last bullet as in the table above.
5. **F5:** in Consequences, add D55's second step.
6. **F6:** one line in §4's causal forest row on the fixed propensity.
7. Mark D45 and D51 "Amended by D53/D54" in the decision log, and set D46–D50 and D53–D55 to Accepted. Run
   `make check`. Commit and push.

Then PR 3's steps 3–5, as planned. When they are done, open the pull request. The owner's approval of it is the
freeze: its last commit writes the ADR's SHA-256 to `configs/protocol_freeze.yaml`.

## Step 2 is done when

- [ ] The owner answers D52
- [ ] ADR 0003 amended for F1–F6; decision log statuses updated; pushed
- [ ] The freeze happens at the end of PR 3, not before
