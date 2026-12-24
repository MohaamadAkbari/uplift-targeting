**The uplift policy failed its test ([evaluation](evaluation.md)). This report shows how decisions would be made, not that they pay.**

# The decision layer: budgets, and which email to send (Phase 7)

*Built by `make policy-report` from [decision_policy.json](decision_policy.json), which `make policy` wrote once at commit `cd10e0a`. The rules are in [ADR 0005](../docs/decisions/0005-decision-layer.md) (SHA-256 `9a315160…`), written before anything new here was seen. The values at budgets of 10, 20, 30 and 50% with the discount, and at 30% without it, are the judge's own.*

- **Everything here is descriptive.** The 64,000 customers have already been judged on, so nothing in this report can confirm that a policy pays, or change the verdict.
- **Values** are measured in the trial: USD of profit per customer over two weeks, against emailing no one, with 95% intervals from 2,000 resamples. They are never sums of scores ([L13](../docs/limitations.md)).
- **Many numbers are compared,** so some intervals exclude zero by chance.
- **Economics:** a 30% margin, $0.10 per email and a 10% discount for emailed buyers. These values are illustrative (D03).

## What a budget buys

The judged policy at each budget. It emails only customers whose score is above zero (D07), so it can stop before the budget is spent. **Emailed** is the share it really emails. Random targeting always spends the whole budget.

| Budget | Emailed, 10% discount | Uplift policy, 10% discount | Random, 10% discount | Emailed, no discount | Uplift policy, no discount | Random, no discount |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 5% | 5.0% | -0.0319 [-0.0608, -0.0069] | -0.0024 [-0.0053, +0.0002] | 5.0% | -0.0070 [-0.0322, +0.0143] | +0.0038 [+0.0005, +0.0070] |
| 10% | 10.0% | -0.0354 [-0.0678, -0.0075] | -0.0049 [-0.0106, +0.0004] | 10.0% | -0.0147 [-0.0504, +0.0166] | +0.0077 [+0.0010, +0.0141] |
| 15% | 15.0% | -0.0331 [-0.0686, -0.0035] | -0.0073 [-0.0159, +0.0007] | 15.0% | -0.0010 [-0.0389, +0.0325] | +0.0115 [+0.0015, +0.0211] |
| 20% | 20.0% | -0.0266 [-0.0635, +0.0040] | -0.0097 [-0.0212, +0.0009] | 20.0% | -0.0009 [-0.0399, +0.0337] | +0.0153 [+0.0021, +0.0282] |
| 25% | 24.8% | -0.0230 [-0.0595, +0.0082] | -0.0122 [-0.0265, +0.0011] | 25.0% | +0.0088 [-0.0311, +0.0444] | +0.0191 [+0.0026, +0.0352] |
| 30% | 28.8% | -0.0118 [-0.0495, +0.0201] | -0.0146 [-0.0319, +0.0013] | 30.0% | +0.0199 [-0.0225, +0.0585] | +0.0230 [+0.0031, +0.0422] |
| 35% | 31.8% | -0.0191 [-0.0574, +0.0136] | -0.0170 [-0.0372, +0.0016] | 35.0% | +0.0283 [-0.0155, +0.0692] | +0.0268 [+0.0036, +0.0493] |
| 40% | 34.8% | -0.0174 [-0.0565, +0.0154] | -0.0195 [-0.0425, +0.0018] | 40.0% | +0.0306 [-0.0146, +0.0731] | +0.0306 [+0.0041, +0.0563] |
| 45% | 37.3% | -0.0215 [-0.0604, +0.0111] | -0.0219 [-0.0478, +0.0020] | 45.0% | +0.0297 [-0.0162, +0.0729] | +0.0344 [+0.0046, +0.0634] |
| 50% | 38.4% | -0.0208 [-0.0581, +0.0129] | -0.0243 [-0.0531, +0.0022] | 50.0% | +0.0387 [-0.0084, +0.0826] | +0.0383 [+0.0052, +0.0704] |
| 55% | 39.4% | -0.0218 [-0.0593, +0.0120] | -0.0268 [-0.0584, +0.0025] | 55.0% | +0.0432 [-0.0060, +0.0895] | +0.0421 [+0.0057, +0.0774] |
| 60% | 40.4% | -0.0267 [-0.0664, +0.0088] | -0.0292 [-0.0637, +0.0027] | 60.0% | +0.0424 [-0.0081, +0.0903] | +0.0459 [+0.0062, +0.0845] |

**If the budget doubles, from 30% to 60%:**

- With a 10% discount, the share emailed goes from 28.8% to 40.4%, and the value changes by -0.0149 [-0.0307, -0.0016].
- With no discount, the share emailed goes from 30.0% to 60.0%, and the value changes by +0.0224 [-0.0071, +0.0519].

