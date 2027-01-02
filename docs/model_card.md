# Model card: uplift targeting scores

*Phase 10 · 31 December 2026 · Numbers from [reports/evaluation.md](../reports/evaluation.md)*

> **This model failed its test. Don't use it to choose customers for profit.** At a 30% budget its estimated
> profit is $0.0195 per customer above a response model's, with a 95% interval of [−$0.0146, +$0.0560]: no evidence of a difference. It can't be
> told apart from random targeting either (+$0.003 [−$0.027, +$0.029]).

## The model

| | |
| --- | --- |
| **What it predicts** | The change in a customer's two-week profit if they are emailed, in USD |
| **How it was built** | Seven kinds of uplift learner on LightGBM and a causal forest, 42 candidates in all. The choice was made inside each of five training folds ([ADR 0003](decisions/0003-evaluation-protocol.md)) |
| **What was chosen** (seed 0) | S-learner in 3 folds, transformed outcome in 1, class transformation in 1. The class transformation fold predicts the change in the purchase rate, not dollars (D92) |
| **How it is used** | Rank customers by score, drop those at or below zero, and email the rest up to the budget |
| **Status** | Five cross-fitted models, used for judging and for the [decision layer's report](../reports/decision_policy.md). A sixth, the production model, is fitted on every customer: an S-learner on row G4, with fixed settings (D133). **It has never been judged,** and no result on this card is about it. It runs only as a [local demonstration](deployment.md) |

## Data

[Hillstrom](../data/README.md): one randomised email campaign by an online retailer in 2008. 64,000 past customers,
of whom 578 bought (0.90%). Two thirds were emailed. Seven features describe past purchases, location type and channel. No
treatment or outcome information is a feature.

**The economics are illustrative (D03):** a 30% margin, $0.10 per email and a 10% discount for emailed buyers.

## Results

Judged once, on scores from models that never saw the customer. Profit in USD per customer, conversions in percentage points,
95% intervals.

| Policy, 30% budget | Emailed | Profit against emailing no one | Conversions against emailing no one |
| --- | ---: | ---: | ---: |
| **Uplift** | 28.8% | −0.0118 [−0.0495, +0.0201] | +0.189 [+0.110, +0.263] |
| Response model | 30.0% | −0.0313 [−0.0762, +0.0100] | +0.184 [+0.082, +0.280] |
| Random | 30.0% | −0.0146 [−0.0319, +0.0013] | +0.149 [+0.106, +0.189] |
| Email everyone | 100.0% | −0.0486 [−0.1062, +0.0045] | +0.496 [+0.354, +0.632] |

- **Ranking:** the Qini coefficient on profit is −0.0053 [−0.0247, +0.0145]. Zero is what a random order would score.
- **Stability:** the target is missed with all five random seeds. The estimates run from +$0.003 to +$0.038.
- **What the test could see:** a difference of about $0.050 per customer or more, with 80% power.
- **Without the discount:** the 2008 emails carried no discount; it is an assumption. Without it, uplift against the response model is
  −$0.0016 [−$0.0400, +$0.0390], and emailing everyone earned +$0.079 [+$0.007, +$0.144] ([preliminary check](../reports/preliminary_check.md)).

## Intended use

| Use | Suitable? |
| --- | --- |
| Showing how to build and judge an uplift system honestly | **Yes** |
| Demonstrating the decision layer, the API and the monitoring | **Yes,** labelled as a policy that failed its test (D117) |
| Choosing real customers to email in order to earn profit | **No** |
| Measuring the production model on Hillstrom's customers | **No** (L15). It has already seen their outcomes |
| Reading a score as the profit expected from one customer | **No** (L13) |
| Choosing between the men's and women's email for each customer | **No** (L14). The per-email models in Phase 7 only show the method |
| Any other retailer, campaign, season or discount | **No** (L4, L6) |

## Limits

The full list is in [limitations.md](limitations.md). These matter most here:

- **Little signal, few buyers** (L3, L9). The features barely predict purchases, let alone the effect of an email.
- **A small gain could be hidden** (L12). "No evidence of a difference" doesn't mean that there is none.
- **Assumed economics and discount** (L1, L6). The original emails carried no discount.
- **Two weeks only** (L2). Unsubscribes and later purchases aren't seen.
- **No untouched test set** (L5). The protection is a protocol frozen before any model ran, and a single judging run.
- **No fairness audit** (L7). The data has no protected attributes, but location and channel could act as proxies.

## Monitoring

`make monitor` reads each campaign against its control group and checks for drift. It was tested on **invented outcomes only**
([report](../reports/monitoring.md)), so it says nothing about this model's quality. What to do about an alert is in the
[runbook](runbook.md).

## Before anyone uses something like this

1. Replace the illustrative economics with real ones.
2. Find out whether the discount pays, on customers picked at random ([iteration plan](iteration_plan.md)).
3. Test on many more customers: about 400,000 to see a gain of $0.02 per customer, if they are like these.
4. Look for features that say more about how customers react.
5. Keep a random control group, so that the real gain is measured (D11).
