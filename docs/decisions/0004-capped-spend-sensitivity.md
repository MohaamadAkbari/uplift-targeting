# 0004 — Capped-spend sensitivity for the judging run

- **Status:** Accepted (owner, 21 December 2026, on pull request 4)
- **Date:** 2026-12-21
- **Decisions:** D61, D67 ([Phase 2 brief](../03_manager_brief_phase2.md), H1)
- **Relation to [ADR 0003](0003-evaluation-protocol.md):** adds one reported check. It changes nothing in ADR 0003,
  whose text stays frozen (D59)

## Context

Profit comes from 578 buyers, so a few large baskets could drive the verdict. The completion plan answered this with a
sensitivity that caps spend at the 99th percentile of buyer spend. That cap does nothing: the 99th percentile is
$499.00, which is also the maximum, so no customer would change.

| Cap (percentile of buyer spend) | Value | Buyers capped | Spend removed |
| --- | ---: | ---: | ---: |
| 90th | $256.49 | 58 | 10.5% |
| **95th** | **$362.20** | **28** | **3.6%** |
| 97.5th | $444.67 | 15 | 1.1% |
| 99th (the plan) | $499.00 | 0 | 0.0% |

**What had been seen when this was written:**

- the Phase 0 report, including profit by arm and the descriptive segment table (D26);
- the pooled spend distribution of all buyers, including the table above;
- the balance of the features across arms (the Phase 2 brief's dry run), which involves no outcome.

No model of any outcome had been fitted. No uplift or policy value had been computed under any cap.

## Decision

1. **The cap is $362.20,** the 95th percentile of spend among all 578 buyers, all arms together. It is a fixed number:
   it is never recomputed by arm, fold or resample.
2. **The capped outcome** is `customer_profit(min(spend, 362.20), T)`. Every customer is capped the same way, emailed
   or not. The email cost isn't affected.
3. **Only the judging changes.** The learners, their selection, the scores and both policies stay exactly as in the
   main run. The outcome models μ̂ are refitted on capped profit, with the same configuration and outer folds (ADR 0003
   §5), and Γ is rebuilt from them.
4. **Scope:** gates 1 and 1b at the main settings (30% budget, 10% discount, seed 0), with the same paired bootstrap.
   AIPW is primary, with IPW beside it.
5. **It is computed once, inside `make judge`,** never before. ADR 0003 §10 applies to capped Γ too.
6. **It is reported only.** It can't change the result line, and it can't rescue or overturn a gate. For gate 1 and for
   gate 1b, the report shows the main and capped intervals side by side and says one of two things (D67):
   - they agree on being above zero or not: *"this gate doesn't depend on the largest baskets"*;
   - they disagree: *"this gate is sensitive to the largest baskets"*.

## Alternatives considered

- **The 99th percentile (the plan).** It changes nothing, so it can't test anything.
- **The 97.5th percentile.** It touches 15 buyers and 1.1% of spend, too little to be a real test.
- **The 90th percentile.** It removes 10.5% of spend, so it measures a clearly different outcome.
- **Refit and reselect the learners on capped profit.** That tests a different system, not this verdict, and repeats
  the costliest step.
- **Drop the largest buyers.** That discards real purchases and breaks the frozen 64,000-customer analysis.

## Consequences

- **Capped incremental profit can be higher or lower than the main result.** Capping an emailed buyer lowers it;
  capping a buyer in the no-email arm raises it. So it is not a cautious estimate of the real gain (D67). It is a
  robustness check, never a profit figure to quote.
- Expect a modest effect. The cap lowers the variance of spend per customer by 14%; most of the noise comes from
  having few buyers, which no cap fixes.
- The cap was chosen after seeing the spend distribution, so it is not blind. It was fixed before any result it could
  influence.
- Phase 6 must fit one more set of outcome models.
