# 0002 — Success target and how it is judged

- **Status:** Accepted (owner, 18 December 2026); the protocol's details are Deferred to Phase 1
- **Date:** 2026-12-18
- **Decisions:** D05, D06, D08, D09, D17

## Context

The project succeeds if uplift targeting earns more than the alternatives a marketing team would actually use. The
obvious alternative is a response model: email the customers most likely to buy. That is the comparison that
matters.

The data is thin. Only 578 of 64,000 customers bought anything (0.90%), and the no-email arm has 122 buyers. A 30%
held-out test would keep about 37 of them (D17). A profit interval built on 37 control buyers would be wide enough to
hide almost any real gain. A target judged that way would test the noise, not the model.

## Decision

**The target:** at the 30% budget (D06), the uplift policy earns more incremental profit than the response-model
policy, and the 95% bootstrap interval of the difference lies above zero.

**It must also beat** random targeting and emailing everyone (D08). **A secondary gate** applies the same test to
incremental conversions. A result that passes on profit but fails on conversions (or the reverse) is reported as
such.

**How it is judged:** 5-fold cross-fitting on all 64,000 customers. Each customer's score comes from a model that did
not see that customer, so every buyer is used once for judging. The policy's value is estimated from these
out-of-fold scores, using the randomised arms.

**A failure is reported, not hidden.** If the interval crosses zero, the write-up says so and shows what the data
could and could not detect.

## What Phase 1 must specify before any model runs

1. **The fold scheme:** stratified by arm and by conversion, with a fixed seed.
2. **Nested selection:** every choice (learner, hyperparameters, the response-model baseline's settings) is made
   inside each training fold. The outer out-of-fold scores are used once, to judge. No score both chooses and judges.
3. **The bootstrap:** resample customers (keeping their arm), refit nothing, and recompute both policies' values,
   paired, so the interval is on the difference.
4. **The order the gates are read:** profit against the response model; then against random and email-everyone; then
   conversions; then the discount and budget sensitivities.
5. **The multi-treatment case (D02):** whether the target applies to *any email vs none* only, with the choice of email
   reported separately in Phase 7.

## Alternatives considered

- **A 30% held-out test, read once.** The usual design, and the one P01 used. Rejected: about 37 control buyers, too
  few for a profit interval.
- **Conversions as the primary gate.** Less noisy, but conversions ignore basket size and the discount's cost.
  Kept as the secondary gate.
- **A fixed lift target (for example +20% over emailing everyone).** Under ADR 0001, emailing everyone earns about
  nothing (−$0.046 per customer [−$0.108, +$0.009]), so a percentage of it isn't meaningful.
- **No target.** Rejected: the project should be able to fail.

## Consequences

- Cross-fitting is more work than a single split, and it is easy to leak. Phase 1's protocol, and a test that refuses
  a judging run if selection touched the outer folds, are the safeguards.
- There is no untouched test set. The safeguard instead is that the protocol is written and committed before any
  model is fitted.
- The target may still fail from noise alone. That would be a finding about the data, and the write-up treats it as
  one.
