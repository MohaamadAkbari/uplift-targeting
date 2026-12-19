# 0001 — Campaign economics

- **Status:** Accepted (owner, 18 December 2026); values are Assumptions
- **Date:** 2026-12-18
- **Decisions:** D03, D04, D07, D16

## Context

Every targeting decision trades money: an email costs something, a purchase earns a margin, and a discount gives
part of that margin back. Uplift modelling is only worth doing if the economics are stated, because the same model
can be right or wrong depending on what a contact costs. Hillstrom records each customer's `spend` over the two
weeks after the email, so profit can be measured directly instead of assumed per conversion.

## Decision

All amounts are USD per customer over the two-week window (D13), in `configs/economics.yaml`:

| Value | Setting |
| --- | --- |
| Margin | 30% of spend |
| Cost per email | $0.10 |
| Discount to emailed buyers | 10% of spend (main case); 0% reported beside it |

So a customer's profit is `0.30 × spend` if not emailed, and `0.20 × spend − 0.10` if emailed
(`config.customer_profit`). The value of one email is the difference between the two worlds
(`config.email_value`). With a $116.36 basket (D16), that prices the four types at +$23.17, −$11.74, −$0.10 and
−$35.01. Unit tests check these to the cent.

The guardrail (D07) follows from this: a customer whose expected email value is negative is not emailed, even when
budget is left.

The loader refuses a missing value, a discount at or above the margin, and shares outside (0, 1). No experiment can
run on numbers nobody agreed to.

## Alternatives considered

- **A flat value per conversion ($25) and $0.50 per contact.** Simpler, and works on Criteo too. Rejected: it ignores
  basket size, and it can't charge sure things for the discount, which is the cost uplift modelling exists to avoid.
- **No discount.** Then emailing everyone is profitable (+$0.079 per customer [+$0.007, +$0.144]; +$0.131 for the
  men's email), and targeting only trims waste. Kept as the sensitivity case.
- **A 5% discount.** A middle case; not needed once both ends are reported.

## Consequences

- **Emailing everyone doesn't pay under the main case** (D21): −$0.046 per customer [−$0.108, +$0.009], no evidence
  of a gain; the women's email alone loses money (−$0.080 [−$0.143, −$0.021]); `reports/preliminary_check.md`. The
  email-everyone baseline is therefore at or below zero. The budget cap (30%) may not bind, because the guardrail can
  stop sending earlier.
- **The values are illustrative.** Every headline result is reported under both discounts. A conclusion that holds
  under only one is labelled as such.
- **Spend is heavy-tailed** (578 buyers carry all the profit). Profit estimates are noisy; ADR 0002 decides how
  success is judged with that noise.
- On Criteo there is no spend, so profit is not defined there; Criteo is judged on incremental conversions (D10).
