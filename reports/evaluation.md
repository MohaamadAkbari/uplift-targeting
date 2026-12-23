**FAIL.** At the 30% budget, uplift targeting minus the response model is +0.0195 [-0.0146, +0.0560] USD of profit per customer. The uplift policy emails 28.8% of customers. Against emailing no one, its value is -0.0118 [-0.0495, +0.0201].

No evidence of a difference between the two policies.

The smallest difference this test could detect with 80% power is about 0.050 USD per customer.

# Evaluation: does targeting by uplift pay? (Phase 6)

*Built by `make evaluation` from [evaluation.json](evaluation.json), which `make judge` wrote at commit `1add7c1`, after the folds, the scores' hashes, the leak guard and the baselines had been checked. [ADR 0003](../docs/decisions/0003-evaluation-protocol.md) has the SHA-256 `68912db1…`, the one frozen before any model ran.*

- **The question:** does emailing the customers with the highest predicted uplift earn more than emailing the likeliest buyers? The rules were fixed before any model ran, and this is the one judging run they allow.
- **Economics:** a 30% margin, $0.10 per email and a 10% discount for emailed buyers. These values are illustrative (D03).

**How to read this report**

- **Value** is incremental: against emailing no one, per customer, over two weeks. There are 64,000 customers and 578 buyers.
- **Intervals** are 95%, from 2,000 paired resamples. The intervals don't cover the variation from refitting the models (ADR 0003 §8).
- Seeds 1–4 use the same customers as seed 0, so five passes wouldn't be five independent confirmations.
- The response model is a weak opponent: it can't be told apart from random targeting ([L10](../docs/limitations.md)).
- Only the main gates are put into words. Everything after them is numbers, because with this many comparisons some intervals exclude zero by chance (D111).

## The gates

At the 30% budget and a 10% discount. Profit is in USD per customer, conversions in percentage points. Gates 1 and 3 need the interval against the response model above zero; against random targeting and emailing everyone, a higher estimate is enough (D44). A later gate never rescues an earlier one.

| Gate | Comparison | Difference | Reading | Result |
| --- | --- | ---: | --- | --- |
| **1 · Verdict** | Profit, uplift − response | **+0.0195 [-0.0146, +0.0560]** | no evidence of a difference | **Fail** |
| 1b | Profit, uplift − emailing no one | -0.0118 [-0.0495, +0.0201] | no evidence that it earns or loses money | Not a pass condition |
| 2 | Profit, uplift − random | +0.0028 [-0.0266, +0.0291] | no evidence of a difference | Pass |
| 2 | Profit, uplift − email everyone | +0.0368 [-0.0040, +0.0798] | no evidence of a difference | Pass |
| 3 | Conversions, uplift − response | +0.005 [-0.073, +0.091] | no evidence of a difference | Fail |
| 3 | Conversions, uplift − random | +0.040 [-0.021, +0.104] | no evidence of a difference | Pass |
| 3 | Conversions, uplift − email everyone | -0.307 [-0.422, -0.184] | worse | Fail |

Emailing everyone sends far more emails, and an email adds conversions on average, so a smaller policy is expected to win fewer of them.

Each policy against emailing no one:

| Policy | Emailed | Profit | Conversions |
| --- | ---: | ---: | ---: |
| Uplift | 28.8% | -0.0118 [-0.0495, +0.0201] | +0.189 [+0.110, +0.263] |
| Response model | 30.0% | -0.0313 [-0.0762, +0.0100] | +0.184 [+0.082, +0.280] |
| Random | 30.0% | -0.0146 [-0.0319, +0.0013] | +0.149 [+0.106, +0.189] |
| Email everyone | 100.0% | -0.0486 [-0.1062, +0.0045] | +0.496 [+0.354, +0.632] |

The uplift policy also emails 40% of the customers the response model would email.

AIPW decides, with IPW beside it (D34):

| Outcome | Estimator | Uplift − response | Uplift alone |
| --- | --- | ---: | ---: |
| Profit | AIPW | +0.0195 [-0.0146, +0.0560] | -0.0118 [-0.0495, +0.0201] |
| Profit | IPW | +0.0162 [-0.0173, +0.0526] | -0.0121 [-0.0500, +0.0197] |
| Conversions | AIPW | +0.005 [-0.073, +0.091] | +0.189 [+0.110, +0.263] |
| Conversions | IPW | +0.003 [-0.077, +0.089] | +0.187 [+0.110, +0.260] |

