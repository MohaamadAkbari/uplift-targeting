# P02 Uplift Targeting — Phase 0 final check and plan to finish the project

*19 December 2026. Manager. Reviewed: `main` at `9a640fe` (the merge of pull request #2), the remote branches, every
document under `docs/` and `reports/`, and the code and tests. On a fresh clone, `make lint` passes and all 45 unit
tests pass. `make data` downloads and verifies the file (SHA-256 per D15). I could not read pull request comments or CI
runs from here: the GitHub API was blocked. Items that depend on them are marked "owner to confirm". Next decision:
D32.*

## Verdict

**Phase 0 is done, and done well. Four small loose ends remain (about 15 minutes of owner time), and then Phase 1
can start.** The engineering standard set in Phase 0 (every number from a script, rebuilt byte-identical on three
Python versions, corrections logged openly) is the right one for the rest of the project. The main risk now is not
quality but **budget**. P02 is planned at 35–45 hours. P01 took more than 60 documents and many review rounds, and
that pace would overrun P02 badly. The plan below finishes the project in **eight pull requests, about 35 more
hours**, with one review per pull request.

One finding changes the plan (G5). **The 10% production control group cannot measure profit lift for a single
campaign.** It can measure conversions. Phases 9 and 10 are planned around that from the start.

## Phase 0: what is left

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| G1 | Medium | **Pull request #2 was merged with GitHub's defaults.** The merge commit reads "Feature/phase0 problem", and the brief is not the description, contrary to D29. I couldn't check whether the D03–D09 confirmation comment was posted (owner to confirm) | Don't rewrite `main`. Edit the merged pull request's title and description (GitHub allows this after a merge). Post the D03–D09 confirmation if it is missing. Log it as D32 |
| G2 | Low | **`feature/phase0-problem` still exists on GitHub.** `--delete-branch` didn't remove it | Delete the remote branch |
| G3 | Low | **Dependabot's #1 is still on the stale base `5a93c43`.** D30's "recreate" is now due, since #2 is merged. CI still uses `checkout@v4` and `setup-python@v5` | `@dependabot recreate`; merge when green. If there's no response within a day, close it (D30) |
| G4 | Low | **The README contradicts itself.** "Open decisions (Phase 0)" lists five questions that D01–D16 settled. The Phase 5 row says "tuned on validation Qini", which ADR 0002 replaced with nested selection | Fix in the Phase 1 pull request (step 1.5 below) |
| G5 | **High (forward)** | **A 10% control group can't see profit lift in one campaign.** Profit has a standard deviation of about $3.3 per customer. On a 64,000-customer campaign, with 10% held out and about 30% of the rest emailed, the smallest profit lift detectable at 80% power is **about $0.14 per customer**. Every effect seen so far is $0.01–0.10. The same design detects a conversion lift of **about 0.34 points**, and the email gives about 0.50. *(My arithmetic from the Hillstrom file; Phase 10 redoes it properly.)* | Monitoring reads conversions per campaign and profit only pooled across campaigns (D38). New risk R6 |
| G6 | Note | The claude.ai Project's copy of `README.md` is the old planning version. GitHub's copy is current | Re-upload it after each merge, or keep GitHub as the only source |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D32 | **Phase 0 is closed** with #2 merged at `9a640fe`. The default merge message is accepted. The pull request page carries the record (title and brief set after the merge). History is not rewritten | Accepted |
| D33 | **The rest of the project is eight pull requests (Phase 1 to v1.0), about 35 hours.** Each one gets one brief and one review. A closing review is written only if the review has a High finding. If a phase runs 50% over its hours, its stretch items are cut first | Proposed, owner confirms |
| D34 | **The policy value is estimated with AIPW (doubly robust), using the known randomisation propensities. IPW is reported beside it.** Both are unbiased here, because assignment was random. AIPW has lower variance, and variance is the main risk (R1). One estimator is primary, chosen before any model runs | Proposed for ADR 0003 |
| D35 | **The main target (D09) judges "any email vs none". A policy that says "email" sends one of the two emails at random, 50/50, as in the trial.** Choosing the email per customer (Phase 7) is judged separately and doesn't change D09's verdict | Proposed for ADR 0003 (settles ADR 0002 point 5) |
| D36 | **The response-model baseline is P(conversion \| emailed)**, LightGBM fitted on emailed customers inside each training fold, emailing the top 30% with no guardrail. Ranking by expected spend is a sensitivity | Proposed for ADR 0003 |
| D37 | **The Criteo scale test is limited to 3 hours,** run on a stratified sample of 2 million rows, with the two best learners only, judged on conversions (D10). The full 14 million rows are optional | Proposed |
| D38 | **Production monitoring reads incremental conversions per campaign and incremental profit pooled across campaigns** (G5). Phase 10's power calculation sets how many campaigns a profit reading needs | Proposed |

## The plan to finish

The hours are estimates for one person at the Phase 0 standard. Each pull request goes on its own `feature/` branch.

### PR 3 · Phase 1: formulation and pre-registered protocol (3 h)

The most important pull request in the project. Nothing in it may look at a model's results.

1. **`docs/02_ml_formulation.md`.** The unit is a customer in one campaign. The estimand is the CATE on two-week
   profit, τ(x) = E[profit | email, x] − E[profit | none, x], with profit from `customer_profit`. The secondary
   estimand is the CATE on conversion. The features are `recency, history, history_segment, mens, womens, zip_code,
   newbie, channel`. Nothing about treatment or outcome is a feature (the leakage pitfall).
2. **ADR 0003, the evaluation protocol.** It settles ADR 0002's five points and D34–D36:
   - *Outer folds:* 5, stratified by arm × conversion, seed 0. Repeated with seeds 1–4 as a stability report, never
     for choosing.
   - *Nested selection:* 3 inner folds inside each outer training fold. Learner and hyperparameters are chosen by
     the inner-fold **Qini coefficient on profit, computed from AIPW scores**. Each outer fold refits the winner on
     its whole training fold and scores its held-out customers.
   - *Policy at budget b:* rank customers by predicted τ, keep those with τ > 0 (D07), and email the top min(k, b·n).
   - *Judging:* AIPW value of uplift policy minus response policy at 30%. A paired bootstrap over customers (2,000
     resamples, stratified by arm, no refitting) gives the 95% interval on the difference.
   - *Gate order:* (1) profit vs the response model, which is the D09 verdict; (2) vs random and email-everyone;
     (3) conversions; (4) the discount (0%/10%) and budget (10/20/30/50%) sensitivities.
   - *What the bootstrap doesn't cover:* model-fitting variance. The seed-repeat spread is reported for that.
3. **`src/uplift_targeting/evaluate/policy_value.py`**: IPW and AIPW value of a policy given scores, arm, outcome
   and known propensities. Tests: on simulated data with a known τ, both estimators recover the true policy value
   within their intervals. Under "email everyone" they reproduce the preliminary check's pooled uplift (−$0.046).
4. **The leak guard:** a `JudgingRun` that refuses to run unless every outer-fold score came from a model whose
   selection log names only that fold's training indices. Write the test first.
5. **README:** fix G4, and move Phase 1 to ✅.
6. **Owner confirms ADR 0003 and D33–D38 on the pull request.** After the merge, the protocol is frozen. Any change
   needs a new ADR that says what was seen before the change.

### PR 4 · Phases 2–3: data checks and pipeline (4 h)

1. **Randomisation:** a propensity model (LightGBM, 5-fold) predicting arm from the features. AUC ≈ 0.5 expected;
   anything above 0.55 stops the project for a look. Add standardised mean differences by arm (all below 0.1).
2. **Outcomes:** the spend distribution among buyers (median, the 99th percentile, the top 1% share of profit). A
   **capped-spend sensitivity** (cap at the 99th percentile of buyer spend) is defined now, used in Phase 6 (R3).
3. **`data/README.md`** completed: column meanings, types, missing values (none expected), the 2008 campaign context.
4. **Pipeline:** `features/build.py` (one-hot `zip_code`, `channel`, `history_segment`; numeric as is),
   `data/folds.py` (the ADR 0003 outer and inner folds, saved as an index file with its seed). Tests: folds stratify,
   don't overlap, and are identical across runs.
5. `make eda` writes `reports/data_checks.md`. A notebook is optional. The report is the evidence.

### PR 5 · Phase 4: baselines (3 h)

1. Random targeting at each budget (the analytic expectation, not one draw), email-everyone (any, men's, women's),
   and the response model (D36), all cross-fitted through the PR 3 machinery.
2. `reports/baselines.md`: the AIPW profit and conversion value of each at 10/20/30/50%, with intervals.
3. **Read this before PR 6:** if the response model clearly *beats* email-everyone on profit, note it. That is
   plausible, and it raises the bar for D09.

### PR 6 · Phase 5: uplift learners and nested selection (7 h)

1. Learners, LightGBM base unless stated: S, T, X and DR learners; class transformation (on conversion, with a
   profit-weighted variant); a causal forest (EconML). Use the `uplift` extra and add `econml`.
2. **A small grid per learner** (at most 6 settings) inside the nested loop. Log every inner score to MLflow, or to
   a CSV if MLflow costs more than 30 minutes.
3. The output is the out-of-fold τ for all 64,000 customers, plus a selection log per fold. The judging run is
   **not** executed in this pull request.
4. **The Criteo scale test (D37),** limited to 3 hours: the two most-selected learners, a 2-million-row stratified
   sample, conversion Qini, and fit time. `reports/experiments.md` covers both.

### PR 7 · Phase 6: the judging run and evaluation (4 h)

1. Run `make judge` **once**, and commit its output with the protocol's commit hash in the header.
2. `reports/evaluation.md`: the D09 verdict first, then gates 2–4. Qini and uplift curves on profit and conversion
   with bootstrap bands. **Calibration by decile** (predicted vs AIPW-observed τ). The seed-repeat spread. The
   capped-spend sensitivity.
3. `docs/model_card.md`: the intended use, the data, the verdict and its interval, and the limits (L1–L7).
4. **If D09 fails, the report says so in its first line** and shows the detectable effect with this data. That's a
   valid finding (ADR 0002). Don't retune.

### PR 8 · Phase 7: the decision layer (4 h)

1. **Single treatment:** the greedy knapsack (sort by τ, stop at τ ≤ 0 or at the budget). It's exact here, because
   every email costs the same. Show that in a test against PuLP.
2. **Multi-treatment (D02):** the out-of-fold τ for men's and women's separately (T-learner per arm, or the PR 6
   winner per arm). A small MILP: each customer gets at most one email, a total budget, and optional caps per email.
   Judged by AIPW with the three-arm propensities (⅓ each).
3. **The budget simulator:** marginal profit per extra 1% of budget from 5% to 60%, under both discounts. This is the
   "if the budget doubles" deliverable.
4. `reports/decision_policy.md`.

### PR 9 · Phases 8–9: deploy and monitor (5 h)

1. **The final model** is refit on all 64,000 customers with the configuration selected most often. State that it
   differs from the cross-fitted models that were judged.
2. **The batch job:** a Prefect flow, `score → policy → targeting_list.csv`, with expected incremental value per
   customer. It assigns the permanent 10% control *before* scoring, by a stable hash of the customer ID (D11).
3. **FastAPI:** `GET /what-if?budget=0.4&discount=0.1` returns the customers emailed, the expected incremental profit
   and conversions, and the marginal return. Add `/health`.
4. **Docker:** one image, `docker compose up` runs both. CI builds the image. Local only (D12).
5. **Monitoring:** campaigns simulated by resampling Hillstrom. Per campaign: realised incremental conversions
   (treated-and-targeted vs control) with an interval, and profit pooled across campaigns (D38). PSI on features and
   on the τ distribution, with thresholds. One simulated drift scenario shows an alert firing.
6. `docs/deployment.md` and `docs/runbook.md` (what to do when lift drops, when drift fires, and how to roll back).

### PR 10 · Phase 10 and release (4 h)

1. **Power calculation:** for the 10% control, give the minimum detectable conversion and profit lift by campaign
   size, and how many campaigns a profit reading needs (D38). Confirm or change D11.
2. **The next campaign as an experiment:** sample size for a test of a better policy against the current one.
   Bandit allocation across the two emails is a stretch, written up as a design only unless time remains.
3. `docs/iteration_plan.md`, a final pass on `docs/limitations.md`, and `docs/writeup.md` (a two-page story for a
   hiring manager: the problem, why response models fail, the verdict, what it would take in production).
4. **README:** findings, the roadmap all ✅, and how to reproduce in three commands. Tag `v1.0.0`.

## Hours

| PR | Phases | Hours |
| --- | --- | ---: |
| 3 | 1 | 3 |
| 4 | 2–3 | 4 |
| 5 | 4 | 3 |
| 6 | 5 | 7 |
| 7 | 6 | 4 |
| 8 | 7 | 4 |
| 9 | 8–9 | 5 |
| 10 | 10 + release | 4 |
| | **Total** | **34** |

## Risks carried forward

| # | Risk | Where it is handled |
| --- | --- | --- |
| R1 | The target fails from noise alone | AIPW (D34); the verdict reported as is (PR 7) |
| R2 | Cross-fitting leaks | The `JudgingRun` guard and frozen protocol (PR 3) |
| R3 | Heavy-tailed spend | Capped-spend sensitivity (PR 4, PR 7) |
| R4 | Illustrative economics | Discount and budget sensitivities in every report |
| R5 | Two-week profit only | L2; not modelled |
| R6 | **New:** the production control can't see profit per campaign | Conversions per campaign, profit pooled (D38); sized in PR 10 |
| R7 | **New:** hours overrun, as in P01 | One review per pull request; stretch cut first (D33) |

## Instructions

### Owner: close Phase 0 (about 15 minutes)

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git checkout main && git pull

# G1: give the merged pull request its record (allowed after merging)
gh pr edit 2 --title "Phase 0: problem brief, economics, preliminary check" --body-file docs/01_problem_brief.md
# Only if you have not already confirmed on #2:
gh pr comment 2 --body "Owner: D03-D09 confirmed as written."

# G2: remove the merged branch
git push origin --delete feature/phase0-problem

# G3: rebuild Dependabot's pull request on the new main; merge once green
gh pr comment 1 --body "@dependabot recreate"
```

Then read D33–D38 above. Reply "confirmed", or say which to change. D34–D36 go into ADR 0003 in PR 3, where you
confirm them formally.

### Engineer: start PR 3

```bash
git checkout -b feature/phase1-formulation
git add docs/01c_manager_completion_plan.md
git commit -m "Phase 0 final check and completion plan (D32-D38)"
```

Log D32–D38 in the decision log (section E), then work through PR 3, steps 1–5. Write the `JudgingRun` guard test
before the code it protects.

## The project is done when

- [ ] Pull requests 3–10 are merged, each with its review, and CI is green on `main`
- [ ] `make judge` has run once, after ADR 0003 was frozen, and `reports/evaluation.md` states the D09 verdict with
      its interval, pass or fail
- [ ] `docker compose up` serves `/what-if`, and the batch job writes a targeting list with a 10% control
- [ ] `docs/writeup.md`, `docs/model_card.md`, `docs/limitations.md` and `docs/runbook.md` are final
- [ ] The README shows every phase ✅ and reproduces in three commands. `v1.0.0` is tagged
