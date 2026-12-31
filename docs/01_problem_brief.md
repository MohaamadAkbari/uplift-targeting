# Problem brief: who should get the campaign email?

*Phase 0 · 18 December 2026 · Decisions D01–D27 in the [decision log](decision_log.md) · Numbers from
[`reports/preliminary_check.md`](../reports/preliminary_check.md) (`make preliminary`)*

## 1. The business and the decision

We are a mid-size online apparel retailer. Each campaign, we can send existing customers one of two emails, one
featuring men's merchandise and one women's, or send nothing (D01, D02). The question for every customer is: **which
email, if any, earns us more than it costs?** The system answers it before each send, for every customer on the
list.

## 2. Why "email the likeliest buyers" fails

An email only earns money from customers who buy *because* of it. Every customer is one of four types, and only one
is worth emailing. With our economics and a typical basket of $116.36, one email is worth:

| Type | What the email does | Value of one email |
| --- | --- | ---: |
| Persuadable | Turns a non-buyer into a buyer | **+$23.17** |
| Sure thing | Would have bought anyway, now with our discount | **−$11.74** |
| Lost cause | Won't buy either way | **−$0.10** |
| Do-not-disturb | Would have bought, but the email puts them off | **−$35.01** |

The customers most likely to buy are mostly sure things, and each one costs half of what a persuadable earns. So we
rank customers by how much the email *changes* their behaviour (their uplift), not by how likely they are to buy.

## 3. Economics

We keep 30% of what a customer spends. An email costs $0.10. Emailed customers get a 10% discount on what they buy,
so we keep 20% of their spend (D03). These values are illustrative, not from a real retailer.

With the discount, **emailing everyone doesn't pay** (D21). Per customer, emailing everyone changes profit by
−$0.046 [−$0.108, +$0.009]: no evidence of a gain. The women's email alone loses money (−$0.080 [−$0.143, −$0.021]);
the men's is about break-even (−$0.011 [−$0.079, +$0.054]). Without the discount, emailing everyone earns +$0.079
[+$0.007, +$0.144], and the men's email +$0.131. We keep the discount as the main case and report the no-discount case
beside it (D04).

## 4. What success means

- **The metric:** incremental profit, against sending nothing. Extra purchases and visits are reported beside it
  (D05).
- **The budget:** at most 30% of eligible customers per campaign. It is a ceiling, not a target (D06).
- **The guardrail:** never email a customer whose expected incremental profit is negative (D07).
- **What we must beat:** random selection; emailing everyone; and the likeliest-buyers list (D08).
- **The target:** at the 30% budget, more incremental profit than the likeliest-buyers list, with 95% confidence
  that the gain is above zero. Extra purchases are a second check. We judge on all 64,000 customers by
  cross-fitting, and we report a failure as plainly as a success (D09).

## 5. What the data already tells us

- The email works on behaviour: it lifts conversions by 0.50 points [+0.35, +0.64] and spend by $0.60 per customer.
  It just doesn't lift profit enough to pay for the email and the discount, when sent to everyone.
- Profit is rare and concentrated. Only 578 of 64,000 customers bought (0.90%), and their purchases are all of the
  profit. A 30% held-out test would keep only about 37 buyers who got no email. That is why we judge on all
  customers (D09, D17).
- Some groups look profitable: new customers (+$0.055 for the men's email), multichannel buyers (+$0.080) and
  customers with $500+ past spend (+$0.079). Every one of these intervals includes zero, so finding the profitable
  customers is the model's job.

## 6. Scope and limits

The system is built on the Hillstrom campaign. Criteo's 14 million ad records test whether it scales, judged on
purchases, because they have no spend (D10; cut later, D101). In production, 10% of customers never get the email, so we can measure
real lift every campaign (D11). Deployment is local Docker, with no cloud (D12). Profit counts only the two weeks
after the email; unsubscribes and long-term effects are not observed (D13). Out of scope: email content, send times,
other channels and lifetime value (D14). Full list: [limitations](limitations.md).

## 7. Open questions for Phase 1

1. **The target may fail from noise alone,** even on all 64,000 customers. The protocol is fixed before any model
   runs.
2. **Cross-fitting can leak** if the same scores choose a model and judge it. Selection happens inside each
   training fold; judging uses one outer pass.
3. **A few large baskets drive every profit number.** Phase 2 reports medians and a capped-spend sensitivity.
4. **The economics are illustrative.** Results are reported under the discount and budget sensitivities.
5. **Two-week profit is not lifetime profit.** This is named as a limit, not modelled.
