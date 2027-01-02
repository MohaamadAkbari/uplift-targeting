<div align="center">

# Uplift Targeting

**Who should get a discount email, so that it earns more than it costs?**

[![ci](https://github.com/MohaamadAkbari/uplift-targeting/actions/workflows/ci.yml/badge.svg)](https://github.com/MohaamadAkbari/uplift-targeting/actions/workflows/ci.yml)
[![Verdict: FAIL](https://img.shields.io/badge/verdict-FAIL-b91c1c.svg)](reports/evaluation.md)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[Write-up](docs/writeup.md) · [Results](#results) · [Reproduce it](#reproduce-it) · [How it works](#how-it-works) · [Phases](#phases)

</div>

**The targeting model failed its test.** At a 30% budget its estimated profit is $0.0195 per customer above that of emailing the
likeliest buyers, with a 95% interval of [−$0.0146, +$0.0560]: **no evidence of a difference**. It can't be told apart from random
targeting either: +$0.003 [−$0.027, +$0.029]. It was judged once, under rules fixed before any model ran.

![Profit by share of customers emailed. The bands of the two rankings overlap at the 30% budget](reports/figures/qini_profit.png)

*Each line emails the customers with the highest scores first, and the bands are 95% intervals. At the 30% budget they overlap widely.
Read the interval above and not single points on the lines.*

**New here? Read the [two-page write-up](docs/writeup.md):** why emailing the likeliest buyers can lose money, how the test was protected,
what broke on the way, and what comes next.

## Results

A real randomised email test from 2008 with 64,000 customers, and illustrative costs: a 30% margin, $0.10 per email and a 10% discount
for emailed buyers. Profit is per customer, against sending nothing, with 95% intervals.

- **Emailing everyone doesn't pay, with the discount we assumed.** The email brings purchases (+0.50 percentage points [+0.35, +0.64]),
  but profit changes by −$0.046 [−$0.108, +$0.009]: no evidence of a gain. **The real 2008 emails had no discount,** and counted that way
  they earned +$0.079 [+$0.007, +$0.144] ([preliminary check](reports/preliminary_check.md)).
- **Uplift targeting has no proven gain** over the response model or random targeting, and misses its target with all five random seeds.
  The test could detect a gap of about $0.050, so a smaller gain could still exist. Without the discount there is no evidence of a
  difference from the response model either: −$0.0016 [−$0.0400, +$0.0390] ([evaluation](reports/evaluation.md)).
- **No evidence that choosing the email per customer helps:** −$0.006 [−$0.026, +$0.012] against a random choice between the men's and
  the women's email ([decision layer](reports/decision_policy.md)).
- **Next, test the discount and not another model.** Nobody has measured what it does. It must bring 1.5 times as many
  purchases to pay for itself
  ([iteration plan](docs/iteration_plan.md)).

## Reproduce it

Python 3.10 or newer. On a Mac, LightGBM also needs `brew install libomp`.

```bash
git clone https://github.com/MohaamadAkbari/uplift-targeting.git && cd uplift-targeting
python -m venv .venv && source .venv/bin/activate

make install-uplift   # the package, its tools and EconML
make data             # download the data and check its SHA-256
make reproduce        # rebuild the results and compare them with the saved ones (about 3 minutes)
```

`make reproduce` ends with one line per result, and names what it can't rebuild: the [official scores](CONTRIBUTING.md#check-the-official-scores), which take over half an hour, and
the runs that happened once on purpose. `make help` lists every other command, and `make check` runs the tests.

## How it works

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

1. **Estimate uplift:** the change in a customer's profit if they are emailed. Seven kinds of model compete inside the training data.
2. **Judge it once** with cross-fitting, against a response model, random targeting and emailing everyone.
3. **Decide within a budget.** Ranking is enough for one email, and a linear program handles limits on each of two.
4. **Run it like a product:** a batch job writes each campaign's list, an API answers "what if the budget changes?", and a permanent
   control group shows whether the emails work. After the verdict this is a demonstration, and every list says so (D117).

**Tools:** Python, pandas, scikit-learn, LightGBM, EconML, SciPy, FastAPI, Docker, pytest, ruff and GitHub Actions.

## Phases

| Phase | What it gave | |
| --- | --- | :---: |
| 0 · Problem | [Problem brief](docs/01_problem_brief.md), [preliminary check](reports/preliminary_check.md) | ✅ |
| 1 · Formulation | [Formulation](docs/02_ml_formulation.md), [the frozen protocol](docs/decisions/0003-evaluation-protocol.md) | ✅ |
| 2 · Data | [Data card](data/README.md), [data checks](reports/data_checks.md): the random split holds | ✅ |
| 3 · Pipeline | Features and cross-fitting folds, `src/uplift_targeting/` | ✅ |
| 4 · Baselines | [Baselines](reports/baselines.md): random, everyone, the likeliest buyers | ✅ |
| 5 · Models | [Experiments](reports/experiments.md): seven kinds of uplift model | ✅ |
| 6 · Evaluation | [Evaluation](reports/evaluation.md): **FAIL**. [Model card](docs/model_card.md) | ✅ |
| 7 · Decision layer | [Budgets and the choice of email](reports/decision_policy.md) | ✅ |
| 8 · Deployment | [Batch job, API and Docker image](docs/deployment.md) | ✅ |
| 9 · Monitoring | [Monitoring](reports/monitoring.md), tested on invented purchases. [Runbook](docs/runbook.md) | ✅ |
| 10 · Iteration | [Test design](reports/test_design.md), [iteration plan](docs/iteration_plan.md), [write-up](docs/writeup.md) | ✅ |

## Find your way around

| Folder | What is in it |
| --- | --- |
| `docs/` | The write-up, every decision with its reason ([decision log](docs/decision_log.md)), [limitations](docs/limitations.md), and the brief and review of each phase |
| `reports/` | Results, built by code |
| `src/uplift_targeting/` | The package: data, features, models, evaluation, policy, serving and monitoring |
| `configs/` | Economics, limits, and the hashes that tie each result to what made it |
| `tests/` | Unit tests that run without the data |

An AI assistant, Claude, played the project's manager and engineer. The business decisions and the official runs are mine
([how it was made](docs/writeup.md#how-it-was-made)). What is in the release: [CHANGELOG.md](CHANGELOG.md). To work on the code, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence and data

The code is under the [MIT License](LICENSE). The data isn't in this repository. Kevin Hillstrom released it for the 2008 MineThatData
E-Mail Analytics and Data Mining Challenge, and `make data` downloads it from the
[scikit-uplift](https://github.com/maks-sh/scikit-uplift) project. Check its terms at the source before using it beyond research and
education. Nicholas Radcliffe's winning entry to that challenge first treated it as an uplift problem.

```bibtex
@software{akbari_uplift_targeting_2027,
  author  = {Akbari, Mohammad},
  title   = {Uplift Targeting: Retention campaign targeting with uplift modelling},
  year    = {2027},
  version = {1.0.0},
  url     = {https://github.com/MohaamadAkbari/uplift-targeting}
}
```
