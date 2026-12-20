# ML formulation

*Phase 1, step 1 · 19 December 2026 · ML engineer · Builds on the [problem brief](01_problem_brief.md),
[ADR 0001](decisions/0001-economics.md), [ADR 0002](decisions/0002-success-target.md) and the
[completion plan](01c_manager_completion_plan.md) (D32–D38). New decisions: D39–D42, **Proposed** until the manager's
review of PR 3. The data facts below come from the feature columns and arm counts only. No outcome was examined by
feature (D26), and no model has been fitted.*

This document turns the business question into precise estimands, metrics and policies. **How** they are estimated
and judged (the folds, nested selection, the bootstrap and the gate order) is ADR 0003, step 2 of PR 3. Nothing here
depends on a model's results.

## 1. Unit, action and outcome window

| | |
| --- | --- |
| **Unit** | One customer in one campaign: a row of the Hillstrom file, 64,000 in all. All 64,000 are *eligible* (D42) |
| **Action** | a ∈ {none, men's email, women's email} (D02). The **main** analysis pools the emails: T = 1 if emailed, 0 if not (D35) |
| **Timing** | The features describe the customer *before* the send. The outcomes are the two weeks after it (D13) |
| **Assignment** | Randomised by the retailer at the customer level: 21,306 none, 21,307 men's, 21,387 women's. 42,694 emailed (66.7%) |

## 2. Outcomes

Every outcome is measured over the two-week window. In the data, spend > 0 exactly when conversion = 1, and
conversion = 1 only when visit = 1.

| Outcome | Definition | Role |
| --- | --- | --- |
| **Y_profit** | `customer_profit(spend, T, econ)`: 0.30 × spend if not emailed; (0.30 − d) × spend − $0.10 if emailed, where d is the discount rate in force (D03, D04) | **Primary** |
| Y_conv | `conversion` (0/1) | Secondary gate (D09) |
| Y_visit | `visit` (0/1) | Reported only (D05) |
| Y_spend | `spend` (USD) | Reported only |

Y_profit depends on the action by construction: an emailed non-buyer earns −$0.10, and an emailed buyer pays back
the discount. That is intended. It is what charges a sure thing for an email it didn't need.

## 3. Estimands

With potential outcomes Y(1) (emailed) and Y(0) (not emailed), the conditional average treatment effect for an
outcome Y is

> **τ_Y(x) = E[Y(1) − Y(0) | X = x]**

- **Primary estimand: τ_profit(x)**, the expected incremental two-week profit of emailing a customer with features x,
  under the economics in force. In terms of spend, it is (0.30 − d)·E[spend(1) | x] − 0.10 − 0.30·E[spend(0) | x].
- **Secondary estimand: τ_conv(x)**, the change in purchase probability.
- **Per email (Phase 7 only):** τ_m(x) and τ_w(x), each email against no email. These do not enter the D09 verdict
  (D35).
- **Average effects**, for reference: ATE_profit = −$0.046 and ATE_conv = +0.50 points under the main economics
  (`reports/preliminary_check.md`).

**Discount sensitivity (D41).** τ_profit changes with the discount: τ at 0% = τ at 10% + 0.10·E[spend(1) | x]. Each
learner is fitted on Y_profit built with the discount being evaluated. The 0% case is a **refit**, not a rescaling.
That keeps every learner a plain CATE learner on one outcome, and the cost is small (64,000 rows).

### Identification

Randomisation gives the three conditions that make τ estimable from this data. Phase 2 checks the first.

1. **Ignorability:** assignment is independent of (Y(0), Y(1)) given x, and in fact unconditionally. Phase 2 tests
   this with a propensity model (AUC ≈ 0.5) and balance checks.
2. **Overlap:** every customer had a known, non-trivial chance of each action (⅓ per arm; ⅔ for any email).
3. **Consistency and no interference (SUTVA):** a customer's outcome depends only on their own email. This is
   plausible for individual emails. It is assumed, not tested.

**Propensities (D40).** The policy-value estimators use the **observed arm shares** as known propensities:
e = 42,694 / 64,000 = 0.6671 for any email, and each arm's share for the per-email analysis. They are not estimated
from x. This is the design, and with these values the IPW value of "email everyone" equals the difference in arm
means exactly, so the estimators reproduce `reports/preliminary_check.md`.

## 4. Features