What each extra 5% of budget adds:

| Budget | 10% discount | No discount |
| --- | ---: | ---: |
| 5% to 10% | -0.0035 [-0.0179, +0.0091] | -0.0077 [-0.0324, +0.0142] |
| 10% to 15% | +0.0024 [-0.0093, +0.0126] | +0.0137 [+0.0002, +0.0279] |
| 15% to 20% | +0.0065 [-0.0009, +0.0149] | +0.0001 [-0.0096, +0.0091] |
| 20% to 25% | +0.0036 [-0.0032, +0.0101] | +0.0097 [+0.0005, +0.0205] |
| 25% to 30% | +0.0112 [+0.0027, +0.0205] | +0.0111 [-0.0019, +0.0258] |
| 30% to 35% | -0.0073 [-0.0137, -0.0023] | +0.0083 [-0.0056, +0.0233] |
| 35% to 40% | +0.0017 [-0.0030, +0.0075] | +0.0023 [-0.0060, +0.0118] |
| 40% to 45% | -0.0041 [-0.0092, -0.0001] | -0.0009 [-0.0083, +0.0063] |
| 45% to 50% | +0.0008 [-0.0034, +0.0060] | +0.0090 [-0.0017, +0.0214] |
| 50% to 55% | -0.0011 [-0.0047, +0.0021] | +0.0046 [-0.0064, +0.0172] |
| 55% to 60% | -0.0048 [-0.0160, +0.0016] | -0.0009 [-0.0193, +0.0138] |

Without the discount, each fold's learner was refitted on that profit, with no new selection (D43). Fold 4's scores are changes in the purchase rate, so there the guardrail checks purchases and not profit (D92).

## Which email to send

Two models score each customer: men's email against none, and women's email against none. The learner was fixed in advance, with no selection (D120).

**Before anything was valued,** a model tried to tell the men's group from the women's by their features. Its AUC is 0.504, against 200 shuffles: p > 0.10. The limit is 0.01.

At the 30% budget, *choice* emails 30.0% of customers, and 59.3% of them get the men's email.

| Policy | AIPW | IPW |
| --- | ---: | ---: |
| **Choice:** each customer's higher-scoring email | -0.0313 [-0.0740, +0.0112] | -0.0354 [-0.0780, +0.0065] |
| Same customers, random email | -0.0251 [-0.0656, +0.0143] | -0.0267 [-0.0675, +0.0126] |
| Same customers, all men's | -0.0300 [-0.0733, +0.0129] | -0.0330 [-0.0762, +0.0104] |
| Same customers, all women's | -0.0202 [-0.0666, +0.0243] | -0.0205 [-0.0667, +0.0236] |
| Random customers, random email | -0.0144 [-0.0321, +0.0025] | -0.0138 [-0.0314, +0.0033] |
| The judged policy, random email | -0.0113 [-0.0477, +0.0226] | -0.0121 [-0.0479, +0.0210] |

The first comparison is the main one: the same customers are emailed, and only the choice of email differs (D121).

| Comparison | AIPW | IPW |
| --- | ---: | ---: |
| **Choice − same customers, random email** | -0.0062 [-0.0262, +0.0124] | -0.0087 [-0.0282, +0.0098] |
| Choice − same customers, all men's | -0.0013 [-0.0263, +0.0235] | -0.0024 [-0.0277, +0.0220] |
| Choice − same customers, all women's | -0.0111 [-0.0423, +0.0170] | -0.0150 [-0.0465, +0.0128] |
| Choice − random customers, random email | -0.0168 [-0.0532, +0.0177] | -0.0217 [-0.0577, +0.0128] |
| Choice − the judged policy, random email | -0.0199 [-0.0505, +0.0109] | -0.0233 [-0.0540, +0.0075] |

"All men's" is the simplest rival, but it was picked after seeing that the men's email did well on average ([preliminary check](preliminary_check.md)). A random email means either one, 50/50.

## The optimiser

This plans 19,200 emails for 64,000 customers from the scores alone. No outcome is used, and no customer list is kept (D126). Totals are shares of the highest total score that ranking reaches without limits.

| Method | No limit per email | At most 9,600 of each |
| --- | ---: | ---: |
| Ranking (greedy when there are limits) | 100.0% | 98.1% |
| Linear program | 100.0% | 99.3% |

- **Without limits,** ranking is exact, because every email costs the same.
- **With limits,** the plan gives up 0.7% of the total score. The greedy rule misses another 1.2% that the linear program finds.
- With equal scores, several plans can reach the same total. That is why a plan with limits is never valued on outcomes (D122).
