# Changelog

## 1.0.0 · 1 January 2027

The first release, and the last planned one (D168).

**The targeting model failed its test.** At a 30% budget its estimated profit is $0.0195 per customer above that of emailing the
likeliest buyers, with a 95% interval of [−$0.0146, +$0.0560]: **no evidence of a difference**. It can't be told apart from random
targeting either: +$0.003 [−$0.027, +$0.029].

- **Results:** the preliminary check, the data checks, the baselines, 42 candidate models of seven kinds, one judging run, the decision
  layer and the test design, each with a [report](reports/).
- **Software:** a batch job that writes a campaign's list, a what-if API, a Docker image, and monitoring against a permanent control
  group. All of it is a demonstration, and says so (D117).
- **Documents:** the [write-up](docs/writeup.md), the [iteration plan](docs/iteration_plan.md), the
  [limitations](docs/limitations.md), the [model card](docs/model_card.md), and every decision with its reason in the
  [decision log](docs/decision_log.md).
- **`make reproduce`** rebuilds the results that can be rebuilt and compares them with the saved ones.
- **Not done, on purpose:** a new model on this data, and a live test of the failed policy (D166).
