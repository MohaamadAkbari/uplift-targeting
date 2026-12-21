# 0003 — Evaluation protocol: cross-fitting, nested selection and judging

- **Status:** Proposed. It becomes **Accepted and frozen** when the owner approves pull request 3. From then on, a
  change needs a new ADR that says what had been seen before the change
- **Date:** 2026-12-20
- **Decisions:** D09, D34, D35, D36, D40, D41, D43, D44; new D45–D51, amended by D52–D55
  ([review](../02b_manager_review_phase1_step2.md))
- **Settles:** the five points ADR 0002 left to Phase 1, and the seven points in the
  [Phase 1 step 1 review](../02a_manager_review_phase1_step1.md)

## Context

D09 judges the project on 5-fold cross-fitted scores for all 64,000 customers, because a held-out test would hold
about 37 control buyers. There is no untouched test set (L5). The only protection against choosing and judging on the
same scores is this protocol, written down and frozen before any learner is fitted. Estimands, outcomes, policies,
pseudo-outcomes and metrics are defined in the [ML formulation](../02_ml_formulation.md). This ADR says **how they
are computed and in what order they are read**. When this ADR is accepted, no outcome has been examined by feature,
and no model has been fitted.

The data is thin. The no-email arm has 122 buyers, about 24 per outer fold and about 32 per inner validation fold.
Every rule below aims at lower variance or less freedom of choice, not at a better-looking number.

## Decision

### 1. Outcomes and economics

The judging data is all 64,000 customers (D42). The main outcome is Y_profit at a 10% discount. Y_conv is the second
outcome. Y_profit at 0% is used only for the D43 sensitivity. The known propensity is the observed share emailed,
e = 42,694 / 64,000, computed on the full file (D40) and used in every fold.

### 2. Outer folds

- `StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)` on six strata: arm (none, men's, women's) ×
  conversion (0/1).
- **seed = 0 for the verdict.** Seeds 1–4 rerun the *whole* protocol (folds, selection, judging) for the stability
  report only (§9, gate 5). They never choose anything.
- The fold assignment is saved as `outputs/folds_seed{seed}.parquet` (customer row index → outer fold). Phase 3
  builds it, with a test that it reproduces.

### 3. Nested selection inside each outer training fold

For outer fold k, only the outer *training* customers (about 51,200) are used.

1. **Inner folds:** `StratifiedKFold(n_splits=3, shuffle=True, random_state=100·seed + k)`, on the same six strata.
2. **For each inner split:** fit the AIPW outcome models μ̂₀ and μ̂₁ (§5) on the inner training part. Compute Γ_i on
   Y_profit for the inner validation customers. Fit every candidate (§4) on the inner training part, and score the
   inner validation customers.
3. **Criterion:** the **Qini coefficient on profit** (§7) of each candidate on each inner validation fold, averaged
   over the 3 inner folds.
4. **Choice: the paired one-standard-error rule (D45, amended by D53).** Let *best* be the candidate with the highest
   mean. For every candidate c, take the three per-fold differences d_j = Q_c,j − Q_best,j. Candidate c is **within
   one standard error** if mean(d) ≥ −sd(d)/√3. The differences are paired, because all candidates share the same
   inner folds, so the swing that a fold with a few large baskets gives *every* candidate cancels out. Among the
   candidates within one standard error, choose the **simplest**, in this order:
   - S-learner, then T-learner, transformed-outcome learner, class transformation, X-learner, DR-learner, causal
     forest.
   - Within a learner, the grid row listed first (§4).
   With 24–32 control buyers per validation fold, differences smaller than the noise should go to the model with
   less room to overfit.
5. **Refit** the chosen candidate on the whole outer training fold, and score the outer held-out customers: τ̂_i for
   every i in fold k.
6. **Log the choice:** `outputs/selection/seed{seed}_fold{k}.json` records every candidate's three inner scores, its
   paired mean difference from the best and that difference's standard error, the choice, and the sorted row indices
   used for selection and refitting (§10).

**The response model (D36, D46)** is chosen the same way, inside the same inner folds. It is a LightGBM classifier of
conversion, fitted on the emailed customers of the inner training part, using the §4 grid. Its criterion is the
**inner log-loss on emailed validation customers**, the natural measure for a model that predicts purchases, with the
same paired one-standard-error rule (the first grid row is the simplest). It is refit on the outer training fold's emailed
customers and scores everyone in fold k.

### 4. Candidates and grids (fixed here, D49)

All base models are LightGBM, with `learning_rate=0.05`, `subsample=0.8`, `subsample_freq=1`,
`colsample_bytree=0.8`, `deterministic=True` and `random_state=seed`. Six grid rows are shared by every
LightGBM-based learner, listed simplest first:

| Row | `num_leaves` | `min_child_samples` | `n_estimators` |
| --- | ---: | ---: | ---: |
| G1 | 7 | 200 | 100 |
| G2 | 7 | 200 | 300 |
| G3 | 15 | 200 | 200 |
| G4 | 15 | 800 | 200 |
| G5 | 31 | 400 | 100 |
| G6 | 31 | 400 | 300 |

