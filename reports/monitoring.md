**Every outcome here is invented. This tests the monitors, not the policy, which failed its test.** ([Evaluation](evaluation.md))

# Monitoring: would we notice? (Phase 9)

*Built by `make monitor-report` from [monitoring.json](monitoring.json), which `make monitor-scenarios` wrote once, at commit `9425884`. The rules, limits and seeds were fixed before that run (D151). What to do about an alert is in the [runbook](../docs/runbook.md).*

**4 of 4 scenarios went as expected.**

## The four scenarios

Each one is 8 campaigns of 64,000 customers, sent by the real batch job and read by `make monitor`. Whatever changes, changes from campaign 5 on.

| Scenario | From campaign 5 | Expected | What happened | Result |
| --- | --- | --- | --- | --- |
| **S0 Healthy** | Nothing changes | No alert | No alert | As expected |
| **S1 Dead email** | The email's effect is zero | Lift alert by campaign 8 (about 98% likely) | Lift alert at campaign 8 | As expected |
| **S2 New customers** | 40% of customers are replaced by new ones, with the features of recent web customers | Look on newbie and channel, and no drift alert | Look on newbie and channel at campaigns 5, 6, 7, 8 | As expected |
| **S3 Broken send** | 10% of control customers are emailed | Broken-experiment alert, and no lift shown | Broken-experiment alert at campaigns 5, 6, 7, 8 | As expected |

**What to take from it**

- **S1: the alert came at campaign 8,** the 4th with a dead email. The 3 before it still read "ok".
- **"Ok" doesn't mean that the email pays.** The invented email adds purchases, and still loses about $0.05 per customer on the list, because of its cost and its discount. The lift alert only asks whether the email changes anything.
- **One path per scenario proves little.** How often the rules are right is in the next table.

## How often the lift alert is right

From 20,000 draws of 8 campaigns (`make monitor-rehearsal`). The run starts only if these match the values set beforehand.

| Situation | Found | Set beforehand |
| --- | --- | --- |
| Healthy: one campaign shows no clear lift | 47.1% | 47.2% ± 1.5 |
| No effect: one campaign shows a lift | 1.6% | 1.6% ± 0.5 |
| Healthy: 4-campaign false alarm, at any point in 8 | 2.3% | 2.3% ± 0.7 |
| Email dead from campaign 5: alarm at campaign 8 | 97.9% | 97.9% ± 0.7 |
| Effect halved from campaign 5: alarm at campaign 8 | 36.7% | 36.4% ± 1.5 |

- **A dead email is found, but slowly.** A halved effect is missed more often than not.
- These figures assume that a customer's purchases in one campaign say nothing about the next one. Real customers have habits ([L16](../docs/limitations.md)).

## Every reading

Purchases are in percentage points, with 95% intervals: customers on the list minus control customers who would have been on it. Profit is in USD per customer on the list, over all campaigns so far, and never raises an alert (D149).

**S0 Healthy**

| Campaign | This campaign | Last 4 together | Profit | Highest PSI | Alerts |
| --- | --- | --- | --- | --- | --- |
| 1 | +0.58 [+0.11, +0.86] | too early | too early | 0.00 | – |
| 2 | +0.67 [+0.24, +0.93] | too early | too early | 0.00 | – |
| 3 | +0.03 [-0.56, +0.43] | too early | too early | 0.00 | – |
| 4 | +0.45 [+0.01, +0.72] | +0.43 [+0.22, +0.60] | -0.048 [-0.141, +0.046] | 0.00 | – |
| 5 | +0.13 [-0.44, +0.52] | +0.32 [+0.09, +0.51] | -0.083 [-0.175, +0.010] | 0.00 | – |
| 6 | +0.57 [+0.08, +0.87] | +0.30 [+0.06, +0.48] | -0.078 [-0.160, +0.004] | 0.00 | – |
| 7 | +0.44 [-0.05, +0.76] | +0.40 [+0.18, +0.58] | -0.072 [-0.146, +0.002] | 0.00 | – |
| 8 | +0.38 [-0.10, +0.67] | +0.38 [+0.15, +0.56] | -0.091 [-0.163, -0.019] | 0.00 | – |