| Feature | Type | Values | Use |
| --- | --- | --- | --- |
| `recency` | integer | 1–12, months since last purchase | Numeric |
| `history` | float | $29.99–$3,345.93, past-year spend | Numeric |
| `mens` | 0/1 | Bought men's merchandise in the past year | Binary. **Not the treatment** |
| `womens` | 0/1 | Bought women's merchandise in the past year | Binary. **Not the treatment** |
| `newbie` | 0/1 | New customer in the past year | Binary |
| `zip_code` | category | Rural, Surburban (the publisher's spelling), Urban | One-hot |
| `channel` | category | Phone, Web, Multichannel | One-hot |

Every customer has `mens = 1` or `womens = 1`, or both. There are no missing values.

**Excluded:**
- `segment` is the treatment.
- `visit`, `conversion` and `spend` are the outcomes.
- `history_segment` is dropped (D39). It is `history` cut into seven bins: every bin's minimum and maximum fall inside
  its label, so it carries no information beyond `history`.

**The leakage trap in this dataset:** `mens` and `womens` sound like the two emails, but they are past-purchase
flags. Treatment enters a model only through T (or the arm), never through a feature column. The Phase 3 pipeline
builds features from the seven columns above, by name, and a test fails if `segment`, `visit`, `conversion` or
`spend` ever reaches the feature matrix.

## 5. Policies

A policy π maps features to an action. In the main analysis, π(x) ∈ {0, 1}, and "email" means one of the two emails
chosen 50/50, as in the trial (D35).

**The uplift policy at budget b (D06, D07).** Rank customers by predicted τ̂_profit, from highest to lowest. Email
customer i only if

> τ̂_profit(x_i) > 0 **and** rank(i) ≤ b·n

The budget b is a share of the eligible customers, n = 64,000 (D42). It is a cap: the guardrail can stop the policy
earlier, and then fewer than b·n customers are emailed. That count is reported.

**Baselines (D08, D36):**

| Policy | Rule |
| --- | --- |
| None | Email no one. This is the reference: its incremental value is 0 by definition |
| Email everyone | π ≡ 1 (any email); also each email alone, for reference |
| Random at b | Email a random b·n customers. Its expected incremental value is b × ATE, computed analytically, not from one draw |
| **Response model at b** | Rank by predicted P(conversion \| emailed, x), from a model fitted on emailed customers only. Email the top b·n, with **no guardrail**: it has no estimate of uplift to apply one to. Ranking by expected spend is a sensitivity |

## 6. Policy value

The quantity the business is paid in is the **incremental profit per eligible customer** of a policy against
emailing no one:

> **ΔV(π) = E[π(X)·(Y(1) − Y(0))] = E[π(X)·τ(X)]**

It is estimated as an average of per-customer **pseudo-outcomes** Γ_i over the customers the policy emails:
ΔV̂(π) = (1/n) Σ π(x_i)·Γ_i. Multiply by 64,000 for a campaign total.

- **IPW:** Γ_i = T_i·Y_i / e − (1 − T_i)·Y_i / (1 − e).
- **AIPW (primary, D34):** Γ_i = μ̂₁(x_i) − μ̂₀(x_i) + T_i·(Y_i − μ̂₁(x_i)) / e − (1 − T_i)·(Y_i − μ̂₀(x_i)) / (1 − e),
  where μ̂_t are outcome models fitted without customer i (ADR 0003 fixes how).

Both are unbiased here, because e is known. AIPW is chosen for its lower variance. Both are reported. The same
formulas with Y_conv give incremental conversions.

## 7. Metrics

| Level | Metric | Definition |
| --- | --- | --- |
| **Business (primary)** | **ΔV at b = 30%** | Incremental profit per eligible customer of the uplift policy (§5–6) |
| Business | ΔV at 10/20/50% | The same at the sensitivity budgets (D06) |
| Business | Incremental conversions at b | §6 with Y_conv |
| Business | Customers emailed | How many the guardrail allows, out of b·n |
| ML | **Qini curve on profit** | Rank by τ̂, then G(q) = (1/n) Σ over the top q·n of Γ_i, for q from 0 to 1. Without the guardrail, so learners are compared on ranking alone |
| ML | Qini coefficient | The area between G(q) and the random line q·ΔV̂(everyone), in $ per customer. Comparable within this data only |
| ML | AUUC | The area under G(q) itself |
| ML | Uplift@k | Mean Γ_i among the top k% (per targeted customer), k = 10, 20, 30, 50 |
| ML | Calibration by decile | Mean τ̂ vs mean Γ_i within deciles of τ̂ (Phase 6) |

The same metrics on Y_conv give the conversion versions. Accuracy, AUC or log-loss on the outcome are **not** uplift
metrics and are not used to judge (a pitfall named in the README).

## 8. The success target as estimands

The D09 gate in symbols, on 5-fold cross-fitted scores for all 64,000 customers, at b = 30% under the main economics:

> **ΔV̂(π_uplift) − ΔV̂(π_response) > 0, with the 95% paired-bootstrap interval of the difference above zero**

Then, in order: against random and email-everyone; the same test on incremental conversions; and the discount and
budget sensitivities. The fold scheme, nested selection, bootstrap and gate order are fixed in ADR 0003 before any
model runs.

## 9. Decided here

| ID | Decision | Why |
| --- | --- | --- |
| D39 | **`history_segment` is not a feature** | It is `history` in seven bins; every bin's range sits inside its label. A duplicate adds nothing for trees, and it would double-count `history` in any linear base learner |
| D40 | **Propensities are the observed arm shares** (0.6671 for any email; each arm's share per email), not estimated | It is the design. It makes IPW for "email everyone" equal the difference in means exactly. An estimated propensity would add noise to a known quantity |
| D41 | **The discount sensitivity refits learners on Y_profit at 0%**; it does not rescale the 10% scores | τ at 0% isn't a fixed transform of τ at 10% without a separate spend model; a refit keeps each learner one learner on one outcome |
| D42 | **All 64,000 customers are eligible, and the budget is a share of them** | Hillstrom's customers are all past-year buyers who were mailable. There is no separate eligibility rule in the data |

## 10. Left to ADR 0003 (step 2)

- The outer fold scheme and seeds (ADR 0002 point 1).
- Nested selection: the inner folds, the selection criterion (proposed: inner Qini on profit from AIPW scores), and
  the learner grids (point 2).
- How the AIPW outcome models μ̂_t are fitted without customer i (cross-fitted inside the outer folds).
- The paired bootstrap (point 3) and the gate order (point 4).
- The leak guard that refuses a judging run.