| Learner | Target | Definition | Grid |
| --- | --- | --- | --- |
| S-learner | Y_profit | One regressor on (x, T); τ̂ = f(x, 1) − f(x, 0) | G1–G6 |
| T-learner | Y_profit | One regressor per arm; τ̂ = μ̂₁(x) − μ̂₀(x) | G1–G6, the same row for both arms |
| Transformed outcome | Y_profit | Regress Z = Y·(T/e − (1 − T)/(1 − e)) on x | G1–G6 |
| Class transformation | Y_conv | Classify Z = 1 if (T = 1, Y = 1) or (T = 0, Y = 0), with sample weights 1/(2e) for emailed and 1/(2(1 − e)) for non-emailed customers, so both arms weigh the same (the method assumes e = ½); τ̂_conv = 2·P(Z = 1 \| x) − 1 | G1–G6 |
| X-learner | Y_profit | Künzel et al., with the known e as the propensity weight | G1–G6 for both stages |
| DR-learner | Y_profit | Regress the AIPW pseudo-outcome, built from nuisance models cross-fitted in 2 folds *inside* the training part, on x | G1–G6 for the final stage; nuisances fixed as in §5 |
| Causal forest | Y_profit | EconML `CausalForestDML`, `n_estimators=500`, `discrete_treatment=True`, outcome nuisance fixed as in §5. The treatment nuisance is a classifier that always predicts e = 0.6671 (D40), so EconML doesn't estimate the propensity | `min_samples_leaf` ∈ {400, 100, 20} × `max_samples` ∈ {0.2, 0.45}, simplest first |

The class transformation ranks by its conversion score, but it is selected and judged on profit like every other
learner. The candidates total 7 learners × 6 rows = 42 per inner split.

### 5. AIPW outcome models (one fixed configuration, D50)

The outcome models μ̂₀ and μ̂₁ are not tuned. Each is a LightGBM regressor on Y_profit (or a classifier for Y_conv),
fitted on one arm, with row G3's settings and the §4 common parameters. A poor μ̂ cannot bias AIPW here, because e is
known. It can only make AIPW noisier, and IPW is reported beside it (D34).

- **Inner:** fitted on each inner training part, then applied to its validation part (§3).
- **Outer:** fitted on each outer training fold, then applied to its held-out customers. This gives Γ_i for all
  64,000 customers. No μ̂ ever sees the customer it scores.

### 6. Policies on cross-fitted scores (D47)

The five outer models' τ̂ are on scales that may differ, so **the budget is applied within each outer fold**:

- **Uplift policy:** in fold k, email the top ⌊b · n_k⌋ customers by τ̂, keeping only those with τ̂ > 0 (D07).
- **Response policy:** in fold k, email the top ⌊b · n_k⌋ customers by predicted P(conversion | emailed). No
  guardrail.
- **Email everyone:** π ≡ 1. **Random:** an expected value of b × ΔV̂(everyone).

Ties in a score are broken by a fixed random permutation of the rows (seed 0), never by file order.

### 7. Metrics

- **Policy value:** ΔV̂(π) = (1/n) Σ π_i·Γ_i over all 64,000 customers, with AIPW Γ (primary) and IPW Γ (beside it).
- **Qini curve:** in each fold, rank by τ̂ (no guardrail). G_k(q) is (1/n_k) times the sum of Γ_i over the top q·n_k,
  on a grid of q = 0, 0.01, …, 1. The reported curve is the fold-size-weighted average of the G_k.
- **Qini coefficient:** the trapezoid area between G(q) and the line q·G(1). Inside nested selection, it is computed
  the same way on a single inner validation fold.
- AUUC, uplift@k and calibration by decile are as in the formulation, §7.

### 8. The paired bootstrap

- 2,000 resamples, seed 0. **Each treatment group (emailed and not emailed, D35) is resampled on its own,** with
  one random stream per group spawned from the seed (D18), so the group sizes stay fixed (D57).
- In each resample, every policy's ΔV̂ is the mean of π_i·Γ_i over the resampled customers. The π and Γ are fixed:
  nothing is refit or re-ranked. So every comparison is **paired**: the same customers enter both policies.
- The interval for a difference is the 2.5th and 97.5th percentiles of the resampled differences.
- **What it doesn't cover:** variation from refitting the models. The seed 1–4 spread (gate 5) shows that part, and
  `reports/evaluation.md` says so beside the verdict.

### 9. The gates, read in this order

Every gate is reported, pass or fail. A later gate never rescues an earlier one.

