# P02 Uplift Targeting — Phase 6 brief (pull request 7)

*23 December 2026. Manager. Reviewed: `main` at `2aa9e1a` (the merge of pull request #6) on a fresh clone, and the
official scores on the owner's Mac. I built a throwaway judge to test this brief. **It ran only on shuffled outcomes and
invented scores: no real uplift score has met a real outcome.** That code isn't in the repo. I couldn't read GitHub's CI
page; the owner confirms it. Next decision: D113.*

## Verdict

**Phase 5 is closed, and Phase 6 can start now.** This phase answers the project's main question, once: does targeting
by uplift earn more profit than emailing the likeliest buyers? The code is written and rehearsed first. **`make judge`
waits for my go.**

| Phase | Status |
| --- | --- |
| 0–5 | ✅ Closed |
| **6 · Judging run and evaluation** | **Starts now. 4 hours** |
| 7–10 | Not started |

## What I checked

| Check | Result |
| --- | --- |
| Lint and unit tests, fresh clone, Python 3.13 | Pass |
| The five score files on the Mac against `configs/scores.yaml` | All match |
| The 25 selection logs: leak guard, and each choice recomputed | All pass |
| `reports/experiments.md` and `reports/baselines.md`, rebuilt on Intel | Byte-identical |
| ADR 0003 against its frozen SHA-256 | Matches |
| Seed 0's full selection, rerun on Intel | Same five choices, but a different hash (Y1) |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| Y1 | Medium | **Only the Mac's files can pass the hash check.** On Intel, 31 of the 320,000 scores differ in the last binary digit, so four of the five hashes differ. With the same choices, not one email decision changes at the 30% budget | Keep the backup (05a, X3). If the files were ever lost, a rebuild should give the same decisions but would need a logged decision |
| Y2 | **High** | **`preflight` isn't enough for the judge.** It checks one seed and one set of logs. It doesn't check the scores' hashes, the response model's logs or the library versions, and it trusts the data it is given (D71, D87, D94) | Step 1 |
| Y3 | **High** | **The run-once rule has a gap.** The marker is the *committed* report (D54). Delete an uncommitted report, and the judge would run again with no trace | A start record, and one committed file of numbers (D108) |
| Y4 | Medium | **The leak guard would refuse an honest 0% discount log.** It needs rows for selection, but D103's refit selects nothing | Take those rows from the fold's official log, whose selection made the choice (D109) |
| Y5 | Medium | **Calibration on profit makes no sense in seed 0's fold 4.** It chose class transformation, whose score is a change in the purchase rate, not dollars | Leave that fold out of the calibration table, and say so (D110) |
| Y6 | Medium | **Pure noise can look like a finding.** In my rehearsal, invented scores differed "significantly" from random targeting in 3 of the comparisons | Only the main gates get words like "beats" (D111) |
| Y7 | Medium | **ADR 0003's result line doesn't say what to write when gate 1 passes and gate 2 fails,** or how to word a FAIL | Fixed now, before any result (D112) |
| Y8 | Note | At a 0% discount, fold 4's scores don't change, because class transformation learns from purchases only | Say so beside the 0% table |

## What to expect

**The verdict will probably be FAIL.** In the rehearsal, gate 1's interval was about ±$0.032. The uplift policy would
need to beat the response model by about **$0.046 per customer** to have an 80% chance of passing. That is close to what
emailing everyone changes, in size. The real run will differ somewhat.

A FAIL is a valid finding (ADR 0002). It means "this data can't show a gain", unless the whole interval is below zero.
**Nothing is retuned after it.**

## Decisions

All set before any real uplift score met an outcome.

| ID | Decision | Status |
| --- | --- | --- |
| D104 | **Phase 5 is closed,** with #6 merged at `2aa9e1a`. Pull request 7 uses `feature/phase6-evaluation` | Accepted |
| D105 | **The judge's code is reviewed before it runs.** `make judge` needs the manager's written go. This adds one check to D33's single review, because this run can't be repeated | Accepted |
| D106 | **A rehearsal comes first:** the same code on shuffled outcomes and invented scores. It must match the table in step 3 within 0.0005 (0.005 for conversions, in points). It can't read the official scores | Accepted |
| D107 | **The judge proves its set-up before it values any uplift score.** It rebuilds `reports/baselines.md` byte for byte, and refuses if the library versions differ from `configs/scores.yaml` | Accepted |
| D108 | **The judge saves its numbers once, in `reports/evaluation.json`, and prints none.** The report and charts are built from that file, so fixing a sentence isn't a second judging run. A crash before the file exists may be restarted on the same commit. Both files are committed together | Accepted |
| D109 | **0% discount logs:** the selection rows come from the fold's official log; the refit and outcome-model rows come from the new fits. **Sensitivities change one setting at a time:** the 0% discount at a 30% budget, and the other budgets at a 10% discount | Accepted |
| D110 | **Calibration uses deciles made inside each fold, and only the folds scored in dollars** (0–3 in seed 0) | Accepted |
| D111 | **"Beats", "earns", "loses" and similar words are for gates 1, 1b, 2 and 3 at the main settings.** Sensitivities, seeds, deciles and curves get numbers and intervals only (narrows D80) | Accepted |
| D112 | **The wording around the result line** is fixed in step 4 | Accepted |

## Instructions: owner (10 minutes)

This brief and the updated decision log are already in your `docs/` folder. Copy the backup to another disk or a cloud
folder afterwards: a copy on the same Mac doesn't protect you from losing the Mac.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
git switch -c feature/phase6-evaluation          # brings the two changed files along
git add docs/06_manager_brief_phase6.md docs/decision_log.md
git commit -m "Phase 6 manager brief (D104-D112)"
git push -u origin feature/phase6-evaluation
gh pr create --draft --base main --title "Phase 6: judging run and evaluation" --body "Brief: docs/06_manager_brief_phase6.md"

tar czf ~/Documents/uplift-outputs-2026-12-23.tgz outputs    # the backup

gh run list --branch main --limit 3              # is main green after the merge?
git branch -d feature/phase5-models && git push origin --delete feature/phase5-models
```

**Until the judge has run: don't upgrade Python or any library, and don't run `make judge`.** You have no other decision
to make now.

## Instructions: engineer

**The rule for this phase: until `make judge`, no real uplift score meets an outcome, not even in a test or a quick look.**

Make one commit per step. Write each step's tests first.

### Step 1 · The checks (45 min)

`evaluate/judge.py`. The judge runs these in order, and values nothing until all have passed:

1. Clean tree; the package in use is this one; library versions match `configs/scores.yaml` (D107).
2. ADR 0003 is frozen, and the judge hasn't run already.
3. It loads and verifies the data file itself, from the repository root (D71).
4. For **each of the five seeds**: the folds, the scores' SHA-256 and the uplift logs.
5. It writes the start record, `outputs/judge/run.json` (commit and versions), as `make uplift` does.
6. It fits the response model for all five seeds, saves the logs, reads them back and checks them with
   `eligible=emailed` (D87). These fits also give the outcome models for profit, conversions and the 0% discount.
7. It makes the 0% scores and the capped-spend outcome models (step 2), and checks their rows.
8. It rebuilds the baselines report from seed 0 and compares it with the committed file (D107).

*Tests:* each check refuses its own planted fault. Include one changed score, a doubled spend column, a held-out row in a
response log, a wrong library version, a second run, and a missing seed. **Also test that no policy value is computed when
any check fails.**

### Step 2 · The extra fits (30 min)

- **0% discount, seed 0 only:** for each fold, `refit` the choice from the official log, with `prepare` given
  `econ.with_discount(0.0)`. Model IDs look like `uplift-nodiscount-seed0-fold2-S-G2`. Logs go in
  `outputs/selection/no_discount/`, built as D109 says.
- **Capped spend (ADR 0004):** the cap is the constant 362.20. Refit the outcome models on capped profit, and refuse
  unless their rows equal the fold's `mu_fit` rows. Scores and policies don't change.

*Tests:* scrambling fold k's outcomes doesn't change fold k's 0% scores. A class transformation fold gives the same scores
at both discounts. The cap changes 28 buyers in the real file (a `slow` test; it uses no score).

### Step 3 · The numbers (50 min)

Build everything on `paired_bootstrap`; don't write a second bootstrap. Save to `reports/evaluation.json`:

| Part | Content |
| --- | --- |
| Gates 1 and 1b | AIPW, with IPW beside it; bootstrap seeds 1–4 for gate 1 (D85); share emailed; share of customers in both policies |
| Gates 2 and 3 | Against random and email-everyone; then the same policies on conversions |
| Gate 4 | Gates 1–3 at the 0% discount, and at budgets of 10, 20 and 50% |
| Gate 5 | Gate 1 for seeds 1–4: the spread, and how many of the five seeds pass |
| Capped spend | Gates 1 and 1b |
| Curves | Qini on profit and on conversions, uplift and response, with 95% bands; Qini coefficients with intervals; AUUC; uplift@k |
| Calibration | Ten deciles: mean score, mean Γ and its interval (D110) |

**A shortcut I tested:** with the ranking fixed, the Qini coefficient is a policy value with fractional weights. For each
customer, take 1 or 0 at each budget q (is the customer in the top q?), subtract q, and take the trapezoid area over the
grid. Pass those weights to `paired_bootstrap`. The estimate equals `qini_coefficient`.

**The rehearsal, `make judge-rehearsal`** (D106), writes to `outputs/rehearsal/` only:

- *Outcomes:* shuffled as in the Phase 5 brief, step 4 (permutation seed 12345), with `outer_folds(df, seed)`.
- *Scores for seed s:* `np.random.default_rng(1000 + s).normal(0, 0.05, 64_000)`.
- *0% scores:* the refits of step 2 on the shuffled data, with TO-G2, S-G3, S-G2, S-G2 and CT-G1 for folds 0–4.

It must give these numbers, for bootstrap seed 0 unless stated:

| Rehearsal, 30% budget unless stated | Uplift − response | Uplift alone |
| --- | ---: | ---: |
| Profit, AIPW | −0.0049 [−0.0368, +0.0271] | −0.0246 [−0.0579, +0.0066] |
| Profit, IPW | −0.0043 [−0.0358, +0.0279] | −0.0263 [−0.0598, +0.0051] |
| Profit, bootstrap seed 1 | −0.0049 [−0.0366, +0.0254] | −0.0246 [−0.0576, +0.0054] |
| Conversions, in points | −0.0648 [−0.1642, +0.0263] | +0.0731 [−0.0123, +0.1539] |
| 10% budget | −0.0047 [−0.0253, +0.0146] | −0.0067 [−0.0273, +0.0118] |
| 20% budget | −0.0217 [−0.0501, +0.0051] | −0.0329 [−0.0621, −0.0076] |
| 50% budget (49.5% emailed) | +0.0097 [−0.0290, +0.0466] | −0.0223 [−0.0623, +0.0165] |
| 0% discount | −0.0035 [−0.0400, +0.0306] | +0.0081 [−0.0287, +0.0409] |
| Capped spend | −0.0060 [−0.0365, +0.0258] | −0.0266 [−0.0592, +0.0034] |
| Seed 1 | +0.0216 [−0.0111, +0.0548] | +0.0012 [−0.0236, +0.0262] |
| Seed 4 | +0.0239 [−0.0120, +0.0606] | −0.0001 [−0.0320, +0.0295] |

The profit Qini coefficient is −0.0036 [−0.0203, +0.0128] for the invented scores and −0.0053 [−0.0207, +0.0107] for the
response model. These numbers are noise: they check the code, and say nothing about the project. My run took about 7
minutes on one core.

*Also test the direction* on a synthetic campaign with a strong planted effect: scores that find it must PASS, and the
same scores with the sign flipped must not.

### Step 4 · The report (45 min)

`make evaluation` builds `reports/evaluation.md` and two charts from `evaluation.json`. The header shows the commit and the
ADR's SHA-256. The result line follows ADR 0003 §9 exactly. Then these rules apply (D112):

| Case | The next sentence says |
| --- | --- |
| FAIL, interval includes zero | "No evidence of a difference between the two policies" |
| FAIL, interval below zero | "The response model earned more" |
| Any FAIL | The smallest difference this test could detect with 80% power: 2.8 × (interval width ÷ 3.92) |
| FAIL, but gate 1b is above zero | Give the number, and don't claim that targeting earns profit |
| PASS, but gate 2 fails | "But it doesn't beat [random targeting / emailing everyone]". The result line stays as it is |
| A bootstrap seed changes the outcome | "This verdict is borderline" (D85) |

Three more sentences are always there:

- The intervals don't cover the variation from refitting the models (ADR 0003 §8).
- Seeds 1–4 use the same 64,000 customers, so five passes wouldn't be five independent confirmations.
- The response model is a weak opponent (L10).

*Tests:* invented numbers for every row of the ADR's table and of the table above, checked word for word. **A rehearsal
report must say REHEARSAL in its first line.**

### Checkpoint · Stop here (D105)

Push, confirm that CI is green on Python 3.10 and 3.13, run the rehearsal on the Mac and send me its output. I review the
code, plant faults and compare the numbers. **Then I give the go, or a list of fixes.**

### Step 5 · The judging run (15 min, on the owner's Mac)

From a clean tree on the approved commit, plugged in and awake: `make judge`, then `make evaluation`. Commit
`evaluation.json`, `evaluation.md` and the charts straight away, **before discussing the result**.

### Step 6 · The documents (45 min)

- `docs/model_card.md`: intended use, data, the verdict with its interval, and limits L1–L11.
- `docs/limitations.md`: only what the run adds.
- `README.md`: the verdict becomes the first finding, pass or fail. Phase 6 to ✅.

**Budget: 4 hours** (D33). If it runs over, cut the uplift@k table and then the conversion chart. Never cut the checks, the
rehearsal or the wording tests.

## Stop and ask me if

- a rehearsal number is outside the tolerance;
- a check refuses something you believe is honest;
- something seems to need a change to ADR 0003 or ADR 0004;
- the judge crashes after `evaluation.json` exists, or you find a bug after the run;
- you want to see "roughly how it's doing". The answer is still no.

## Phase 6 is done when

- [ ] Every check refuses its planted fault, and those tests were written first
- [ ] The rehearsal matches my numbers on the Mac, and I have given the go in writing
- [ ] `make judge` has run once, and `evaluation.json` and `evaluation.md` were committed together
- [ ] The report's first line is the result line of ADR 0003 §9, pass or fail
- [ ] The model card, limitations and README are done, and CI is green on Python 3.10 and 3.13

Then comes pull request 8, the decision layer (4 hours). **It goes ahead whatever the verdict is,** but a FAIL changes what
it can claim.
