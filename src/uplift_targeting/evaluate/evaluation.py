"""reports/evaluation.md: the judge's numbers in words, tables and two charts (Phase 6, step 4; D108, D111, D112).

It is built from the saved numbers only, so it can be reworded without judging again. The result line is ADR 0003 §9's,
and the sentences after it were fixed before the result was known. Outside the main gates it gives numbers and
intervals, and no verdict of its own (D111).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.evaluate.gates import ON_PURCHASES
from uplift_targeting.evaluate.judge import REPORT, RESULTS
from uplift_targeting.evaluate.policy_value import Q_GRID

ABSTENTION = 0.05  # below this share emailed, a pass is one by abstention (D52)
POLICIES = {
    "uplift": "Uplift",
    "response": "Response model",
    "random": "Random",
    "everyone": "Email everyone",
}
OTHERS = {"random": "random targeting", "everyone": "emailing everyone"}  # gate 2
CHARTS = {"profit": Path("figures/qini_profit.png"), "conversion": Path("figures/qini_conversion.png")}
UNITS = {"profit": "USD per customer", "conversion": "percentage points"}

Bounds = Sequence[float]  # estimate, low, high


class EvaluationError(RuntimeError):
    """There is no judging run to report."""


# --- numbers ----------------------------------------------------------------------------------------------------------


def usd(interval: Bounds) -> str:
    estimate, low, high = interval
    return f"{estimate:+.4f} [{low:+.4f}, {high:+.4f}]"


def points(interval: Bounds) -> str:
    """A rate, in percentage points."""
    estimate, low, high = (100 * bound for bound in interval)
    return f"{estimate:+.3f} [{low:+.3f}, {high:+.3f}]"


SHOW = {"profit": usd, "conversion": points}


def above_zero(interval: Bounds) -> bool:
    return interval[1] > 0


def smallest_detectable(interval: Bounds) -> float:
    """The smallest true difference that this interval would put above zero 80% of the time (D112)."""
    return 2.8 * (interval[2] - interval[1]) / 3.92


def _reading(difference: Bounds) -> str:
    """D80's words, for the main gates only (D111)."""
    if difference[1] > 0:
        return "better"
    return "worse" if difference[2] < 0 else "no evidence of a difference"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]], left: int = 1, words: int = 0) -> list[str]:
    """The first `left` and the last `words` columns hold text; the ones between hold numbers."""
    ruler = ["---" if i < left or i >= len(header) - words else "---:" for i in range(len(header))]
    return [f"| {' | '.join(row)} |" for row in (header, ruler, *rows)]


