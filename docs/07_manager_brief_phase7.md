# P02 Uplift Targeting — Phase 7 brief (pull request 8)

*23 December 2026. Manager. Reviewed: `main` at `f259698` (the merge of pull request #7), the evaluation report and the code
Phase 7 builds on. I built a throwaway version of this phase to test the brief. **It ran only on shuffled outcomes and
invented scores.** That code isn't in the repo. Next decision: D127.*

## Verdict

**Phase 6 is closed, and Phase 7 can start now.** `main` is identical to the approved commit. This phase builds the part that
turns scores into decisions: who gets an email, which email, and what a bigger budget would buy.

**It is a demonstration.** The uplift policy failed its test, and nothing here can change that (D115, D117).

| Phase | Status |
| --- | --- |
| 0–6 | ✅ Closed. Verdict: FAIL |
| **7 · Decision layer** | **Starts now. 4 hours** |
| 8–10 | Not started |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| W1 | **High** | **Choosing an email per customer means new models on data already judged.** Without fixed rules, it becomes a second try at passing | [ADR 0005](decisions/0005-decision-layer.md): rules set now, no selection, one run, descriptive only (D120) |
| W2 | **High** | **The obvious comparison is misleading.** The men's email did better on average, so "choice" can look good just by sending it more often | Compare with the *same customers* getting a random email, and show "men's for all" beside it (D121) |
| W3 | Medium | **The plan's optimiser is too slow.** As a whole-number problem, 64,000 customers took 166 seconds. As a linear program, a problem of the same size and shape took 4, and every answer was still a whole number | Use SciPy's linear solver. PuLP and OR-Tools aren't needed (D122) |
| W4 | Medium | **Ranking is exact until each email has its own limit.** With such limits, a simple greedy rule lost 1.2% of the total score in my test | Rank when there are no limits; use the solver when there are (D122) |
| W5 | Medium | **Many customers have equal scores,** so with limits the solver can pick different customers on different machines | The solver's list is never valued on outcomes; it only shows that the optimiser works (D122) |
| W6 | Medium | **Doubling the budget doesn't double the emails.** The guardrail stops the judged policy at about 40% of customers, even with a 60% budget | The simulator shows the share really emailed beside every budget |
| W7 | Low | The bootstrap code handles two groups; this analysis needs three (D57) | Extend it, and prove that the old results don't change |

## What to expect

**Probably no clear answer on the choice of email.** The main comparison can detect about $0.023 per customer. That is close
to the size of the effects seen so far, so expect an interval that includes zero.

## Decisions

All set before any per-email model met a real outcome.

| ID | Decision | Status |
| --- | --- | --- |
| D119 | **Phase 6 is closed,** with #7 merged at `f259698`. Pull request 8 uses `feature/phase7-decision-layer` | Accepted |
| D120 | **ADR 0005 fixes both analyses before they run.** Per-email scores come from S-learners on row G4, the candidate chosen most often in Phase 5, with no selection. This was planned in D02 and D35, so it isn't the "new idea" that D115 rules out | Owner approves on the pull request |
| D121 | **The main per-email comparison is *choice* minus *same customers, random email*** | Owner approves with ADR 0005 |
| D122 | **The optimiser ranks when there are no per-email limits, and otherwise solves a linear program with SciPy.** Results under limits are never valued on outcomes | Accepted |
| D123 | **The simulator covers budgets from 5% to 60% at both discounts,** and must reproduce the values already in `evaluation.json` | Owner approves with ADR 0005 |
| D124 | **`make policy` runs once,** saves `reports/decision_policy.json`, and the report is built from that file (as D108) | Accepted |
| D125 | **The report uses numbers and intervals only:** no "beats", "earns" or "better" anywhere (extends D111). Its first line says that the policy failed its test | Accepted |
| D126 | **No customer list is produced in this phase.** Phase 8 does that, with the warning from D117 on every list | Accepted |

## Instructions: owner (10 minutes)

The three files are already in your `docs/` folder. **Read ADR 0005 first** (2 minutes). Posting the comment below is your
approval, so change the wording if you disagree with anything.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
gh run list --branch main --limit 1              # must be green
git switch -c feature/phase7-decision-layer      # brings the new files along
git add docs/07_manager_brief_phase7.md docs/decisions/0005-decision-layer.md docs/decision_log.md
git commit -m "Phase 7 manager brief and ADR 0005 (D119-D126)"
git push -u origin feature/phase7-decision-layer
gh pr create --draft --base main --title "Phase 7: decision layer" --body "Brief: docs/07_manager_brief_phase7.md"
gh pr comment --body "Owner: ADR 0005 approved as written (D120, D121, D123)."

tar czf ~/Documents/uplift-outputs-after-judging.tgz outputs    # if you haven't yet; then copy it off this Mac
```

## Instructions: engineer

**The rule for this phase: no per-email score meets a real outcome until `make policy`.** Make one commit per step, tests
first.

### Step 1 · The optimiser (50 min)

`policy/optimise.py`. Input: one score per customer and email, a budget, and optional limits per email. Output: one decision
per customer (none, men's or women's).

1. No limits: take each customer's best email, rank with `rank_order`, and stop at the budget or at zero.
2. With limits: a linear program (`scipy.optimize.linprog`, method `highs-ds`). Refuse any answer that isn't whole.

*Tests:* the two methods give the same total when there are no limits; small cases match a brute-force search; the budget,
the limits, "at most one email" and "never at or below zero" always hold; a case where greedy loses to the solver; 64,000
customers in under a minute (`slow`).

### Step 2 · Per-email scores and values (1 h)

`policy/per_email.py`, following ADR 0005 §2–4.

1. Extend `paired_bootstrap` with optional groups. The default must give the old results exactly: `make baselines` leaves its
   report unchanged.
2. Run the shuffle test on men's against women's customers. A failure stops everything per email.
3. Fit the scores and the three outcome models. Hide the held-out fold's outcomes first, and check the rows used.

*Tests:* scrambling a fold's outcomes doesn't change its scores. "Email everyone the men's" with IPW equals the difference in
means. When each email works on a different planted group, *choice* wins the main comparison; with the two scores swapped, it
doesn't. The three arms are resampled separately.

### Step 3 · The budget simulator (30 min)

`policy/simulator.py`, following ADR 0005 §5. Reuse `load_run`, `fit_response` and `fit_no_discount`, so that the leak guard
and the hashes are checked again. **Refuse to save anything if a value differs from `evaluation.json` by more than 1e-9.**

### Step 4 · Rehearse (30 min)

`make policy-rehearsal`: shuffled outcomes and invented scores, as in Phase 6. Each number must be within 0.0005 of mine:

| Rehearsal, AIPW, 30% budget | Value |
| --- | ---: |
| Choice | −0.0176 [−0.0565, +0.0192] |
| Choice − same customers, random email | +0.0074 [−0.0091, +0.0232] |
| Choice − same customers, men's | −0.0062 [−0.0249, +0.0114] |
| Choice − same customers, women's | +0.0209 [−0.0065, +0.0465] |
| Choice − random customers, random email | −0.0043 [−0.0376, +0.0272] |
| Choice − judged policy (invented scores) | +0.0057 [−0.0390, +0.0493] |
| Choice − same customers, random email (IPW) | +0.0062 [−0.0103, +0.0220] |

| Rehearsal, simulator | 10% discount | No discount |
| --- | ---: | ---: |
| 5% budget | +0.0028 [−0.0039, +0.0096] | −0.0021 [−0.0151, +0.0091] |
| 40% budget | −0.0247 [−0.0616, +0.0089] | +0.0274 [−0.0130, +0.0638] |
| 60% budget | −0.0223 [−0.0623, +0.0165] | +0.0414 [−0.0061, +0.0887] |
| From 30% to 60% | +0.0023 [−0.0201, +0.0226] | +0.0333 [+0.0029, +0.0624] |

In the rehearsal, 30% are emailed under *choice*, and 65.4% of those get the men's email. The bootstrap streams go to the
groups in the order none, men's, women's.

### Step 5 · The run (20 min)

When the rehearsal matches on the owner's Mac and CI is green, the owner runs `make policy` once from a clean tree. The JSON
and the report are committed before they are discussed (as D114).

### Step 6 · The report and documents (50 min)

`reports/decision_policy.md`, built from the JSON:

1. **First line:** the policy failed its test, and this report shows how decisions would be made, not that they pay.
2. The budget table: budget, share really emailed, value and interval, random targeting beside it, at both discounts. Then
   the answer to "if the budget doubles".
3. Which email: ADR 0005's comparisons, and how often each email is chosen.
4. The optimiser: ranking against the solver, and what the limits cost, as a share of the total score.

Update `README.md` (Phase 7 to ✅, SciPy in place of PuLP and OR-Tools), the model card's status and `limitations.md`.

**Budget: 4 hours** (D33). If it runs over, cut the chart first, if you made one, then the comparison with the women's email.
Never cut the leak test, the match with `evaluation.json` or the rehearsal.

## Stop and ask me if

- a rehearsal number is outside the tolerance, or the simulator doesn't match `evaluation.json`;
- the shuffle test fails;
- the baselines report changes;
- you want to try another learner, budget rule or comparison after seeing a result. The answer is no.

## Phase 7 is done when

- [ ] The owner approved ADR 0005 before `make policy` ran
- [ ] The optimiser matches brute force, and respects every limit
- [ ] The rehearsal matches on the Mac, and the simulator matches `evaluation.json`
- [ ] `make policy` ran once, and its files were committed together
- [ ] The report's first line says that the policy failed its test, and a test bans strong words
- [ ] README, model card and limitations are updated, and CI is green on Python 3.10 and 3.13

Then comes pull request 9: deployment and monitoring (5 hours).