| Gate | Test, at b = 30%, AIPW, 10% discount unless stated | Passes when |
| --- | --- | --- |
| **1 · Verdict (D09)** | ΔV̂(uplift) − ΔV̂(response), profit | **The 95% interval is above zero** |
| **1b · Against emailing no one (D52)** | ΔV̂(uplift) − 0, profit, with its 95% interval; and the share of customers the uplift policy emails | Not a pass condition. It decides the wording of the result line |
| 2 · Other baselines (D44) | ΔV̂(uplift) against random and against email-everyone, profit | A higher point estimate; paired intervals reported |
| 3 · Conversions (D48) | Gates 1 and 2 on Y_conv, **for the same policies** (ranked by τ̂ on profit) | As in gates 1 and 2 |
| 4 · Sensitivities | Gates 1–3 at a 0% discount (D43: the selected configurations refit, no reselection) and at b = 10, 20, 50% | Reported, not gated |
| 5 · Stability | Gate 1's difference for seeds 1–4 (the whole protocol rerun) | Reported: the spread, and how many of the five seeds pass |

**The result line (D52).** The first line of `reports/evaluation.md` always gives gate 1's difference and interval,
the share of customers the uplift policy emails, and gate 1b's ΔV̂(uplift) and interval. It reads:

| Gate 1 | Share emailed | Gate 1b interval | Result line |
| --- | --- | --- | --- |
| Passes | ≥ 5% | Above zero | **"PASS: targeting earns incremental profit"** |
| Passes | ≥ 5% | Includes zero or below | **"PASS: beats the response model, but no evidence that targeting earns money"** |
| Passes | < 5% | Any | **"PASS by abstention: the best policy is to email almost no one"** |
| Fails | Any | Any | **"FAIL"** |

The claim "targeting earns incremental profit" appears only in the first row. Every gate's table also shows the share
of customers each policy emails. Gates 2–5 follow the result line.

### 10. The freeze and the leak guard (D51)

- **The freeze.** The last commit of pull request 3, made after the owner approves this ADR, records the ADR's
  SHA-256 in `configs/protocol_freeze.yaml`. `make judge` refuses to run when the working tree has uncommitted
  changes, or when this file's SHA-256 differs from the recorded one. It writes that SHA-256 and the commit hash into
  the header of `reports/evaluation.md`.
- **Run once (D54).** The committed report is the marker: `make judge` refuses if `reports/evaluation.md` is tracked
  by git, unless it is given `--rerun-reason "<text>"`. A rerun writes that reason into the new report's header, and
  the reason goes in the decision log in the same commit. A marker in the ignored `outputs/` folder would vanish on a
  fresh clone.
- **The leak guard.** Before computing anything, the judging run checks every outer fold k's selection log against
  the fold file. It refuses if any row index used for inner fitting, selection, μ̂ fitting or refitting is in fold k's
  held-out set, or if any held-out customer's τ̂ came from a model other than fold k's. Pull request 3, step 4,
  builds this guard and its test, before any learner exists.
- **What may be looked at before judging:** inner-fold scores (to check the selection ran), run times, outer Γ, and
  every baseline value in pull request 5's report (D49 stops it from changing the grids). **Forbidden until
  `make judge`:** combining any uplift learner's outer τ̂ with Γ, in a policy value, a Qini curve, a decile table or
  any other summary.

## Alternatives considered

- **Choose the candidate with the best mean inner Qini (no one-standard-error rule).** Simpler, but with about 30
  control buyers per validation fold it rewards noise, usually towards the most flexible model.
- **Select by an inner policy value at 30%.** It matches the target exactly, but it depends on one cut-off and is
  noisier than the area. The Qini coefficient uses the whole ranking.
- **Rank all 64,000 out-of-fold scores together.** It treats five models' scales as one. Within-fold budgets cost
  nothing and avoid it.
- **Grids written in pull request 6.** That would let them be written after the baseline numbers are known. Fixing
  them here removes the choice (D49).
- **Tune μ̂ for AIPW.** That adds a tuning loop whose only gain is a little variance; IPW beside it shows how much
  μ̂ helps.
- **An interval gate for every baseline.** Rejected by D44.
- **Repeated cross-fitting averaged into the verdict.** It lowers variance, but it makes the verdict depend on how
  many repeats are run. Seed 0 is the verdict; the other seeds show its stability.

## Consequences

- The verdict rests on one fixed run (seed 0). Its interval reflects sampling noise. The seed spread shows model
  noise. A pass on seed 0 that fails on most other seeds is reported as fragile.
- Compute: 5 outer × 3 inner × 42 candidates, plus the response grid and the μ̂ fits, per seed. That is a few hundred
  LightGBM fits on at most about 34,000 rows each, plus the causal forests. Pull request 6 first times the inner
  selection of one outer fold (seed 0, fold 0); that timing run scores no outer customer. If the five seeds would take
  more than about 2 hours, two fixed steps apply, in order (D55):
  1. the causal forest's grid is cut to its first three rows, for every seed;
  2. if the five seeds would still take more than 2 hours, seeds 1–4 (stability only) use `n_estimators=200` for the
     forest.

  Both steps are decided and recorded before seed 0's outer scores exist, and once they exist nothing about seed 0
  changes. These are rules fixed now, not choices made later.
- Pull request 5 (baselines) uses §3's response-model selection, §5's μ̂ and §6–8, so most of the judging machinery
  is built and tested on baselines before any uplift learner runs.
- Phase 7's per-email policies are judged separately with the three-arm propensities. They do not touch these gates
  (D35).
