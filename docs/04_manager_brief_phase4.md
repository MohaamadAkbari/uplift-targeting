# P02 Uplift Targeting — Status review and Phase 4 brief (pull request 5)

*21 December 2026. Manager. Reviewed: `main` at `326bf49` and `feature/phase4-baselines` at `33fdaad`, on a clean clone
(Python 3.13). Lint and 170 unit tests pass, `make data` verifies, all five fold hashes match, and ADR 0003's SHA-256 is
the frozen one. I couldn't read GitHub's pull request or CI pages; the owner confirms them. I dry-ran every baseline.
No uplift learner was fitted. Next decision: D86.*

## Verdict

**Phases 2 and 3 are closed, and Phase 4 can start now.** The branch exists, but it holds only my merge-check note.
No Phase 4 code has been written.

**The dry run found no evidence that the response model earns money, or that it differs from random targeting.** At the
30% budget its estimated profit is −$0.031 per customer [−0.076, +0.010]. Random targeting's is −$0.015
[−0.032, +0.001].

| Phase | Status |
| --- | --- |
| 0–3 | ✅ Closed |
| **4 · Baselines** | **Starts now** |
| 5–10 | Not started. No uplift learner exists, and nothing has been judged |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| P1 | **High** | **The leak guard still accepts empty logs** (R5, confirmed on `main`). D70's fix is also incomplete: it checks only `refit` exactly, so a log listing one row for the other roles would pass | Step 1: every role must match its allowed rows exactly (D75) |
| P2 | Medium | **D70 would refuse an honest response model.** The response model doesn't use μ̂ to choose a grid row, so its `mu_fit` would be empty, which D70 forbids | `mu_fit` records the rows behind the outer μ̂ that builds fold k's Γ (D75) |
| P3 | Medium | **The two kinds of log could collide.** A response log named `seed0_fold0_response.json` matches the pattern the judge uses to load uplift logs, so the judge would stop with "more than one selection log" | Response logs get their own folder (D75) |
| P4 | Medium | **The unit tests can't fit a model in CI.** LightGBM is in the `uplift` extra, which CI doesn't install | Make it a main dependency (D74) |
| P5 | Medium | **ADR 0003 leaves two details of the one-standard-error rule open:** which standard deviation, and the sign for log-loss, where lower is better. A wrong sign would pick the worst grid row | Fixed in D76, before I ran anything |
| P6 | Note | **AIPW gives no variance gain here.** The standard deviation of Γ is $7.27 with AIPW and $7.26 with IPW. The features barely predict spend, so μ̂ has little to remove | AIPW stays primary: the protocol is frozen, and both are unbiased. Record it as L9 (D78) |
| P7 | Note, for PR 7 | **Gate 1 is hard to pass.** See "What this means for the verdict" | Nothing changes (D79) |

## What this means for the verdict

I estimated gate 1's precision using random 30% policies in place of the uplift policy. The answer depends on how many
customers the two policies share:

| Share of customers in both policies | Smallest difference that passes | Difference needed for 80% power |
| --- | ---: | ---: |
| 30% (unrelated rankings) | about $0.040 | about $0.058 |
| 50% | about $0.035 | about $0.050 |
| 70% | about $0.028 | about $0.039 |

If the response policy is really worth −$0.031, an uplift policy with an unrelated ranking must earn about **+$0.027
per customer** to have an 80% chance of passing. That is about $1,700 for this campaign. It is a rough guide: a real
uplift policy may pick bigger spenders, which would widen the interval.

**Doing nothing would not pass.** Emailing no one is worth $0.031 more than the response model [−0.010, +0.076], and
that interval includes zero. So the risk that worried us in D52, a pass by abstention, looks unlikely.

