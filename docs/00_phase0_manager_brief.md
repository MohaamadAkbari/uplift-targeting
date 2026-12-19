# P02 Uplift Targeting — Phase 0 manager brief (Understand the business problem)

*18 December 2026. Manager. Reviewed: `main` at `acd2ca3` (project tooling, CI green), the README, the decision log
and the owner's answers to eight questions. Numbers were checked against the Hillstrom data (64,000 rows,
`scikit-uplift` 0.7.1). Branch for this phase: `feature/phase0-problem`. Next decision: D17. Next record: ADR 0001.*

## Verdict

**The problem is now specific enough to start, and Phase 0 can be finished in one sitting (about 3–4 hours).** The
owner answered every open question. The data check changed two of the answers: under the chosen economics, emailing
everyone **doesn't pay** (corrected in review, D21: earlier "loses money"), and the planned success test **would have had too few buyers** to show anything. Both are
now re-decided (D04, D09). What is left for Phase 0 is to write the problem down properly, put the economics into
code and reproduce the numbers in this brief with a script.

## What the owner decided

| # | Question | Owner's answer | Decision |
| --- | --- | --- | --- |
| 1 | Which business are we? | A mid-size online apparel retailer emailing existing customers | D01 |
| 2 | Economics | Margin 30% of spend; $0.10 per email; a 10% discount for emailed buyers | D03 |
| 3 | What to optimise | Incremental profit; conversions and visits reported beside it | D05 |
| 4 | Budget | At most 30% of eligible customers, a cap not a quota | D06, D07 |
| 5 | Two emails (men's, women's) | Main result: any email vs none; Phase 7 picks the email per customer | D02 |
| 6 | Success target | Beat the response model on profit, 95% interval above zero | D09 |
| 7 | Production control group | 10%, checked by a power calculation in Phase 10 | D11 |
| 8 | Scope | Criteo as a scale test only; deploy with local Docker | D10, D12 |
| 2b | Keep the discount after the data check? | Yes, 10% as the main case; 0% reported beside it | D04 |
| 6b | Success test after the data check? | 5-fold cross-fitting on all 64,000 customers; profit primary, conversions secondary | D09 |

Manager defaults, changeable in a word: the two-week outcome window (D13), the out-of-scope list (D14) and the data
version (D15).

## What the data check found

All figures are per customer, over the whole Hillstrom file, from a one-off run. Step 2 below reproduces them with a
script.

| Arm | Customers | Visit | Conversion | Spend | Profit under D03 |
| --- | ---: | ---: | ---: | ---: | ---: |
| No email | 21,306 | 10.6% | 0.57% | $0.653 | $0.196 |
| Men's email | 21,307 | 18.3% | 1.25% | $1.423 | $0.185 |
| Women's email | 21,387 | 15.1% | 0.88% | $1.077 | $0.115 |

**Finding 1: emailing everyone doesn't pay.** *(Corrected in review, D21. This said "loses money", which only the
women's email shows with confidence. Pooled over both emails, the profit uplift is −$0.046 [−$0.108, +$0.009].)* Both
emails raise spend (men's +$0.77, women's +$0.42 per customer).
But the 10% discount goes to every emailed buyer, including those who would have bought anyway. Profit uplift per
customer:

| Email | With 10% discount (95% interval) | Without discount |
| --- | --- | --- |
| Men's | **−$0.011** [−$0.077, +$0.056] | +$0.131 |
| Women's | **−$0.080** [−$0.144, −$0.021] | +$0.027 |

The owner kept the discount (D04). That makes this a strong uplift case: the email only pays if it goes to the right
customers. It also means the budget cap (30%) may not bind. Under the guardrail (D07), the right number of emails may
be well below 30%.

**Finding 2: profitable groups may exist, but simple segments can't prove it.** Newbies (+$0.055 for the men's email),
multichannel buyers (+$0.080) and customers with $500+ history (+$0.079) look positive. Every one of those intervals
crosses zero, though (for example newbies: [−$0.023, +$0.131]). Finding the profitable customers is the model's job,
and it will be hard.

**Finding 3: the profit signal is thin.** Only 578 of 64,000 customers bought anything (0.90%). Their purchases are
all of the profit, with an average basket of $116.36. A 30% held-out test would hold about 37 buyers in the no-email
arm. That is too few to put a confident interval on profit, whatever the model. So D09 now judges on cross-fitted
scores for all 64,000 customers, and Phase 1 must write a protocol where no score both chooses and judges a model.

### The four customer types, priced

With an average basket of $116.36 (D16) and the D03 economics, one email to each type is worth:

| Type | Without email | With email | Value of the email |
| --- | --- | --- | ---: |
| Persuadable | No purchase: $0 | Buys with discount: 20% × $116.36 − $0.10 | **+$23.17** |
| Sure thing | Buys: 30% × $116.36 = $34.91 | Buys with discount: $23.17 | **−$11.74** |
| Lost cause | $0 | $0 − $0.10 | **−$0.10** |
| Do-not-disturb | Buys: $34.91 | No purchase: −$0.10 | **−$35.01** |

One sure thing costs half of what a persuadable earns. That is why "email the likeliest buyers" (the response model)
is expected to lose: the likeliest buyers are mostly sure things.

## Risks carried into Phase 1