**S1 Dead email**

| Campaign | This campaign | Last 4 together | Profit | Highest PSI | Alerts |
| --- | --- | --- | --- | --- | --- |
| 1 | +0.58 [+0.11, +0.86] | too early | too early | 0.00 | – |
| 2 | +0.38 [-0.15, +0.72] | too early | too early | 0.00 | – |
| 3 | +0.22 [-0.34, +0.58] | too early | too early | 0.00 | – |
| 4 | +0.48 [-0.00, +0.78] | +0.41 [+0.19, +0.59] | -0.070 [-0.160, +0.020] | 0.00 | – |
| 5 | +0.31 [-0.08, +0.51] | +0.35 [+0.13, +0.52] | -0.076 [-0.154, +0.003] | 0.00 | – |
| 6 | -0.10 [-0.59, +0.19] | +0.23 [+0.02, +0.39] | -0.096 [-0.168, -0.025] | 0.00 | – |
| 7 | +0.17 [-0.23, +0.39] | +0.21 [+0.02, +0.36] | -0.092 [-0.155, -0.029] | 0.00 | – |
| 8 | -0.24 [-0.78, +0.11] | +0.03 [-0.17, +0.19] | -0.100 [-0.158, -0.043] | 0.00 | lift |

**S2 New customers**

| Campaign | This campaign | Last 4 together | Profit | Highest PSI | Alerts |
| --- | --- | --- | --- | --- | --- |
| 1 | +0.61 [+0.14, +0.90] | too early | too early | 0.00 | – |
| 2 | +0.60 [+0.15, +0.88] | too early | too early | 0.00 | – |
| 3 | +0.29 [-0.21, +0.60] | too early | too early | 0.00 | – |
| 4 | +0.61 [+0.14, +0.90] | +0.53 [+0.32, +0.69] | -0.038 [-0.121, +0.046] | 0.00 | – |
| 5 | +0.11 [-0.45, +0.49] | +0.40 [+0.18, +0.57] | -0.072 [-0.155, +0.010] | 0.21 (channel) | – |
| 6 | +0.69 [+0.26, +0.95] | +0.42 [+0.21, +0.59] | -0.060 [-0.133, +0.014] | 0.21 (channel) | – |
| 7 | +0.25 [-0.28, +0.61] | +0.41 [+0.19, +0.59] | -0.063 [-0.128, +0.003] | 0.21 (channel) | – |
| 8 | +0.62 [+0.13, +0.93] | +0.42 [+0.19, +0.60] | -0.044 [-0.102, +0.015] | 0.21 (channel) | – |

**S3 Broken send**

| Campaign | This campaign | Last 4 together | Profit | Highest PSI | Alerts |
| --- | --- | --- | --- | --- | --- |
| 1 | +0.71 [+0.24, +1.00] | too early | too early | 0.00 | – |
| 2 | +0.28 [-0.19, +0.58] | too early | too early | 0.00 | – |
| 3 | +0.38 [-0.14, +0.73] | too early | too early | 0.00 | – |
| 4 | +0.31 [-0.20, +0.63] | +0.42 [+0.20, +0.60] | -0.029 [-0.106, +0.047] | 0.00 | – |
| 5 | not calculated | not calculated | not calculated | 0.00 | broken experiment |
| 6 | not calculated | not calculated | not calculated | 0.00 | broken experiment |
| 7 | not calculated | not calculated | not calculated | 0.00 | broken experiment |
| 8 | not calculated | not calculated | not calculated | 0.00 | broken experiment |

In S3, the monitor's own words: "632 of 6,320 control customers were emailed".

## What this doesn't show

- Nothing about real customers, or about whether the targeting policy is worth using. It failed its test.
- Invented purchases don't depend on the customer's features, on earlier emails or on the season.
- S2 changes who the customers are, and not how they react.
- The send alert was added after this run (D156, D159), so no scenario tests it. Every email here was sent as planned, so it would have changed none of these readings.