def _listed(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


# --- the verdict (ADR 0003 §9, D112) ----------------------------------------------------------------------------------


def verdict(gate_1: Bounds, gate_1b: Bounds, share_emailed: float) -> str:
    """The result line of ADR 0003 §9."""
    if not above_zero(gate_1):
        return "FAIL"
    if share_emailed < ABSTENTION:
        return "PASS by abstention: the best policy is to email almost no one"
    if above_zero(gate_1b):
        return "PASS: targeting earns incremental profit"
    return "PASS: beats the response model, but no evidence that targeting earns money"


def _after_the_verdict(results: Mapping) -> list[str]:
    """The sentences that follow the result line, one per line."""
    main = results["main"]["profit"]["AIPW"]
    gate_1, gate_1b = main["differences"]["response"], main["values"]["uplift"]
    passed = above_zero(gate_1)
    lines = []
    if passed:
        behind = [name for key, name in OTHERS.items() if main["differences"][key][0] <= 0]
        if behind:
            lines.append(f"But it doesn't beat {' or '.join(behind)}.")
    else:
        lines.append(
            "The response model earned more."
            if gate_1[2] < 0
            else "No evidence of a difference between the two policies."
        )
        lines.append(
            "The smallest difference this test could detect with 80% power is about "
            f"{smallest_detectable(gate_1):.3f} USD per customer."
        )
        if above_zero(gate_1b):
            lines.append(
                f"Against emailing no one, the uplift policy's value is {usd(gate_1b)}. This report doesn't claim that"
                " targeting earns profit, because gate 1 failed."
            )
    others = results["bootstrap_seeds"].values()
    if any(above_zero(block["differences"]["response"]) != passed for block in others):
        lines.append(
            "This verdict is borderline: with another random seed for the bootstrap, gate 1 comes out the other way."
        )
    return lines


def _first_line(results: Mapping) -> str:
    main = results["main"]["profit"]["AIPW"]
    gate_1, gate_1b, share = main["differences"]["response"], main["values"]["uplift"], main["share_emailed"]["uplift"]
    return (
        f"**{verdict(gate_1, gate_1b, share)}.** At the {results['settings']['budget']:.0%} budget, uplift targeting"
        f" minus the response model is {usd(gate_1)} USD of profit per customer. The uplift policy emails {share:.1%}"
        f" of customers. Against emailing no one, its value is {usd(gate_1b)}."
    )


# --- sections ---------------------------------------------------------------------------------------------------------


def _source(results: Mapping) -> list[str]:
    if results["kind"] == "rehearsal":
        return ["*Generated by `make judge-rehearsal` from shuffled outcomes and invented scores.*", ""]
    run = results["run"]
    lines = [
        "*Built by `make evaluation` from [evaluation.json](evaluation.json), which `make judge` wrote at commit"
        f" `{run['commit'][:7]}`, after the folds, the scores' hashes, the leak guard and the baselines had been"
        f" checked. [ADR 0003](../docs/decisions/0003-evaluation-protocol.md) has the SHA-256"
        f" `{run['adr_0003_sha256'][:8]}…`, the one frozen before any model ran.*",
        "",
    ]
    if run["rerun_reason"]:
        lines += [f"**This is a rerun (D54). The reason: {run['rerun_reason']}**", ""]
    if len(run["attempts"]) > 1:
        unfinished = sum(not attempt["finished"] for attempt in run["attempts"])
        lines += [f"The judge was started in {len(run['attempts'])} attempts; {unfinished} stopped before the end.", ""]
    return lines


def _how_to_read(results: Mapping) -> list[str]:
    settings = results["settings"]
    return [
        "**How to read this report**",
        "",
        f"- **Value** is incremental: against emailing no one, per customer, over two weeks. There are"
        f" {settings['customers']:,} customers and {settings['buyers']} buyers.",
        f"- **Intervals** are 95%, from {settings['resamples']:,} paired resamples. The intervals don't cover the"
        " variation from refitting the models (ADR 0003 §8).",
        "- Seeds 1–4 use the same customers as seed 0, so five passes wouldn't be five independent confirmations.",
        "- The response model is a weak opponent: it can't be told apart from random targeting"
        " ([L10](../docs/limitations.md)).",
        "- Only the main gates are put into words. Everything after them is numbers, because with this many comparisons"
        " some intervals exclude zero by chance (D111).",
        "",
    ]


def _gates(results: Mapping) -> list[str]:
    budget = results["settings"]["budget"]
    main, conversion = results["main"]["profit"], results["main"]["conversion"]
    profit = main["AIPW"]
    passed = above_zero(profit["differences"]["response"])
    value = profit["values"]["uplift"]
    if above_zero(value):
        alone = "earns money" if passed else "above zero; no claim is made, because gate 1 failed"
    else:
        alone = "loses money" if value[2] < 0 else "no evidence that it earns or loses money"

    def met(condition: bool) -> str:
        return "Pass" if condition else "Fail"

    rows = [
        [
            "**1 · Verdict**",
            "Profit, uplift − response",
            f"**{usd(profit['differences']['response'])}**",
            _reading(profit["differences"]["response"]),
            f"**{met(passed)}**",
        ],
        ["1b", "Profit, uplift − emailing no one", usd(value), alone, "Not a pass condition"],
    ]
    for gate, block, show, name in (
        ("2", profit, usd, "Profit"),
        ("3", conversion["AIPW"], points, "Conversions"),
    ):
        if gate == "3":
            difference = block["differences"]["response"]
            rows.append(
                [
                    gate,
                    f"{name}, uplift − response",
                    show(difference),
                    _reading(difference),
                    met(above_zero(difference)),
                ]
            )
        for other, label in (("random", "random"), ("everyone", "email everyone")):
            difference = block["differences"][other]
            rows.append(
                [gate, f"{name}, uplift − {label}", show(difference), _reading(difference), met(difference[0] > 0)]
            )

    emailed = profit["share_emailed"]
    values = [
        [label, f"{emailed[key]:.1%}", usd(profit["values"][key]), points(conversion["AIPW"]["values"][key])]
        for key, label in POLICIES.items()
    ]
    estimators = [
        [
            label,
            estimator,
            show(blocks[estimator]["differences"]["response"]),
            show(blocks[estimator]["values"]["uplift"]),
        ]
        for label, blocks, show in (("Profit", main, usd), ("Conversions", conversion, points))
        for estimator in ("AIPW", "IPW")
    ]
    seeds = [["0 (the verdict)", usd(profit["differences"]["response"])]]
    seeds += [[seed, usd(block["differences"]["response"])] for seed, block in results["bootstrap_seeds"].items()]
    return [
        "## The gates",
        "",
        f"At the {budget:.0%} budget and a {results['settings']['discount']:.0%} discount. Profit is in USD per"
        " customer, conversions in percentage points. Gates 1 and 3 need the interval against the response model above"
        " zero; against random targeting and emailing everyone, a higher estimate is enough (D44). A later gate never"
        " rescues an earlier one.",
        "",
        *_table(["Gate", "Comparison", "Difference", "Reading", "Result"], rows, left=2, words=2),
        "",
        "Emailing everyone sends far more emails, and an email adds conversions on average, so a smaller policy is"
        " expected to win fewer of them.",
        "",
        "Each policy against emailing no one:",
        "",
        *_table(["Policy", "Emailed", "Profit", "Conversions"], values),
        "",
        f"The uplift policy also emails {results['overlap']:.0%} of the customers the response model would email.",
        "",
        "AIPW decides, with IPW beside it (D34):",
        "",
        *_table(["Outcome", "Estimator", "Uplift − response", "Uplift alone"], estimators, left=2),
        "",
        "Gate 1 with other random seeds for the bootstrap (D85):",
        "",
        *_table(["Bootstrap seed", "Uplift − response"], seeds),
        "",
    ]


def _purchase_folds(results: Mapping) -> list[str]:
    choices = results["settings"]["choices"]
    return [str(k) for k, choice in enumerate(choices) if choice.split("-")[0] == ON_PURCHASES]


def _named(folds: Sequence[str]) -> str:
    return f"{'Fold' if len(folds) == 1 else 'Folds'} {_listed(folds)}"


def _sensitivities(results: Mapping) -> list[str]:
    settings = results["settings"]
    lines = [
        "## Gate 4: other discounts and budgets",
        "",
        "Reported, not gated. One setting changes at a time (D109).",
        "",
    ]
    for outcome in ("profit", "conversion"):
        show = SHOW[outcome]
        cases = {
            f"**Main: {settings['budget']:.0%} budget, {settings['discount']:.0%} discount**": results["main"][outcome][
                "AIPW"
            ],
            f"{settings['budget']:.0%} budget, no discount": results["no_discount"][outcome],
            **{
                f"{share} budget, {settings['discount']:.0%} discount": blocks[outcome]
                for share, blocks in results["budgets"].items()
            },
        }
        rows = [
            [
                name,
                f"{block['share_emailed']['uplift']:.1%}",
                show(block["values"]["uplift"]),
                *(show(block["differences"][other]) for other in ("response", "random", "everyone")),
            ]
            for name, block in cases.items()
        ]
        lines += [
            f"{'Profit' if outcome == 'profit' else 'Conversions'}, in {UNITS[outcome]}:",
            "",
            *_table(["Setting", "Emailed", "Uplift alone", "− response", "− random", "− everyone"], rows),
            "",
        ]
    lines += [
        "Without the discount, each fold's chosen learner was refitted on the new profit, with no new selection (D43).",
        "",
    ]
    folds = _purchase_folds(results)
    if folds:
        lines += [
            f"{_named(folds)} chose class transformation, which learns from purchases and not from profit. So the"
            " scores there are the same with and without the discount, and the guardrail checks purchases (D92).",
            "",
        ]
    return lines


def _stability(results: Mapping) -> list[str]:
    blocks = results["seeds"]
    passes = sum(above_zero(block["differences"]["response"]) for block in blocks.values())
    estimates = [block["differences"]["response"][0] for block in blocks.values()]
    rows = [
        [
            f"{seed} (the verdict)" if seed == "0" else seed,
            f"{block['share_emailed']['uplift']:.1%}",
            usd(block["differences"]["response"]),
            usd(block["values"]["uplift"]),
        ]
        for seed, block in blocks.items()
    ]
    return [
        "## Gate 5: the whole protocol with other seeds",
        "",
        f"Gate 1 passes for {passes} of the {len(blocks)} seeds. The estimates run from {min(estimates):+.4f} to"
        f" {max(estimates):+.4f} USD per customer. Each seed has its own folds, selection and models. Seed 0 decides.",
        "",
        *_table(["Seed", "Emailed", "Uplift − response", "Uplift alone"], rows),
        "",
    ]


def _capped(results: Mapping) -> list[str]:
    main, capped = results["main"]["profit"], results["capped"]

    def pick(block: Mapping) -> dict[str, Bounds]:
        return {"Gate 1": block["differences"]["response"], "Gate 1b": block["values"]["uplift"]}

    rows, sentences = [], []
    for gate in ("Gate 1", "Gate 1b"):
        for estimator in ("AIPW", "IPW"):
            rows.append([gate, estimator, usd(pick(main[estimator])[gate]), usd(pick(capped[estimator])[gate])])
        agree = above_zero(pick(main["AIPW"])[gate]) == above_zero(pick(capped["AIPW"])[gate])
        ending = "doesn't depend on the largest baskets" if agree else "is sensitive to the largest baskets"
        sentences.append(f"- {gate}: this gate {ending}.")
    return [
        "## With the largest baskets capped",
        "",
        "Every customer's spend is capped at $362.20 ([ADR 0004](../docs/decisions/0004-capped-spend-sensitivity.md))."
        " The policies are the same. This is a robustness check, not a profit figure to quote.",
        "",
        *_table(["Gate", "Estimator", "Main", "Capped"], rows, left=2),
        "",
        *sentences,
        "",
    ]


def _curves(results: Mapping) -> list[str]:
    lines = [
        "## Qini curves",
        "",
        "How much is gained by emailing the top-ranked customers first, with no guardrail. The dashed line is random"
        " targeting. The bands are 95% intervals at each point.",
        "",
        f"![Qini curve on profit]({CHARTS['profit'].as_posix()})",
        "",
        f"![Qini curve on conversions]({CHARTS['conversion'].as_posix()})",
        "",
        "The Qini coefficient is the area between the curve and the dashed line. Compare it within this data only.",
        "",
    ]
    rows = [
        [
            outcome.capitalize() + ("s" if outcome == "conversion" else ""),
            POLICIES[ranking],
            show(c["qini"]),
            show(c["auuc"]),
        ]
        for outcome, show in SHOW.items()
        for ranking, c in results["curves"][outcome].items()
    ]
    lines += [*_table(["Outcome", "Ranking", "Qini coefficient", "Area under the curve"], rows, left=2), ""]
    profit = results["curves"]["profit"]
    rows = [
        [k, *(usd(profit[ranking]["at_k"][k]) for ranking in ("uplift", "response"))] for k in profit["uplift"]["at_k"]
    ]
    return [
        *lines,
        "Profit per **emailed** customer among the top-ranked, in USD:",
        "",
        *_table(["Top", "Uplift ranking", "Response ranking"], rows),
        "",
    ]


def _calibration(results: Mapping) -> list[str]:
    table = results["calibration"]
    lines = [
        "## Calibration by tenths",
        "",
        "Customers are ranked by uplift score inside each fold and cut into ten equal groups. A calibrated score would"
        " match the measured uplift.",
        "",
    ]
    folds = _purchase_folds(results)
    if folds:
        lines += [
            f"{_named(folds)} chose class transformation, whose score is a change in the purchase rate, so it is left"
            " out: a rate can't be compared with dollars (D110).",
            "",
        ]
    if not table["deciles"]:
        return [*lines, "No fold is scored in dollars, so there is no table.", ""]
    rows = [
        [
            f"{i} (highest)" if i == 1 else str(i),
            f"{row['customers']:,}",
            f"{row['mean_score']:+.4f}",
            usd(row["value"]),
        ]
        for i, row in enumerate(table["deciles"], start=1)
    ]
    return [
        *lines,
        *_table(["Tenth", "Customers", "Mean score, USD", "Measured uplift, USD"], rows),
        "",
    ]


# --- the report and the charts ----------------------------------------------------------------------------------------


def build_report(results: Mapping, econ: Economics) -> str:
    rehearsal = results["kind"] == "rehearsal"
    title = "# Evaluation: does targeting by uplift pay? (Phase 6)"
    lines = [
        *(
            ["**REHEARSAL: shuffled outcomes and invented scores. Nothing below is a result.**", ""]
            if rehearsal
            else []
        ),
        _first_line(results),
        "",
        *(line for sentence in _after_the_verdict(results) for line in (sentence, "")),
        title,
        "",
        *_source(results),
        "- **The question:** does emailing the customers with the highest predicted uplift earn more than emailing the"
        " likeliest buyers? The rules were fixed before any model ran, and this is the one judging run they allow.",
        f"- **Economics:** a {econ.margin_rate:.0%} margin, ${econ.cost_per_contact:.2f} per email and a"
        f" {econ.discount_rate:.0%} discount for emailed buyers. These values are illustrative (D03).",
        "",
        *_how_to_read(results),
        *_gates(results),
        *_sensitivities(results),
        *_stability(results),
        *_capped(results),
        *_curves(results),
        *_calibration(results),
    ]
    return "\n".join(lines)


SURFACE, INK, MUTED, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
COLOURS = {"uplift": "#257de0", "response": "#f47230"}


def _chart(results: Mapping, outcome: str, path: Path) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    scale = 100 if outcome == "conversion" else 1
    x = 100 * Q_GRID
    figure = Figure(figsize=(8, 4.6), dpi=150, facecolor=SURFACE, layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.add_subplot(facecolor=SURFACE)
    for ranking, colour in COLOURS.items():
        curve = results["curves"][outcome][ranking]["curve"]
        estimate, low, high = ([scale * point[i] for point in curve] for i in range(3))
        axes.fill_between(x, low, high, color=colour, alpha=0.14, linewidth=0)
        axes.plot(x, estimate, color=colour, linewidth=2, label=f"{POLICIES[ranking]} ranking")
    axes.plot([0, 100], [0, estimate[-1]], color=MUTED, linewidth=1.5, linestyle=(0, (4, 3)), label="Random")
    axes.axhline(0, color=MUTED, linewidth=0.8)
    budget = 100 * results["settings"]["budget"]
    axes.axvline(budget, color=MUTED, linewidth=0.8, linestyle=(0, (1, 2)))
    axes.annotate(
        f"{budget:.0f}% budget",
        (budget, 1),
        xycoords=("data", "axes fraction"),
        xytext=(5, -4),
        textcoords="offset points",
        va="top",
        color=MUTED,
        fontsize=9,
    )
    what = "profit" if outcome == "profit" else "conversions"
    heading = f"Incremental {what} by share of customers emailed"
    axes.set_title(
        f"REHEARSAL: {heading}" if results["kind"] == "rehearsal" else heading, loc="left", color=INK, fontsize=12
    )
    axes.set_xlabel("Customers emailed, highest score first (%)", color=MUTED)
    axes.set_ylabel(UNITS[outcome][0].upper() + UNITS[outcome][1:], color=MUTED)
    axes.set_xlim(0, 100)
    axes.grid(axis="y", color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(colors=MUTED, length=0)
    for side in axes.spines.values():
        side.set_visible(False)
    axes.legend(frameon=False, labelcolor=INK, fontsize=9, loc="lower left" if outcome == "profit" else "upper left")
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, metadata={"Software": None})


def write_report(results: Mapping, folder: Path, econ: Economics) -> None:
    """Write evaluation.md and its charts into `folder`."""
    folder = Path(folder)
    text = build_report(results, econ)
    folder.mkdir(parents=True, exist_ok=True)
    for outcome, path in CHARTS.items():
        _chart(results, outcome, folder / path)
    (folder / REPORT.name).write_text(text)


def main(root: Path) -> None:
    root = Path(root)
    path = root / RESULTS
    if not path.exists():
        raise EvaluationError(f"{RESULTS} doesn't exist: only `make judge` writes it, after the manager's go (D105)")
    results = json.loads(path.read_text())
    if results["kind"] != "official":
        raise EvaluationError(f"{RESULTS} holds a {results['kind']}, not the judging run")
    write_report(results, (root / REPORT).parent, load_economics())
    print(f"wrote {REPORT} and {len(CHARTS)} charts")