| # | Risk | What we do about it |
| --- | --- | --- |
| R1 | The success target may fail from noise alone, even with cross-fitting | Pre-register the protocol in Phase 1; report a fail honestly; conversions as the secondary gate |
| R2 | Cross-fitting can leak if model choice and judging use the same scores | Phase 1 ADR: nested selection inside each training fold, one outer pass for judging |
| R3 | Spend is heavy-tailed: a few large baskets drive every profit number | Report medians and trimmed sensitivity in Phase 2; consider a capped-spend sensitivity |
| R4 | The economics are illustrative (D03 is an Assumption) | Sensitivity on the discount (0% vs 10%, D04) and on the budget (D06) |
| R5 | Two-week profit ignores unsubscribes and long-term effects (D13) | Named in `docs/limitations.md` from the start |

## Instructions

### Owner: start the phase

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git checkout main && git pull
git checkout -b feature/phase0-problem
git add docs/00_phase0_manager_brief.md docs/decision_log.md
git commit -m "Phase 0 manager brief and owner decisions D01-D16"
git push -u origin feature/phase0-problem
```

### Engineer: five steps

**Step 1: economics in code (D03, D04, D06, D07, D11).** Replace the fields in `configs/economics.yaml` and
`src/uplift_targeting/config.py` with these:

```yaml
currency: USD
margin_rate: 0.30          # share of spend kept as margin (D03)
discount_rate: 0.10        # discount given to emailed buyers, main case (D04)
discount_sensitivity: [0.0, 0.10]
cost_per_contact: 0.10     # per email (D03)
budget_share: 0.30         # cap on the share of eligible customers emailed (D06)
budget_sensitivity: [0.10, 0.20, 0.30, 0.50]
control_share: 0.10        # permanent random control group in production (D11)
objective: profit          # D05; conversions and visits are reported beside it
```

Add a function `customer_profit(spend, treated, econ)` that returns `margin_rate × spend` for a customer who was not
emailed, and `(margin_rate − discount_rate) × spend − cost_per_contact` for one who was. Test it on the four
customer types above: the four values in the table must come out to the cent. Keep the rule that unset values are
refused, and check that `discount_rate < margin_rate`.

**Step 2: a reproducible preliminary check.** Add `make data`, which downloads Hillstrom through `scikit-uplift` into
`data/` and checks the SHA-256 in D15. Add `make preliminary`, which runs `scripts/preliminary_check.py` and writes
`reports/preliminary_check.md` with:

- the arm table above (customers, visit, conversion, spend, profit);
- profit uplift per email with a 95% bootstrap interval (2,000 resamples, seed 0), with and without the discount;
- the segment table for newbie, channel and history band, with intervals;
- buyers, the conversion rate and the average basket.

Done when the point estimates match this brief exactly and the intervals are within ±$0.01. Add `scikit-uplift` to
the `dev` extra so CI can import it, but keep the tests free of downloads.

**Step 3: the problem brief, `docs/01_problem_brief.md`.** One page, written for a marketing director, under these
headings:

1. *The business and the decision* (D01, D02)
2. *Why "email the likeliest buyers" fails*: the four types and their prices from Step 1's function
3. *Economics* (D03, D04), with the no-discount case
4. *What success means* (D05–D09): the metric, the budget, the guardrail, the baselines, the target and how it is
   judged
5. *What the data already tells us*: findings 1–3, with numbers from `reports/preliminary_check.md`
6. *Scope and limits* (D10–D14)
7. *Open questions for Phase 1*: R1–R5

**Step 4: two decision records.**
- `docs/decisions/0001-economics.md`: D03, D04, D07, the no-discount sensitivity, and why the values are
  Assumptions.
- `docs/decisions/0002-success-target.md`: D08, D09. Why the held-out test was rejected (37 buyers in the control
  arm), and what Phase 1 must specify: the fold scheme, nested selection, bootstrap over customers, and the order in
  which the gates are read.

Start a short `docs/limitations.md` with R5 and the illustrative economics.

**Step 5: close the phase.** Update the README: tick Phase 0 in the roadmap, link the brief, and add one line of
findings ("emailing everyone doesn't pay under the chosen economics", D21). Run `make check`. Then open the pull request:

```bash
gh pr create --base main --head feature/phase0-problem \
  --title "Phase 0: problem brief, economics, preliminary check" \
  --body-file docs/01_problem_brief.md
```

### Owner: close the phase

Read `docs/01_problem_brief.md` and the two ADRs. Confirm D03–D09 in a comment on the pull request (or change them).
Merge once CI is green. The manager then writes a short closing review and the Phase 1 brief.

## Phase 0 is done when

- [ ] `configs/economics.yaml` holds D03–D11, and `customer_profit` prices the four types to the cent (tested)
- [ ] `make data && make preliminary` rebuild `reports/preliminary_check.md` and match this brief
- [ ] `docs/01_problem_brief.md` exists, one page, under the seven headings
- [ ] ADR 0001 (economics) and ADR 0002 (success target) are written; `docs/limitations.md` is started
- [ ] README roadmap shows Phase 0 done; CI is green on the pull request
- [ ] The owner has confirmed D03–D09 on the pull request, and it is merged

## What Phase 1 inherits

The formulation (`docs/02_ml_formulation.md`) turns D05–D09 into estimands and a protocol: the CATE target for profit
(and for conversion as the secondary gate), the cross-fitting scheme with nested selection (R2), Qini and AUUC on
profit, the policy-value calculation at each budget, and the order in which the success gates are read. It must not
look at any model's results before the protocol is committed.