Gate 1 with other random seeds for the bootstrap (D85):

| Bootstrap seed | Uplift − response |
| --- | ---: |
| 0 (the verdict) | +0.0195 [-0.0146, +0.0560] |
| 1 | +0.0195 [-0.0148, +0.0557] |
| 2 | +0.0195 [-0.0168, +0.0543] |
| 3 | +0.0195 [-0.0164, +0.0559] |
| 4 | +0.0195 [-0.0139, +0.0558] |

## Gate 4: other discounts and budgets

Reported, not gated. One setting changes at a time (D109).

Profit, in USD per customer:

| Setting | Emailed | Uplift alone | − response | − random | − everyone |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Main: 30% budget, 10% discount** | 28.8% | -0.0118 [-0.0495, +0.0201] | +0.0195 [-0.0146, +0.0560] | +0.0028 [-0.0266, +0.0291] | +0.0368 [-0.0040, +0.0798] |
| 30% budget, no discount | 30.0% | +0.0199 [-0.0225, +0.0585] | -0.0016 [-0.0400, +0.0390] | -0.0030 [-0.0364, +0.0296] | -0.0566 [-0.1051, -0.0061] |
| 10% budget, 10% discount | 10.0% | -0.0354 [-0.0678, -0.0075] | -0.0301 [-0.0643, +0.0020] | -0.0306 [-0.0596, -0.0051] | +0.0132 [-0.0310, +0.0602] |
| 20% budget, 10% discount | 20.0% | -0.0266 [-0.0635, +0.0040] | -0.0235 [-0.0610, +0.0117] | -0.0169 [-0.0479, +0.0094] | +0.0220 [-0.0198, +0.0672] |
| 50% budget, 10% discount | 38.4% | -0.0208 [-0.0581, +0.0129] | +0.0095 [-0.0265, +0.0473] | +0.0036 [-0.0244, +0.0309] | +0.0279 [-0.0119, +0.0695] |

Conversions, in percentage points:

| Setting | Emailed | Uplift alone | − response | − random | − everyone |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Main: 30% budget, 10% discount** | 28.8% | +0.189 [+0.110, +0.263] | +0.005 [-0.073, +0.091] | +0.040 [-0.021, +0.104] | -0.307 [-0.422, -0.184] |
| 30% budget, no discount | 30.0% | +0.168 [+0.083, +0.251] | -0.016 [-0.093, +0.066] | +0.019 [-0.050, +0.085] | -0.328 [-0.436, -0.212] |
| 10% budget, 10% discount | 10.0% | +0.027 [-0.028, +0.080] | -0.042 [-0.104, +0.020] | -0.023 [-0.073, +0.028] | -0.469 [-0.592, -0.333] |
| 20% budget, 10% discount | 20.0% | +0.106 [+0.036, +0.175] | -0.053 [-0.127, +0.022] | +0.007 [-0.053, +0.066] | -0.390 [-0.507, -0.266] |
| 50% budget, 10% discount | 38.4% | +0.190 [+0.101, +0.274] | -0.062 [-0.158, +0.035] | -0.058 [-0.128, +0.009] | -0.306 [-0.415, -0.193] |

Without the discount, each fold's chosen learner was refitted on the new profit, with no new selection (D43).

Fold 4 chose class transformation, which learns from purchases and not from profit. So the scores there are the same with and without the discount, and the guardrail checks purchases (D92).

## Gate 5: the whole protocol with other seeds

Gate 1 passes for 0 of the 5 seeds. The estimates run from +0.0033 to +0.0379 USD per customer. Each seed has its own folds, selection and models. Seed 0 decides.

| Seed | Emailed | Uplift − response | Uplift alone |
| --- | ---: | ---: | ---: |
| 0 (the verdict) | 28.8% | +0.0195 [-0.0146, +0.0560] | -0.0118 [-0.0495, +0.0201] |
| 1 | 30.0% | +0.0033 [-0.0283, +0.0353] | -0.0145 [-0.0498, +0.0180] |
| 2 | 28.0% | +0.0070 [-0.0264, +0.0407] | -0.0075 [-0.0427, +0.0241] |
| 3 | 28.0% | +0.0107 [-0.0281, +0.0498] | -0.0240 [-0.0575, +0.0061] |
| 4 | 26.8% | +0.0379 [-0.0019, +0.0812] | -0.0046 [-0.0358, +0.0221] |