**Don't react to these numbers.** The response model looks best at a 20% budget (−$0.003), but the budget stays at 30%.
The target, the grids, the budgets and ADR 0003 don't change.

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D74 | **LightGBM becomes a main dependency.** Every fit uses `n_jobs=1` and `force_row_wise=True`. These are run settings: they don't change ADR 0003's model settings | Accepted |
| D75 | **Every role in a selection log must equal its allowed rows exactly** (extends D70). For uplift logs, all four roles are the fold's training rows. For response logs, `inner_fit`, `selection` and `refit` are the *emailed* training rows, and `mu_fit` is all training rows, from the outer μ̂. Response logs go in `outputs/selection/response/` | Accepted |
| D76 | **The one-standard-error rule uses the sample standard deviation (`ddof=1`).** For log-loss, a candidate qualifies if its mean loss minus the best one's is at most sd/√3. Log-loss is averaged over the emailed validation customers of each inner fold | Accepted. Set before the dry run |
| D77 | **The expected-spend sensitivity (D36) has no selection of its own:** a regressor of spend on emailed training customers, using the grid row chosen for the response model in that fold. "Email everyone" for each email quotes `preliminary_check.md`; it gets no new estimator until pull request 8 | Accepted. Set before the dry run |
| D78 | **AIPW stays the primary estimator** although it doesn't lower the variance here (P6) | Accepted |
| D79 | **The dry-run results change nothing** in the target, the budgets, the grids or the protocol | Accepted |
| D80 | **Wording rule for the report:** "loses", "beats" or "worse" only when the 95% interval excludes zero. Otherwise write "no evidence of a difference" and give the interval | Accepted |

## Amendment after step 1 (21 December 2026)

**Step 1 is accepted (`875d3e8`), and step 2 can start.** On a fresh clone, lint and 191 unit tests pass on Python 3.10
and 3.13, and ADR 0003 is unchanged. Attacking the guard with cases its tests don't cover found three gaps. No real log
exists yet, so none has done harm.

| # | Severity | Finding |
| --- | --- | --- |
| Q1 | Medium | **A role the guard doesn't know is ignored.** Held-out rows logged under `spend_fit` passed. Step 4 adds a model that could easily be logged that way: the expected-spend regressor |
| Q2 | Low | **A row number of 0.9 is read as row 0,** and passes |
| Q3 | Low | **Two folds can share a model ID.** The check that each score came from its own fold's model can't see a swap between them |

**Fix all three in one small commit before step 2 (D81, 15 minutes),** each with a test that fails first. Log the
expected-spend regressor's rows under `refit`, combined with the response model's, each row once.

## Amendment after step 3 (22 December 2026)

**Steps 1–3 are accepted (`3507bfc`), and step 4 can start after one small fix.** On a fresh clone, lint, 253 unit tests
and the 7 slow tests pass; the unit tests pass on Python 3.10 and 3.13. The real data gives the numbers in step 5's table.

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| T1 | Medium | **The order of the rows changes the outcome models,** because LightGBM samples rows by position. The same customers in another order moved a prediction by up to 0.07 standard deviations of the outcome on synthetic data. The log is sorted, so it can't show this. Our folds are already sorted, so today's numbers are right | Sort the rows before fitting (D82) |
| T2 | Low | **Columns in another order give wrong predictions without an error,** and a missing or infinite profit is accepted | Refuse both (D82) |
| T3 | **Medium, my brief's gap** | **Nothing checks for a leak between the inner folds.** The guard looks only at the outer held-out fold. A grid row scored on its own training customers would pass it, and the most flexible row would win | Two tests in step 4 (D83) |
| T4 | Note, for PR 6 | **The selection rule strongly prefers simple models.** In a simulation with two equally good candidates and 3 folds, it chose the simpler one 78% of the time. If the complex one was better by one standard deviation of the fold noise, it still chose the simpler one 39% of the time | Intended (D45) and frozen. Nothing changes. The logs store the best row beside the chosen one, so pull request 7 can report how often they differ |

