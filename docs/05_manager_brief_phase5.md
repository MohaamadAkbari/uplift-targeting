# P02 Uplift Targeting — Phase 5 brief (pull request 6)

*22 December 2026. Manager. Reviewed: `main` at `d93e1c8` (the merge of pull request #5) and `feature/phase5-models` at
`301d5e9`, the three reports, ADR 0003 and the code, on a fresh clone. I couldn't read GitHub's CI page; the owner
confirms it. I built a throwaway version of all seven learners to test this brief. **It ran only on shuffled or invented
outcomes: no uplift learner has seen the real ones.** That code isn't in the repo. Next decision: D98.*

## Verdict

**Phase 4 is closed, and Phase 5 can start now.** Pull request 6 builds the seven uplift learners, chooses one in each
fold, and saves a score for every customer. **It doesn't say whether uplift targeting works.** Pull request 7 does, once.

| Phase | Status |
| --- | --- |
| 0–4 | ✅ Closed |
| **5 · Uplift learners and selection** | **Starts now. 7 hours** |
| 6–10 | Not started. Nothing has been judged |

**Expect that the verdict may be FAIL.** The reports show little to learn from, and my simulation agrees (see "What to
expect"). A FAIL is a valid finding (ADR 0002). It is not a reason to change anything in this phase.

## What the reports say

| Report | What it means for Phase 5 |
| --- | --- |
| [Data checks](../reports/data_checks.md) | The random split holds, so the known propensity (0.6671) is safe to use |
| [Preliminary check](../reports/preliminary_check.md) | The email adds +0.50 points of conversions, but emailing everyone has an estimated profit of −$0.046 per customer. Only targeting could make it pay |
| [Baselines](../reports/baselines.md) | The response model has an estimated profit of −$0.031 at 30%, with no evidence of a difference from random. The features barely predict purchases (L9), so uplift will be hard to learn too |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| S1 | **High** | **The causal forest isn't repeatable on more than one thread.** Two identical runs on two threads differed in the last digit. That would break our byte-identical rule and any hash of the scores | One thread per forest; run the folds in parallel processes instead (D91) |
| S2 | Medium | **On one core, five seeds would take about 2.8 hours,** over ADR 0003's 2-hour limit. One inner split took 135 seconds, 110 of them in the forest | Parallel processes should fix it (D91). If they don't, D55's two steps apply |
| S3 | Medium | **ADR 0003 leaves some settings open** for the DR-learner and the forest. For example, §5 has one outcome model per group, but the forest needs one for everybody | Fixed in D90, before any real fit |
| S4 | Medium | **EconML needs scikit-learn below 1.10,** so installing it downgrades yours. CI doesn't install it at all | Checked: nothing moves (see below). Pin it, and install it in CI (D89) |
| S5 | Medium | **The guardrail doesn't filter out noise.** On shuffled outcomes, where emailing loses the same $0.05 on everyone, most learners still scored about half of the customers above zero | Nothing changes: the policy is frozen. Record it as L11 |
| S6 | Medium | **For class transformation, the guardrail checks the wrong thing.** Its score is a conversion uplift, so "above zero" doesn't mean "profitable" (D07) | Apply ADR 0003 as written, and say so in the report if a fold chooses it (D92) |
| S7 | Medium | **Nothing ties the scores made here to the scores judged in pull request 7.** They sit in `outputs/`, which git ignores | Commit their SHA-256; the judge refuses any others (D94) |

**S4, checked with EconML 0.17.1.** On Python 3.13 (scikit-learn 1.9.1) and 3.10 (1.7.2), all five fold hashes match and
all 315 unit tests pass. On 3.13, `baselines.md` and `data_checks.md` also rebuild byte-identical.

## What to expect

I ran the selection on 36 invented campaigns: your real features, invented purchases, and the same average effect as the
real email. A made-up group of customers responds more than the rest. Each campaign used one outer fold, without the
forest. Values are the true profit per customer at the 30% budget.

| Invented world | Campaigns | Random | Perfect targeting | Our selected model | Share emailed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Everyone responds equally | 14 | −$0.015 | $0.000 | −$0.013 | 26% |
| The group responds more | 12 | −$0.015 | +$0.019 | −$0.001 | 29% |
| Only the group responds | 10 | −$0.015 | +$0.068 | +$0.054 | 28% |

The Phase 4 brief estimated that the uplift policy must earn about **+$0.027** for an 80% chance of passing gate 1.

- **We should find a strong pattern and miss a moderate one.** In the middle row, even perfect targeting earns less than
  $0.027.
- **The S-learner will probably win.** It was chosen in 29 of 36 campaigns, because the rule prefers simple models (D45).
  That isn't a bug.
- **"PASS by abstention" (D52) looks unlikely.** The lowest share emailed was 7%, above the 5% limit.

This is a rough guide: the campaigns are invented and few. **It changes nothing** in the learners, the grids or the
target (D97).

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D88 | **Phase 4 is closed,** with #5 merged at `d93e1c8`. Pull request 6 uses `feature/phase5-models` | Accepted |
| D89 | **EconML is pinned at 0.17.1 in the `uplift` extra,** where it replaces scikit-uplift, which nothing uses. CI installs `.[dev,uplift]` | Accepted |
| D90 | **The settings ADR 0003 leaves open** are fixed in step 2's table | Accepted. Set before any real fit |
| D91 | **Every fit runs on one thread. Folds and inner splits run in parallel processes.** D55's 2 hours is the waiting time on the owner's Mac, run that way | Accepted |
| D92 | **Class transformation keeps the guardrail as ADR 0003 writes it:** a score above zero, on conversions | Accepted |
| D93 | **Timing and the reproduction check use shuffled outcomes,** so no real inner score exists before the settings are final | Accepted |
| D94 | **Pull request 6 scores all five seeds and commits the SHA-256 of each seed's scores** in `configs/scores.yaml`. The judge refuses scores that don't match (built in pull request 7). The official run is on the owner's Mac | Accepted |
| D95 | **Inner scores are never reported as performance.** They come from choosing the best of 42, so they flatter the winner. The report may describe the scores alone, but never beside an outcome | Accepted |
| D96 | **The Criteo test comes last and is cut first.** It uses the two learners chosen most often over the 25 folds. Ties, or a missing second learner, go to the one that most often had the best mean | Accepted. Set before any selection |
| D97 | **The simulation changes nothing.** Two items in the completion plan are dropped: the profit-weighted class transformation, which isn't in ADR 0003, and MLflow, because the logs already hold every inner score | Accepted |

## Instructions: owner (10 minutes)

Switch to the branch first. Saving the decision log before switching could make git refuse.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
git switch feature/phase5-models && git pull

# Now save this brief and the updated decision_log.md in docs/, then:
git add docs/05_manager_brief_phase5.md docs/decision_log.md
git commit -m "Phase 5 manager brief (D88-D97)"
git push

python -m pip install "econml==0.17.1"      # this also moves scikit-learn below 1.10
python -c "import econml, sklearn; print(econml.__version__, sklearn.__version__)"
make folds                                  # all five must say "matches"

gh pr create --draft --base main --title "Phase 5: uplift learners and selection" --body "Brief: docs/05_manager_brief_phase5.md"
gh run list --branch main --limit 3         # is main green after the merge?
gh pr view 1 --json state                   # Dependabot's branch still exists
gh pr close 1 --comment "Done in pull request 4 (D65)." --delete-branch     # only if it is still OPEN
```

You have no decision to make before work starts. The official run in step 5 needs your Mac plugged in and awake.

## Instructions: engineer

**The rule for this phase: no uplift score from an outer fold ever meets an outcome.** No policy value, Qini curve,
decile table or "quick look" (ADR 0003 §10). To make that easy to check, the uplift code never builds the outer Γ.

Make one commit per step.

### Step 1 · Dependencies (20 min)

1. `pyproject.toml`: in the `uplift` extra, replace `scikit-uplift` with `econml==0.17.1`.
2. `ci.yml`: install `.[dev,uplift]`. Update `make install-uplift`, `README.md` and `CONTRIBUTING.md` to match.

### Step 2 · The seven learners (1 h 45 min)

`models/uplift.py`. Every learner has the same interface: it takes the full X, the outcomes, `emailed` and the training
**row numbers**, and returns something that predicts τ̂ and reports the rows it used. Use the existing `fit`, and add an
optional `sample_weight` to it. The forest needs its own small wrapper that follows the same three rules (D82).

Definitions are in ADR 0003 §4. These details complete them (D90):

| Learner | Detail |
| --- | --- |
| S | The treatment is an extra last column, `emailed`, added inside the learner. `build_features` doesn't change |
| T and X | X reuses T's two models from the same grid row: they are the same fits |
| X | τ̂ = e·τ̂₀ + (1 − e)·τ̂₁, where τ̂₀ is fitted on customers not emailed |
| DR | Two nested folds: `StratifiedKFold(2, shuffle=True, random_state=seed)` on `2·emailed + conversion`. The outcome models use row G3 |
| Forest: outcome model | One G3 regressor of profit on x, for both groups together |
| Forest: propensity | A classifier that always predicts e = 0.6671 |
| Forest: other settings | `n_estimators=500`, `random_state=seed`, `n_jobs=1`; EconML 0.17.1's defaults for the rest, including its two internal folds |
| Forest: grid order | F1 (400, 0.2), F2 (400, 0.45), F3 (100, 0.2), F4 (100, 0.45), F5 (20, 0.2), F6 (20, 0.45), as (`min_samples_leaf`, `max_samples`) |

*Tests, on synthetic data. Write them first, and run each one for all seven learners:*

- **Direction:** with a strong planted effect, customers who respond get higher scores than those who don't. Swap the
  two groups' labels (the propensity becomes 1 − e), and the order reverses.
- **Row order:** the same rows in another order give identical scores.
- **Repeatable:** two runs give identical scores.
- **DR only:** changing one customer's profit doesn't change the nested predictions made for that customer. Leave their
  conversion alone, because it sets the nested folds.

### Step 3 · Nested selection (1 h)

`fit_fold(...)` does this for one seed and one outer fold k:

1. For each of the three inner splits, fit μ̂₀ and μ̂₁ on the inner training part and build Γ on the validation part.
   Fit all 42 candidates, and score each with `qini_coefficient`.
2. Choose with `one_standard_error(..., higher_is_better=True)`. The order is S, T, transformed outcome, class
   transformation, X, DR, forest, and grid rows in order within each.
3. Refit the choice on every training customer, and score fold k.
4. Write `outputs/selection/seed{s}_fold{k}.json`, in the same format as the response logs. The model ID looks like
   `uplift-seed0-fold2-S-G1`. `mu_fit` lists the rows behind the **inner** μ̂. Record the rows actually passed to `fit`.

Save `outputs/scores/seed{s}.parquet` with the row number, fold, model ID and τ̂, and nothing else.

*Tests:*

- **Behavioural leak test, for all seven learners:** scramble every outcome in fold k with the fold numbers fixed. Fold
  k's scores stay byte-identical. To reach every learner, give the function a one-learner candidate list. **This is the
  most important test in the pull request.**
- **Inner leak test:** scramble the outcomes of one validation part with the inner splits fixed. The candidates'
  predictions for it don't change.
- The logs pass `check_no_leak`. One process and three processes give identical scores.

### Step 4 · Check against my numbers, then time it (30 min)

Shuffle the outcomes, so that the features say nothing about them:

```python
cols = ["arm", "emailed", "visit", "conversion", "spend"]
order = np.random.default_rng(12345).permutation(len(df))
df[cols] = df[cols].iloc[order].to_numpy()  # then restore the dtypes
folds = outer_folds(df, 0)  # not check_folds: these folds are different on purpose
```

**Seed 0, fold 0 must give these inner Qini coefficients on profit.** If one differs by more than 0.0005, stop and tell
me. I ran them on Intel with Python 3.13, LightGBM 4.7.0 and EconML 0.17.1, so your Mac is the first ARM check.

| Candidate | Split 1 | Split 2 | Split 3 |
| --- | ---: | ---: | ---: |
| S-G1 | +0.00598 | +0.03686 | −0.02046 |
| T-G1 | −0.00697 | +0.01212 | −0.02186 |
| Transformed outcome G1 | −0.02719 | +0.00032 | −0.01863 |
| Class transformation G1 | −0.01037 | +0.00392 | +0.00257 |
| X-G1 | −0.00201 | +0.01367 | −0.02447 |
| DR-G1 | −0.02645 | +0.00606 | −0.01505 |
| Forest F1 | −0.01060 | −0.00242 | −0.02223 |

With all 42 candidates, the best is S-G1, the choice is S-G1, and 10 candidates are within one standard error. These
numbers are pure noise. They check the code, and say nothing about the learners.

Make the table a `slow` test. **Then time fold 0 on the shuffled data, on the Mac,** in parallel processes, and estimate
the five seeds. If they would take more than about 2 hours, apply D55's first step, then its second. Write the timing and
the choice in the decision log, and commit **before** step 5.

### Step 5 · The official run (30 min, plus waiting)

1. Add `make uplift`. It loads the data through `verify()`, runs `check_freeze` and `check_folds`, runs all five seeds,
   then runs `check_no_leak` on each.
2. Run it once on the owner's Mac, from a clean tree. **Once seed 0's scores exist, nothing about seed 0 changes.** If
   you find a bug after that, stop and tell me.
3. Write `configs/scores.yaml`: the SHA-256 of each seed's τ̂ as float64 in file order, and the Python, LightGBM, EconML
   and scikit-learn versions. Rerun seed 0 into another folder, and check that the hash is the same.

### Step 6 · The report and the documents (45 min)

`reports/experiments.md`, built from the logs and the scores file only. It contains:

1. **First line:** which learner was chosen in how many of seed 0's five folds, and that nothing has been judged yet.
2. The choice and the best mean in each fold, for all five seeds, and how often they differ.
3. Seed 0's inner scores for each learner's best row, with the standard error of the difference. Put D95's warning above
   the table.
4. The share of customers with a score above zero, and the share emailed at 30%, by fold. Use scores only.
5. Run time by learner, and whether D55 was used.

Then `limitations.md` (L11: S5 and S6) and `README.md` (Phase 5 to ✅, the status line, the badge and `make uplift`).
The README gets **no finding about uplift**.

### Step 7 · Criteo, only if the hours allow (2 h 10 min; never more than 3)

1. Get Criteo Uplift v2.1 from a source its publisher links to, and record its SHA-256. I couldn't reach any source from
   here. If this takes more than 30 minutes, stop and drop the step.
2. Take 2 million rows (seed 0), stratified by treatment × conversion. Split them in half: fit on one, score the other.
3. Fit D96's two learners on conversion, each with its most-chosen grid row. No tuning.
4. Add to the report: the conversion Qini coefficient, the gain over random at a 30% budget with its interval, and the
   fit time. If a learner needs more than 20 minutes, fit it on 200,000 rows and say so.

Criteo is a scale test. It can't support or weaken the Hillstrom verdict. Its licence is non-commercial, and the data
never goes into git.

**Budget: 7 hours** (D33). If it runs over, cut step 7 first, then item 5 of the report. Never cut the leak tests, the
check against my numbers or the scores' hash.

## Stop and ask me if

- a number in step 4 differs by more than 0.0005;
- something seems to need a change to ADR 0003, a grid row or the order of the learners;
- the guard refuses a log you believe is honest;
- you find a bug after seed 0's scores exist;
- you want to see "roughly how it's doing". The answer is no until `make judge`.

## Phase 5 is done when

- [ ] All seven learners pass the direction, repeat and leak tests, and those tests were written first
- [ ] The shuffled-data numbers match, and the timing was committed before the official run
- [ ] All 25 logs pass `check_no_leak`, and `configs/scores.yaml` holds five hashes
- [ ] No file in the pull request combines an outer uplift score with an outcome
- [ ] `reports/experiments.md` makes no claim about profit or performance on Hillstrom
- [ ] README and L11 are done, ADR 0003 is unchanged, and CI is green on Python 3.10 and 3.13
- [ ] Criteo is reported, or its removal is logged

Then comes pull request 7, the judging run (4 hours). It carries D71, D85, D87 and D94, and it needs
the response model for seeds 1–4, which only exists for seed 0 today (gate 5).