## With the largest baskets capped

Every customer's spend is capped at $362.20 ([ADR 0004](../docs/decisions/0004-capped-spend-sensitivity.md)). The policies are the same. This is a robustness check, not a profit figure to quote.

| Gate | Estimator | Main | Capped |
| --- | --- | ---: | ---: |
| Gate 1 | AIPW | +0.0195 [-0.0146, +0.0560] | +0.0191 [-0.0128, +0.0533] |
| Gate 1 | IPW | +0.0162 [-0.0173, +0.0526] | +0.0163 [-0.0156, +0.0507] |
| Gate 1b | AIPW | -0.0118 [-0.0495, +0.0201] | -0.0102 [-0.0440, +0.0181] |
| Gate 1b | IPW | -0.0121 [-0.0500, +0.0197] | -0.0109 [-0.0448, +0.0173] |

- Gate 1: this gate doesn't depend on the largest baskets.
- Gate 1b: this gate doesn't depend on the largest baskets.

## Qini curves

How much is gained by emailing the top-ranked customers first, with no guardrail. The dashed line is random targeting. The bands are 95% intervals at each point.

![Qini curve on profit](figures/qini_profit.png)

![Qini curve on conversions](figures/qini_conversion.png)

The Qini coefficient is the area between the curve and the dashed line. Compare it within this data only.

| Outcome | Ranking | Qini coefficient | Area under the curve |
| --- | --- | ---: | ---: |
| Profit | Uplift | -0.0053 [-0.0247, +0.0145] | -0.0296 [-0.0682, +0.0044] |
| Profit | Response model | -0.0036 [-0.0208, +0.0133] | -0.0279 [-0.0672, +0.0082] |
| Conversions | Uplift | -0.001 [-0.044, +0.045] | +0.247 [+0.163, +0.329] |
| Conversions | Response model | +0.016 [-0.027, +0.058] | +0.264 [+0.166, +0.358] |

Profit per **emailed** customer among the top-ranked, in USD:

| Top | Uplift ranking | Response ranking |
| --- | ---: | ---: |
| 10% | -0.3543 [-0.6780, -0.0750] | -0.0529 [-0.2629, +0.1403] |
| 20% | -0.1330 [-0.3176, +0.0198] | -0.0153 [-0.1770, +0.1353] |
| 30% | -0.0303 [-0.1562, +0.0805] | -0.1042 [-0.2540, +0.0335] |
| 50% | -0.0601 [-0.1429, +0.0179] | -0.0604 [-0.1572, +0.0293] |

## Calibration by tenths

Customers are ranked by uplift score inside each fold and cut into ten equal groups. A calibrated score would match the measured uplift.

Fold 4 chose class transformation, whose score is a change in the purchase rate, so it is left out: a rate can't be compared with dollars (D110).

| Tenth | Customers | Mean score, USD | Measured uplift, USD |
| --- | ---: | ---: | ---: |
| 1 (highest) | 5,120 | +0.1988 | -0.3655 [-0.7433, -0.0517] |
| 2 | 5,120 | +0.0737 | +0.0563 [-0.0960, +0.2063] |
| 3 | 5,120 | +0.0353 | +0.2043 [+0.0697, +0.3519] |
| 4 | 5,120 | +0.0094 | -0.0839 [-0.2330, +0.0505] |
| 5 | 5,120 | -0.0106 | -0.1956 [-0.3996, -0.0269] |
| 6 | 5,120 | -0.0332 | -0.0477 [-0.1970, +0.1067] |
| 7 | 5,120 | -0.0629 | +0.0878 [+0.0037, +0.1908] |
| 8 | 5,120 | -0.1039 | +0.0047 [-0.1535, +0.1479] |
| 9 | 5,120 | -0.1754 | +0.0192 [-0.2526, +0.2560] |
| 10 | 5,120 | -0.3979 | -0.1597 [-0.4019, +0.0556] |