**Fix T1 and T2 in one commit before step 4 (15 minutes),** with tests that fail first. The real-data numbers must not
change.

**Step 4, made precise:**

- `inner_fit` and `selection` list each customer once, combined across the three inner folds.
- `refit` combines the rows of the response model and the expected-spend regressor. `mu_fit` comes from
  `OutcomeModels.rows`; the three outcomes must give the same rows, or the run stops.
- The model ID names the model, seed, fold and grid row, for example `response-seed0-fold2-G1`.
- The function returns the response scores, the expected-spend scores, μ̂₀ and μ̂₁ for each outcome, and the model ID for
  each customer. Step 5 passes those IDs to `check_no_leak` as `score_model`.
- **Added tests (D83):** the two parts of every inner split share no customer; and one fold's 6 × 3 log-losses, computed
  again in the test with LightGBM directly, match the logged ones.

## Amendment after step 5 (22 December 2026)

**Steps 4 and 5 are accepted (`ac8c405`), and step 6 can start.** 315 unit tests pass on Python 3.10 and 3.13, with 97%
test coverage. The owner's Mac rebuilt the report byte-identical, so the ARM check has passed. I recomputed the 30% result
with separate code for the policy, the pseudo-outcome and the bootstrap, and it agrees.

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| V1 | Medium | **The only "better" on profit depends on the bootstrap seed.** At 20%, response minus email everyone is +$0.046 [+0.001, +0.092] with seed 0. With seeds 1, 2 and 3 the lower bound is at or below zero | Never quote it as a finding (D84). Pull request 7 shows gate 1 with other seeds too (D85) |
| V2 | Medium | **The README still says that emailing the likeliest buyers "is expected to lose".** We now have evidence, and it says "no evidence either way" | Reword in step 6 |
| V3 | Note, for PR 7 | **The response model is a weak opponent.** It can't be told apart from random targeting, so beating it says little more than beating random. Gates 1b and 2 carry the business claim | Record as L10. The target doesn't change (D79) |

**Step 6, made precise:**

