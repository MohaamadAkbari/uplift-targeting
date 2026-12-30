<div align="center">

# Uplift Targeting

**Spend the marketing budget only on the customers it actually changes.**

A causal machine-learning system that decides who should receive a retention incentive, so that a fixed-budget
campaign earns the most *incremental* profit.

[![ci](https://github.com/MohaamadAkbari/uplift-targeting/actions/workflows/ci.yml/badge.svg)](https://github.com/MohaamadAkbari/uplift-targeting/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230.svg)](https://github.com/astral-sh/ruff)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Status: Phase 10](https://img.shields.io/badge/status-phase%2010%20%C2%B7%20iteration-orange.svg)](#roadmap)
[![Causal ML](https://img.shields.io/badge/causal%20ML-uplift%20modelling-6f42c1.svg)](#approach)

[Problem](#the-problem) · [Approach](#approach) · [Data](#data) · [Roadmap](#roadmap) ·
[Getting started](#getting-started) · [Licence](#licence)

</div>

---

## Overview

Most churn projects predict **who will leave**. That isn't the question marketing pays for. The real question is
**who will change their behaviour because we contacted them**.

This project estimates that change, the **conditional average treatment effect (CATE)** or *uplift*, from randomised
campaign data. It then turns the estimates into a targeting list that maximises incremental profit within a fixed
budget. Every phase follows a production lifecycle: framing, data checks, baselines, models, causal evaluation, a
decision layer, deployment, monitoring and iteration.

> **Status: Phases 0–9 done; Phase 10 (iteration and release) next.** The uplift policy was judged once, under a
> [protocol](docs/decisions/0003-evaluation-protocol.md) fixed before any model ran, and **it failed its test**: no evidence
> that it earns more than emailing the likeliest buyers. The later phases go on as a demonstration of the method (D117). The
> [roadmap](#roadmap) shows what is planned and what is done.

## Findings so far

From the [problem brief](docs/01_problem_brief.md), the [preliminary check](reports/preliminary_check.md), the
[data checks](reports/data_checks.md), the [baselines](reports/baselines.md), the [evaluation](reports/evaluation.md) and
the [decision layer](reports/decision_policy.md), under the stated economics (30% margin, $0.10 per email, a 10% discount for
emailed buyers):

- **Uplift targeting failed its test.** At a 30% budget its estimated profit is $0.0195 per customer above the response
  model's [−$0.0146, +$0.0560]: no evidence of a difference. It can't be told apart from random targeting either (+$0.003
  [−$0.027, +$0.029]), and the target is missed with all five random seeds. The test could detect a gap of about $0.05, so
  a smaller gain could still exist ([evaluation](reports/evaluation.md), [model card](docs/model_card.md)).
- **No evidence that choosing the email per customer helps.** Giving each customer the higher-scoring of the men's and
  women's emails, instead of a random one, changes profit by −$0.006 per customer [−$0.026, +$0.012]
  ([decision layer](reports/decision_policy.md)).
- **Emailing everyone doesn't pay.** The email clearly changes behaviour (conversions +0.50 points
  [+0.35, +0.64]), but profit from emailing everyone is −$0.046 per customer [−$0.108, +$0.009]: no evidence of a
  gain, and a clear loss for the women's email (−$0.080 [−$0.143, −$0.021]). The discount also goes to customers who
  would have bought anyway. Without it, emailing everyone earns +$0.079 [+$0.007, +$0.144]. With it,
  only better targeting could make the campaign pay.
- **One email is worth +$23.17 to a persuadable and −$11.74 to a sure thing,** so "email the likeliest
  buyers" can lose money: it also reaches customers who would have bought anyway.
- **Emailing the likeliest buyers is not measurably better than emailing at random.** At a 30% budget its estimated
  profit is −$0.031 per customer [−$0.076, +$0.010], against −$0.015 [−$0.032, +$0.001] for random targeting. The
  difference is −$0.017 [−$0.050, +$0.015] ([baselines](reports/baselines.md)).
- **The profit signal is thin:** 578 of 64,000 customers bought (0.90%). Success is therefore judged by cross-fitting
  on all customers, not on a small held-out test ([ADR 0002](docs/decisions/0002-success-target.md)).
- **The random split holds up,** so differences between the groups can be read as effects of the email. All four
  randomisation tests pass, and each one is checked against a planted fault.

## The problem

Marketing has a fixed budget for one incentive: a discount, an email or a call. Sending it to everyone wastes money
on customers who would buy anyway, and it can push some customers away. Targeting the customers *most likely to buy*
is the common mistake, because they are mostly customers who would buy without the incentive.

> **Given a budget of N contacts, who should receive the incentive so that incremental profit is highest?**

Every customer falls into one of four groups, and only one of them is worth paying for:

| Customer type | Without incentive | With incentive | Effect of targeting them |
| --- | :---: | :---: | --- |
| 🎯 **Persuadables** | Don't buy | Buy | Incremental margin minus contact cost: **the only profitable group** |
| 💤 **Sure things** | Buy | Buy | Contact cost (and any discount) for nothing |
| 🪦 **Lost causes** | Don't buy | Don't buy | Contact cost for nothing |
| 🚫 **Do-not-disturbs** | Buy | Don't buy | Contact cost **plus a lost sale** |

No customer is ever seen both treated and untreated, so these groups can't be labelled directly. They can only be
estimated from randomised experiments. That makes this a **causal inference** problem, not a classification problem.

### Success criteria

| | |
| --- | --- |
| **Decision** | Contact / don't contact each customer, within a budget of N contacts |
| **Primary metric** | Incremental conversions (or profit) at the budget |
| **Must beat** | Random targeting · treat everyone · a response model ("target the most likely buyers") |
| **ML metrics** | Qini coefficient · AUUC · uplift@k% · uplift calibration by decile |
| **Guardrail** | Never target a customer with negative expected uplift |
| **Proof in production** | A permanent random control group measures real lift every campaign |

## Approach

```mermaid
flowchart LR
    A[Randomised campaign data<br/>treatment + control] --> B[Randomisation and<br/>balance checks]
    B --> C[Uplift models<br/>S / T / X / DR-learners,<br/>causal forest]
    C --> D[Causal evaluation<br/>Qini, AUUC, bootstrap bands]
    D --> E{Budget-constrained<br/>policy: ranking / linear program}
    E --> F[Targeting list, labelled<br/>with the test's verdict]
    F --> G[(Campaign + permanent<br/>control group)]
    G -.->|measured lift, drift| H[Monitoring]
    H -.->|alert, a person decides| C
```

1. **Estimate uplift.** Model CATE = P(y | treated, x) − P(y | control, x) with meta-learners (S, T, X, DR on a
   LightGBM base), a class-transformation approach and a causal forest.
2. **Evaluate causally.** Ordinary accuracy is meaningless when the label is counterfactual, so models are compared
   on Qini and uplift curves with bootstrap confidence bands, and checked for calibration by decile.
3. **Decide under a budget.** Choose customers to maximise Σ(uplift × value − cost) subject to the budget (a
   knapsack, which ranking solves exactly when every email costs the same). A linear program handles two emails with a
   limit on each. The policy's value is measured on the trial, never added up from scores.
4. **Run it like a product.** A batch job writes each campaign's targeting list; an API answers "what if the budget
   changes?"; a permanent control group and drift monitors show when something stops working.

### Tech stack

| Area | Tools |
| --- | --- |
| Data and modelling | Python · pandas · scikit-learn · LightGBM · EconML |
| Optimisation | SciPy (HiGHS linear programming) |
| Serving | FastAPI · Docker |
| Quality | pytest · ruff · GitHub Actions |

## Data

| Dataset | Size | Treatment | Outcomes | Role |
| --- | --- | --- | --- | --- |
| [Hillstrom / MineThatData e-mail](https://blog.minethatdata.com/2008/03/minethatdata-e-mail-analytics-and-data.html) | 64,000 customers, 8 readable features | 3 random arms: men's email, women's email, no email | visit, conversion, spend (two weeks after the email) | First pass and write-up: small and easy to interpret |
| [Criteo Uplift v2.1](https://ailab.criteo.com/criteo-uplift-prediction-dataset/) | ~13.98 M rows, 12 anonymised features (f0–f11) | ~85% treated / ~15% control | visit (~4.7%), conversion (~0.29%) | Not used: the scale test was cut (D101) |

Both datasets are published through [`scikit-uplift`](https://github.com/maks-sh/scikit-uplift)'s data releases.
**Neither is committed to this repository**, and `data/` stays out of version control. `make data` downloads
Hillstrom and checks its SHA-256 before anything is computed (D15, D19).

## Roadmap

| Phase | Goal | Planned output | Status |
| --- | --- | --- | :---: |
| 0 · Problem | Value matrix, economics, the four customer types | [Problem brief](docs/01_problem_brief.md), [preliminary check](reports/preliminary_check.md), [ADR 0001](docs/decisions/0001-economics.md), [ADR 0002](docs/decisions/0002-success-target.md) | ✅ |
| 1 · Formulation | CATE target, metrics, the cross-fitting protocol | [ML formulation](docs/02_ml_formulation.md), [ADR 0003](docs/decisions/0003-evaluation-protocol.md) (evaluation protocol), `evaluate/policy_value.py`, `evaluate/judge_guard.py` | ✅ |
| 2 · Data | Randomisation gate (four tests), balance, spend profile, data card | [Data card](data/README.md), [data checks](reports/data_checks.md), [ADR 0004](docs/decisions/0004-capped-spend-sensitivity.md) (capped-spend sensitivity) | ✅ |
| 3 · Pipeline | Features and cross-fitting folds stratified by arm and conversion; a tested package | `features/build.py`, `data/folds.py`, `configs/folds.yaml` | ✅ |
| 4 · Baselines | Random, treat-everyone, response model | [Baselines](reports/baselines.md), `models/response.py`, `models/outcome.py`, `evaluate/selection.py` | ✅ |
| 5 · Models | S/T/X/DR-learners, transformed outcome, class transformation, causal forest, chosen by nested selection inside each training fold (ADR 0003) | [Experiments](reports/experiments.md), `models/uplift.py`, `models/forest.py`, `models/nested.py`, `configs/scores.yaml` | ✅ |
| 6 · Evaluation | One judging run against a frozen protocol; Qini curves with bootstrap bands, calibration, model card. **Verdict: FAIL** | [Evaluation](reports/evaluation.md), [model card](docs/model_card.md), `evaluate/judge.py`, `evaluate/gates.py` | ✅ |
| 7 · Decision layer | Ranking and a linear program within a budget, a budget simulator, the choice of email. Descriptive only | [Decision report](reports/decision_policy.md), [ADR 0005](docs/decisions/0005-decision-layer.md), `policy/` | ✅ |
| 8 · Deployment | A batch job that writes each targeting list once, a what-if-budget API, one Docker image, tried in CI | [Deployment](docs/deployment.md), `serve/`, `configs/final_model.yaml` | ✅ |
| 9 · Monitoring | Lift against the permanent control group, drift, checks for a broken experiment. Tested on invented outcomes | [Monitoring](reports/monitoring.md), [runbook](docs/runbook.md), `monitor/`, `configs/monitoring.yaml` | ✅ |
| 10 · Iteration | Next-campaign experiment design (power, MDE), bandit allocation as a stretch | `docs/iteration_plan.md` | ⬜ |

**Planned deliverables:** a targeting service, a Qini report and a budget simulator ("if the budget doubles, what is
the marginal return?").
**Stretch goals:** off-policy learning for several treatments; explaining heterogeneous effects with SHAP on the CATE
model.

### Key decisions

Every decision is in the [decision log](docs/decision_log.md) (D01…); the larger ones have a record in
[`docs/decisions/`](docs/decisions/).

- **Data:** Hillstrom for the full system; the Criteo scale test was planned, then cut to protect the time budget (D10, D101).
- **Economics:** 30% margin, $0.10 per email, a 10% discount for emailed buyers, with a no-discount sensitivity
  (D03, D04, [ADR 0001](docs/decisions/0001-economics.md)).
- **Objective:** incremental two-week profit; conversions as the second gate (D05, D09).
- **Treatments:** any email vs none for the verdict; the per-customer choice of email in Phase 7 (D02, D35).
- **Success:** at a 30% budget, beat the response model on profit with a 95% interval above zero, judged once on
  cross-fitted scores for all 64,000 customers ([ADR 0002](docs/decisions/0002-success-target.md),
  [ADR 0003](docs/decisions/0003-evaluation-protocol.md)). A pass that comes from emailing almost no one is reported
  as a pass by abstention (D52).
- **Production control group:** 10%; it reads conversions over the last 4 campaigns, and profit over all of them (D11, D38, D146).

### Known pitfalls this project guards against

- Judging an uplift model by accuracy or AUC on the outcome, which ignores the counterfactual.
- Leaking treatment information into the features.
- Mistaking a response model ("who will buy?") for an uplift model ("who will buy *because* we asked?").

## Project structure

```text
uplift-targeting/
├── .github/                    CI workflow, pull-request template, Dependabot
├── configs/
│   ├── economics.yaml          margin, email cost, discount, budget, control share (ADR 0001)
│   ├── scores.yaml             SHA-256 of the official uplift scores (D94)
│   ├── final_model.yaml        what made the production model, and its SHA-256 (D136)
│   ├── monitoring.yaml         the monitoring rules, limits and seeds (D146-D151)
│   ├── monitoring_reference.yaml    the training customers in groups, for drift (D148)
│   ├── folds.yaml              SHA-256 of each seed's cross-fitting folds (D64)
│   └── protocol_freeze.yaml    SHA-256 of the frozen evaluation protocol (D51)
├── data/
│   └── README.md               data card; the data itself is never committed
├── docs/
│   ├── 01_problem_brief.md, 02_ml_formulation.md, manager briefs and reviews (00–09)
│   ├── decision_log.md         every decision that shapes results (D01…)
│   ├── deployment.md           how to run the batch job, the API and the image
│   ├── runbook.md              how to read a campaign, and what to do about an alert
│   ├── model_card.md           what the scores are, how they did, and what not to use them for
│   ├── limitations.md          what the project cannot show, and what was decided about each
│   └── decisions/              decision records (0001 economics, 0002 success target, 0003 evaluation protocol,
│                               0004 capped-spend sensitivity)
├── notebooks/                  exploratory analysis
├── reports/                    generated reports (make preliminary, eda, baselines, experiments, evaluation, policy-report,
│                               monitor-report)
├── scripts/                    entry points for report scripts
├── src/uplift_targeting/
│   ├── config.py               the economics: loader, customer_profit, email_value
│   ├── data/                   Hillstrom download and loader, data checks and their report, folds
│   ├── features/               the feature matrix: seven features in 11 fixed columns
│   ├── models/                 the response model, the AIPW outcome models, the seven uplift learners, nested
│   │                           selection, the official scoring run
│   ├── evaluate/               policy value (IPW/AIPW), Qini, AUUC, paired bootstrap, model selection, the
│   │                           baselines, experiments and evaluation reports, the judging run and its guard
│   ├── policy/                 the optimiser, the choice of email, the budget simulator and their report
│   ├── serve/                  the production model, the batch job and the what-if-budget API
│   └── monitor/                results of a campaign, control-group lift and drift, the rehearsal and scenarios
├── tests/                      unit tests (run without the data)
├── Dockerfile, docker-compose.yml, requirements-serve.txt    one image for the API and the batch job
├── CONTRIBUTING.md             set-up, workflow and the rules that keep results honest
├── Makefile                    every common command: make help
└── pyproject.toml              package, dependencies, ruff and pytest settings
```

## Getting started

Requires Python 3.10 or newer.

```bash
git clone https://github.com/MohaamadAkbari/uplift-targeting.git
cd uplift-targeting
python -m venv .venv && source .venv/bin/activate

brew install libomp   # macOS only: LightGBM needs it
make install-uplift   # the package, dev tools, the API and EconML (editable)
make hooks     # pre-commit checks on every commit
make check     # lint + unit tests, the same as CI
make help      # every target

make data          # download Hillstrom (64,000 rows) and verify its SHA-256
make preliminary   # rebuild reports/preliminary_check.md (about 10 seconds)
make eda           # rebuild reports/data_checks.md (a few minutes)
make folds         # build the cross-fitting folds and check them against configs/folds.yaml
make baselines     # rebuild reports/baselines.md (about 2 minutes)
make experiments   # rebuild reports/experiments.md (needs the official run's files, see below)
make evaluation    # rebuild reports/evaluation.md and its charts from the judge's saved numbers
make judge-rehearsal   # rehearse the judging run on shuffled data (about 7 minutes)
make policy-report    # rebuild reports/decision_policy.md from its saved numbers
make policy-rehearsal  # rehearse the decision layer on shuffled data (a few minutes)
make final-model   # rebuild the production model and check it against configs/final_model.yaml
make campaign ID=demo-001   # write one campaign's targeting list
make monitor ID=demo-001    # read a campaign after two weeks (needs its results, see the runbook)
make monitor-rehearsal      # rehearse the lift alert on invented counts (seconds)
make monitor-report         # rebuild reports/monitoring.md from its saved numbers
make api           # the what-if API on http://127.0.0.1:8000/docs
```

Or run the API and the batch job in Docker with `docker compose up` ([deployment](docs/deployment.md)).

The official uplift scores were made once, by `make uplift` at commit `74e84b4`. Their files stay out of git; only their
hashes are committed, in `configs/scores.yaml`, so `make experiments` runs where those files are.

The verdict was computed once, by `make judge` at commit `1add7c1`, and its numbers are in `reports/evaluation.json`. The
judge refuses to run again without a written reason (D54, D108). The monitoring scenarios ran once too, at commit `9425884` (D151).

EconML is needed only for the uplift models and their tests; `make install` leaves it out. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the workflow.

## Citation

If you use this work, please cite the repository:

```bibtex
@software{akbari_uplift_targeting_2026,
  author = {Akbari, Mohammad},
  title  = {Uplift Targeting: Retention campaign targeting with uplift modelling},
  year   = {2026},
  url    = {https://github.com/MohaamadAkbari/uplift-targeting}
}
```

If you use the Criteo data, cite the paper its publishers ask for:

```bibtex
@inproceedings{Diemert2018,
  author    = {Diemert, Eustache and Betlei, Artem and Renaudin, Christophe and Amini, Massih-Reza},
  title     = {A Large Scale Benchmark for Uplift Modeling},
  booktitle = {AdKDD 2018 Workshop, in conjunction with KDD 2018},
  year      = {2018}
}
```

## Licence

The **code** in this repository is released under the [MIT License](LICENSE).

The **datasets** are not covered by that licence and are not redistributed here:

- **Criteo Uplift** is published by Criteo AI Lab under
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): attribution, **non-commercial use only**,
  share-alike. Results and models derived from it inherit those terms.
- **Hillstrom / MineThatData** was released by Kevin Hillstrom for the 2008 MineThatData E-Mail Analytics and Data
  Mining Challenge. Check its terms at the source before using it beyond research and education.

## Acknowledgements

- Criteo AI Lab and Diemert et al. for the large-scale uplift benchmark.
- Kevin Hillstrom (MineThatData) for the e-mail campaign dataset, and Nicholas Radcliffe, whose winning entry to the
  2008 challenge framed it as an uplift problem.
- The [scikit-uplift](https://github.com/maks-sh/scikit-uplift) and [EconML](https://github.com/py-why/EconML)
  projects.
