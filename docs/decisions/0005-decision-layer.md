# 0005 — Decision layer: which email to send, and what a budget buys

- **Status:** Accepted when the owner approves it on pull request 8
- **Date:** 2026-12-23
- **Decisions:** D119–D126 ([Phase 7 brief](../07_manager_brief_phase7.md))
- **Relation to [ADR 0003](0003-evaluation-protocol.md):** none of this touches its gates or its verdict, which is FAIL and
  final (D115). ADR 0003 set the per-email analysis aside for this phase (D35)

## Context

Two analyses were planned before any model ran: choosing the email per customer (D02, D35) and a budget simulator. Both use
data that has already been judged on, so neither can confirm anything.

**What had been seen when this was written:** everything in `reports/evaluation.md`, and profit by email in the preliminary
check: −$0.011 per customer for the men's email, −$0.080 for the women's. No per-email model had been fitted on real
outcomes.

## Decision

### 1. Status

Both analyses are **descriptive**. They can't change the verdict, and they aren't evidence that a policy earns money.

### 2. Per-email scores

- Two S-learners on grid row G4: men's email against none, and women's email against none. Profit at the 10% discount.
- **No selection.** S-G4 is the candidate chosen most often in Phase 5 (6 of 25 folds), so no result decided it.
- Seed 0's outer folds. Each model is fitted on its two arms in the training folds, and scores everyone in the held-out fold.

### 3. Policies, at the 30% budget

A customer's best email is the one with the higher score; a tie goes to the men's. In each fold, customers are ranked by
their best score. The top 30% are emailed, and only those above zero (as ADR 0003 §6).

| Policy | Who | Which email |
| --- | --- | --- |
| **Choice** | As above | Each customer's best |
| Same customers, random email | As above | 50/50 |
| Same customers, men's / women's | As above | One email for all |
| Random customers, random email | Any 30% | 50/50 |
| The judged policy | ADR 0003's uplift policy | 50/50 (D35) |

**The main comparison is *choice* minus *same customers, random email*.** Only the choice of email differs, so it answers one
question. "Men's for all" is shown because it is the simplest rival, but it was picked after seeing that the men's email did
better.

### 4. Values

- AIPW with the three observed arm shares (D40), IPW beside it. For email a:
  Γᵃ = μ̂ₐ − μ̂₀ + 1(A = a)(Y − μ̂ₐ)/eₐ − 1(A = none)(Y − μ̂₀)/e₀. The outcome models use row G3, one per arm, cross-fitted.
- A policy's value is the mean of πᵐΓᵐ + πʷΓʷ. The paired bootstrap resamples the three arms separately (D57), with 2,000
  resamples and seed 0.
- **First, the men's and women's groups must pass the shuffle test on their features** (p ≥ 0.01, D69). If they fail, nothing
  per email is valued.

### 5. The budget simulator

- The judged uplift policy (seed 0, with its guardrail) at budgets of 5%, 10%, …, 60%, at the 10% discount and at none.
  Random targeting is beside it.
- **Marginal value** is the paired difference between two budgets. The headline is 30% → 60%, "if the budget doubles".
- At 10, 20, 30 and 50%, and at 30% without the discount, the values must equal those in `reports/evaluation.json`.

### 6. Reported once

One command computes everything and saves it in `reports/decision_policy.json`. It refuses to run again without a reason.

## Alternatives considered

- **Nested selection for each email.** More looks at used data, for an analysis that can't confirm anything.
- **Skip the per-email analysis.** Choosing the message is half of the business decision (D02), and the method is worth
  showing.
- **Three arms in one model.** Fine in principle, but it would be a new learner that Phase 5 never tested.

## Consequences

- The main comparison can detect a difference of about $0.023 per customer (80% power, estimated on shuffled data).
- A real answer needs a new campaign. Phase 10 designs it.