- **README:** Phase 4 to ✅ with a link to the report; the status line and badge ("Phases 0–4 done; Phase 5 (uplift models)
  next"; a response model has now been fitted, an uplift model has not); `make baselines` under Getting started; and the
  project structure, if it lists files that changed.
- **README finding:** "**Emailing the likeliest buyers is not measurably better than emailing at random.** At a 30% budget
  its estimated profit is −$0.031 per customer [−0.076, +0.010], against −$0.015 [−0.032, +0.001] for random targeting. The
  difference is −$0.017 [−0.050, +0.015]." Change "is expected to lose" to say why it *can* lose, and link to this finding.
- **L10:** the response model can't be told apart from random targeting at any budget, so a win over it alone would be a
  weak claim; gates 1b and 2 are read with it.
- **After the merge,** the Project's copies of the README, limitations and the baselines report are updated.

## Instructions: owner (10 minutes)

This brief and the decision log are already in your repo folder, uncommitted.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
git switch feature/phase4-baselines
git add docs/04_manager_brief_phase4.md docs/decision_log.md
git commit -m "Phase 4 manager brief (D74-D80)"
git push

# LightGBM on a Mac needs the OpenMP library
brew install libomp
python -m pip install "lightgbm>=4.5"
python -c "import lightgbm; print(lightgbm.__version__)"     # must print a version, not an error

# Open the pull request now, as a draft, so CI runs on every push
gh pr create --draft --base main --title "Phase 4: baselines" --body "Brief: docs/04_manager_brief_phase4.md"

gh run list --branch main --limit 3      # is main green?
gh pr view 1 --json state                # Dependabot's old pull request
gh pr close 1 --comment "Done in pull request 4 (D65)." --delete-branch     # only if it is still OPEN
```

You have no decision to make before work starts.

## Instructions: engineer

**The rule for this phase:** fit only the response model, the expected-spend sensitivity and the outcome models μ̂.
**No uplift learner, not even as a test on the real data.** Baseline values may be looked at (ADR 0003 §10).

Make one commit per step.

### Step 1 · Tighten the leak guard first (30 min)

In `evaluate/judge_guard.py`, `check_no_leak` gets an optional `eligible` argument, a boolean per customer (`None`
means everyone).

1. For `inner_fit`, `selection` and `refit`, the allowed rows are fold k's training rows that are eligible. For
   `mu_fit`, they are all of fold k's training rows.
2. Keep the held-out check first, because its message is the most useful. Then refuse any role whose rows aren't
   exactly the allowed ones, and say how many are missing and how many are extra.

*Write these tests before the code:*

- an empty role is refused, for each of the four roles;
- a role with one training row missing is refused, for each of the four roles;
- a response log that includes one customer who wasn't emailed is refused;
- honest uplift and response logs both pass.

### Step 2 · Model settings (20 min)

1. `pyproject.toml`: move `lightgbm>=4.5` to the main dependencies (D74). Add the `brew install libomp` line to
   `README.md` and `CONTRIBUTING.md`.
2. `models/lgbm.py`: the six grid rows G1–G6 and the common parameters, copied from ADR 0003 §4, plus D74's run settings.
   Add a test that compares all six rows and the common parameters with values typed into the test.

### Step 3 · Selection rule and outcome models (40 min)

1. `evaluate/selection.py`: `one_standard_error(scores, higher_is_better)` takes a candidates × folds array in
   simplest-first order. It returns the choice, the mean differences and their standard errors. Pull request 6 uses the
   same function for the Qini coefficient.
2. `models/outcome.py`: `fit_outcome_models(X, y, treated, rows, kind, seed)` fits μ̂₀ and μ̂₁ with row G3. It uses a
   regressor for profit and a classifier for conversion.

*Tests:* a clear winner is chosen; a simpler candidate within one standard error is chosen over the best; **log-loss
and its negative with `higher_is_better=True` give the same choice**; a hand-worked example fixes `ddof=1`.

### Step 4 · The response model, cross-fitted (40 min)

`models/response.py`, for one seed and each outer fold k:

1. Take `inner_folds(...)` and keep the emailed customers. Fit G1–G6 on the inner training part, and score log-loss on
   the validation part.
2. Choose with step 3's rule. Refit on the fold's emailed training customers, and score **everyone** in fold k.
3. Fit the expected-spend regressor (D77) and the outer μ̂ for each outcome: profit at 10%, profit at 0%, and
   conversion (D43).
4. Write `outputs/selection/response/seed0_fold{k}.json`. It holds the seed, the fold, the model ID, all inner scores,
   the differences and standard errors, the choice, the rows for each role, and the scored rows. **Record the rows
   actually passed to `fit`,** not a list rebuilt afterwards; otherwise the guard checks nothing.

*Tests, on synthetic data:*

- **Behavioural leak test:** scramble every outcome in fold k while keeping the fold numbers fixed. Fold k's scores and
  μ̂ must be byte-identical. This is the most important test in the pull request.
- Changing the outcomes of customers who weren't emailed leaves the response scores byte-identical.
- The logs pass `check_no_leak` with `eligible=emailed`.
- Two runs with the same seed are identical.

### Step 5 · The report (30 min)

`make baselines` runs `scripts/baselines.py` and writes `reports/baselines.md`. It loads the data through `verify()`,
then runs `check_freeze`, `check_folds` and `check_no_leak` **before** it computes any policy value. Use seed 0 only.
The report has, in this order:

1. **First line:** the response model at 30%, on profit, with its interval, worded by D80.
2. **Main table, profit at a 10% discount (AIPW):** response model, expected-spend ranking and random at 10, 20, 30 and
   50%, plus email everyone. Show the share emailed.
3. Paired differences: response minus random, and response minus email everyone, at each budget.
4. The same two tables for conversions (in points) and for profit at a 0% discount.
5. IPW beside AIPW at 30%, with the standard deviation of Γ for both.
6. The grid row chosen in each fold, with its inner log-loss beside that of a constant prediction.
7. Each email sent to everyone, quoted from `preliminary_check.md` with a link.

Use the existing `top_share_policy`, `paired_bootstrap` and pseudo-outcome functions. Don't write new ones. Random at
budget b is `np.full(n, b)`. Show dollars to 3 decimals and points to 2.

**The report should reproduce these numbers** (seed 0; compare before rounding). If one differs by more than 0.0005,
stop and tell me. They were identical to the digits shown on one and two threads, and on LightGBM 4.5.0 (Python 3.10)
and 4.7.0 (Python 3.13). I could test on Intel only, so your Mac is the first ARM check.

| Check (AIPW unless stated) | Expected |
| --- | --- |
| Chosen grid row, folds 0–4 | G1 in all five |
| Inner log-loss of G1, folds 0–4 | 0.05899, 0.05911, 0.05915, 0.05870, 0.05883 |
| Constant prediction, folds 0–4 | 0.05913, 0.05926, 0.05913, 0.05900, 0.05900 |
| Email everyone, profit | −0.0486 [−0.1062, +0.0045] |
| Email everyone, profit, IPW | −0.0459, equal to the preliminary check |
| Response at 10 / 20 / 50%, profit | −0.0053 / −0.0031 / −0.0302 |
| **Response at 30%, profit** | **−0.0313 [−0.0762, +0.0100]** |
| Random at 30%, profit | −0.0146 [−0.0319, +0.0013] |
| Response − random at 30%, profit | −0.0167 [−0.0495, +0.0145] |
| Response − email everyone at 30%, profit | +0.0174 [−0.0169, +0.0543] |
| Expected-spend ranking at 30%, profit | −0.0309 [−0.0719, +0.0054] |
| Response at 30%, conversions (points) | +0.1837 [+0.0822, +0.2804] |
| Response at 30%, profit at 0% discount | +0.0215 [−0.0279, +0.0694] |
| Standard deviation of Γ, profit | 7.270 (AIPW), 7.263 (IPW) |

The whole run took about 80 seconds on one core.

Add one `slow` test that checks the chosen rows and the three 30% profit values against this table, within 0.0005.

### Step 6 · Finish the pull request (20 min)

1. `docs/limitations.md`: add L9. The features barely predict purchases or spend: the response model's log-loss is at
   most about 0.5% better than a constant, and worse in one fold. So AIPW gives no variance gain over IPW.
2. `README.md`: Phase 4 to ✅, the status line and badge, one finding (worded by D80), and `make baselines`.
3. Log any new decision from D86.
4. Run `make check`, `python -m pytest -m slow` and `make baselines` twice. The second report must be byte-identical.
5. Push. When CI is green on both Python versions, run `gh pr ready` and ask me for the review.

**Budget: 3 hours** (D33). If it runs over, cut the 0% discount tables' formatting and the expected-spend rows at 10, 20
and 50% first. Never cut step 1, the behavioural leak test or the reproduction table.

## Stop and ask me if

- a number in the table differs by more than 0.0005;
- the guard refuses a log you believe is honest;
- something seems to need a change to ADR 0003;
- you want to try "just one" uplift model to see how it compares. The answer is no until pull request 6.

## Phase 4 is done when

- [ ] The guard refuses empty, partial and wrong-customer logs, and those tests were written first
- [ ] The behavioural leak test passes
- [ ] `make baselines` rebuilds `reports/baselines.md` byte-identical, and it matches the table above
- [ ] No uplift learner appears anywhere in the pull request
- [ ] The report's wording follows D80
- [ ] README and L9 are done, and CI is green on Python 3.10 and 3.13

Then comes pull request 6, the uplift learners and nested selection (7 hours, the largest one left).
