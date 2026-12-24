"""reports/evaluation.md: the words are fixed before the result is known (ADR 0003 §9, ADR 0004; D85, D111, D112)."""

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from uplift_targeting.config import load_economics
from uplift_targeting.evaluate import evaluation, judge
from uplift_targeting.evaluate.evaluation import EvaluationError, build_report, main, smallest_detectable, write_report

ROOT = Path(__file__).resolve().parents[1]
STRONG = re.compile(r"\b(beats?|earns?|earned|loses?|lost|better|worse|wins?|significant\w*)\b", re.IGNORECASE)

NOISE = [0.004, -0.028, 0.036]
GOOD = [0.050, 0.018, 0.082]
BAD = [-0.050, -0.082, -0.018]


def block(response=NOISE, value=NOISE, random=GOOD, everyone=GOOD, share=0.288):
    return {
        "share_emailed": {"uplift": share, "response": 0.3, "random": 0.3, "everyone": 1.0},
        "values": {"uplift": value, "response": BAD, "random": BAD, "everyone": BAD},
        "differences": {"response": response, "random": random, "everyone": everyone},
    }


@pytest.fixture(scope="module")
def shape():
    """A complete set of numbers, whose values the tests replace."""
    curve = {
        "curve": [[q / 1000, q / 1000 - 0.01, q / 1000 + 0.01] for q in range(101)],
        "qini": NOISE,
        "auuc": NOISE,
        "at_k": {k: NOISE for k in ("10%", "20%", "30%", "50%")},
    }
    return {
        "kind": "official",
        "run": {
            "commit": "abc1234" + "0" * 33,
            "versions": {"python": "3.14.6"},
            "adr_0003_sha256": "68912db1" + "0" * 56,
            "rerun_reason": None,
            "attempts": [{"commit": "abc", "versions": {}, "rerun_reason": None, "finished": True}],
        },
        "settings": {
            "customers": 64000,
            "buyers": 578,
            "propensity": 0.6671,
            "budget": 0.3,
            "discount": 0.1,
            "resamples": 2000,
            "choices": ["TO-G2", "S-G3", "S-G2", "S-G2", "CT-G1"],
        },
        "overlap": 0.41,
        "budgets": {b: {"profit": block(GOOD, GOOD), "conversion": block()} for b in ("10%", "20%", "50%")},
        "no_discount": {"profit": block(GOOD, GOOD), "conversion": block()},
        "curves": {o: {"uplift": curve, "response": curve} for o in ("profit", "conversion")},
        "calibration": {
            "folds": [0, 1, 2, 3],
            "deciles": [{"customers": 5120, "mean_score": 0.1 - d / 50, "value": BAD} for d in range(10)],
        },
    }


@pytest.fixture
def results(shape):
    """Fill in the main gates. By default every bootstrap seed and the capped run agree with them."""

    def make(main, conversion=None, seeds=None, bootstrap=None, capped=None, **changes):
        filled = copy.deepcopy(shape)
        filled["main"] = {
            "profit": {"AIPW": main, "IPW": main},
            "conversion": {"AIPW": conversion or block(), "IPW": conversion or block()},
        }
        filled["bootstrap_seeds"] = {str(s): main for s in (1, 2, 3, 4)} | (bootstrap or {})
        filled["seeds"] = {str(s): main for s in range(5)} | (seeds or {})
        filled["capped"] = {"AIPW": capped or main, "IPW": capped or main}
        return copy.deepcopy(filled | changes)

    return make


def report(results):
    return build_report(results, load_economics())


def first(text):
    return text.splitlines()[0]


def verdict_part(text):
    """The result line and the sentences after it, up to the first section."""
    return text.split("\n## ")[0]


# --- the result line: every row of ADR 0003 §9 ------------------------------------------------------------------------

ROWS = [
    (block(GOOD, GOOD), "PASS: targeting earns incremental profit"),
    (block(GOOD, NOISE), "PASS: beats the response model, but no evidence that targeting earns money"),
    (block(GOOD, BAD), "PASS: beats the response model, but no evidence that targeting earns money"),
    (block(GOOD, GOOD, share=0.049), "PASS by abstention: the best policy is to email almost no one"),
    (block(GOOD, NOISE, share=0.0), "PASS by abstention: the best policy is to email almost no one"),
    (block(NOISE, GOOD), "FAIL"),
    (block(NOISE, NOISE), "FAIL"),
    (block(BAD, BAD), "FAIL"),
    (block(BAD, GOOD, share=0.01), "FAIL"),
]


@pytest.mark.parametrize(("main_block", "line"), ROWS)
def test_the_first_line_is_the_adrs_result_line(results, main_block, line):
    text = first(report(results(main_block)))
    assert text.startswith(f"**{line}.** ")
    difference, value = main_block["differences"]["response"], main_block["values"]["uplift"]
    for estimate, low, high in (difference, value):
        assert f"{estimate:+.4f} [{low:+.4f}, {high:+.4f}]" in text
    assert f"{main_block['share_emailed']['uplift']:.1%} of customers" in text


def test_the_adr_has_the_same_lines():
    adr = (ROOT / "docs/decisions/0003-evaluation-protocol.md").read_text()
    for _, line in ROWS:
        assert f'"{line}"' in adr


def test_the_edges(results):
    """An interval that only touches zero isn't above it, and 5% emailed is not almost no one."""
    assert first(report(results(block([0.03, 0.0, 0.06], GOOD)))).startswith("**FAIL.**")
    assert first(report(results(block(GOOD, GOOD, share=0.05)))).startswith("**PASS: targeting earns")
    assert first(report(results(block(GOOD, [0.03, 0.0, 0.06])))).startswith("**PASS: beats the response model, but")


def test_the_claim_that_targeting_earns_profit_is_in_the_first_row_only(results):
    for main_block, line in ROWS:
        assert ("targeting earns incremental profit" in report(results(main_block))) == line.endswith("profit")


# --- the sentences after it (D112) ------------------------------------------------------------------------------------


def test_a_fail_with_zero_in_the_interval(results):
    text = verdict_part(report(results(block(NOISE, NOISE))))
    assert "No evidence of a difference between the two policies." in text
    assert "The response model earned more" not in text
    assert "with 80% power is about 0.046 USD per customer" in text  # 2.8 x 0.064 / 3.92


def test_a_fail_with_the_interval_below_zero(results):
    text = verdict_part(report(results(block(BAD, NOISE))))
    assert "The response model earned more." in text
    assert "No evidence of a difference" not in text
    assert "with 80% power" in text


def test_a_negative_estimate_is_not_enough_to_say_that_the_response_model_earned_more(results):
    text = verdict_part(report(results(block([-0.02, -0.06, 0.01]))))
    assert "No evidence of a difference between the two policies." in text
    assert "The response model earned more" not in text


def test_the_smallest_detectable_difference():
    assert smallest_detectable([0.0, -0.0196, 0.0196]) == pytest.approx(0.028)


def test_a_fail_whose_uplift_policy_is_above_zero_makes_no_claim(results):
    text = report(results(block(NOISE, GOOD)))
    assert "This report doesn't claim that targeting earns profit, because gate 1 failed." in verdict_part(text)
    assert "earns money" not in text
    assert "doesn't claim" not in report(results(block(NOISE, NOISE)))


@pytest.mark.parametrize(
    ("random", "everyone", "sentence"),
    [
        (BAD, GOOD, "But it doesn't beat random targeting."),
        (GOOD, BAD, "But it doesn't beat emailing everyone."),
        (BAD, [0.0, -0.1, 0.1], "But it doesn't beat random targeting or emailing everyone."),
    ],
)
def test_a_pass_that_fails_gate_2(results, random, everyone, sentence):
    text = report(results(block(GOOD, GOOD, random=random, everyone=everyone)))
    assert first(text).startswith("**PASS: targeting earns incremental profit.**")
    assert sentence in verdict_part(text)


def test_nothing_is_added_to_a_clean_pass(results):
    text = verdict_part(report(results(block(GOOD, GOOD))))
    for words in ("But it", "80% power", "No evidence", "borderline", "doesn't claim"):
        assert words not in text


@pytest.mark.parametrize(("main_block", "other"), [(block(GOOD, GOOD), NOISE), (block(NOISE), GOOD)])
@pytest.mark.parametrize("seed", ["1", "4"])
def test_a_bootstrap_seed_that_changes_the_outcome_makes_it_borderline(results, main_block, other, seed):
    text = verdict_part(report(results(main_block, bootstrap={seed: block(other)})))
    assert "This verdict is borderline" in text
    assert "borderline" not in verdict_part(report(results(main_block)))


@pytest.mark.parametrize("main_block", [block(GOOD, GOOD), block(NOISE)])
def test_three_sentences_are_always_there(results, main_block):
    text = verdict_part(report(results(main_block)))
    assert "The intervals don't cover the variation from refitting the models" in text
    assert "five passes wouldn't be five independent confirmations" in text
    assert "The response model is a weak opponent" in text


# --- the other parts --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("main_block", [block(GOOD, GOOD), block(NOISE), block(BAD, GOOD)])
def test_strong_words_are_for_the_main_gates_only(results, main_block):
    """D111, with sensitivities whose intervals exclude zero."""
    text = report(results(main_block, seeds={"2": block(GOOD, GOOD)}))
    sections = {part.splitlines()[0]: part for part in text.split("\n## ")[1:]}
    assert len(sections) == 6
    for title, part in sections.items():
        if title != "The gates":
            assert not STRONG.search(part), title


def test_what_each_gate_needs_to_pass(results):
    """An interval above zero against the response model; a higher estimate against the other two (D44)."""
    higher = NOISE  # a higher estimate, with zero in the interval
    text = report(results(block(higher, random=higher, everyone=BAD), block(higher, random=higher, everyone=BAD)))
    gates = {}
    for line in text.splitlines():
        cells = [cell.strip(" *") for cell in line.strip("|").split("|")]
        if len(cells) == 5 and cells[0] in ("1 · Verdict", "2", "3"):
            gates[(cells[0], cells[1].split("− ")[1])] = cells[4]
    assert gates == {
        ("1 · Verdict", "response"): "Fail",
        ("2", "random"): "Pass",
        ("2", "email everyone"): "Fail",
        ("3", "response"): "Fail",
        ("3", "random"): "Pass",
        ("3", "email everyone"): "Fail",
    }


def test_gate_5_counts_the_seeds_that_pass(results):
    text = report(results(block(NOISE), seeds={"2": block(GOOD), "3": block(GOOD)}))
    assert "Gate 1 passes for 2 of the 5 seeds" in text


@pytest.mark.parametrize(
    ("main_block", "capped", "gate_1", "gate_1b"),
    [
        (block(GOOD, GOOD), block(GOOD, GOOD), "doesn't depend", "doesn't depend"),
        (block(GOOD, GOOD), block(NOISE, GOOD), "is sensitive", "doesn't depend"),
        (block(NOISE, NOISE), block(BAD, GOOD), "doesn't depend", "is sensitive"),
    ],
)
def test_the_capped_section_uses_adr_0004s_two_sentences(results, main_block, capped, gate_1, gate_1b):
    text = report(results(main_block, capped=capped))
    ends = {
        "doesn't depend": "doesn't depend on the largest baskets",
        "is sensitive": "is sensitive to the largest baskets",
    }
    assert f"Gate 1: this gate {ends[gate_1]}." in text
    assert f"Gate 1b: this gate {ends[gate_1b]}." in text


def test_the_folds_scored_on_purchases_are_named(results):
    text = report(results(block()))
    assert "Fold 4 chose class transformation" in text
    settings = results(block())["settings"] | {"choices": ["S-G1"] * 5}
    assert "class transformation" not in report(results(block(), settings=settings))


def test_conversions_are_in_percentage_points(results):
    text = report(results(block(), conversion=block([0.001, -0.002, 0.004])))
    assert "+0.100 [-0.200, +0.400]" in text


def test_the_header_ties_the_report_to_the_run(results):
    text = report(results(block()))
    assert "abc1234" in text and "68912db1" in text
    assert "rerun" not in text.lower()
    again = results(block())
    again["run"]["rerun_reason"] = "a bug in the share emailed"
    again["run"]["attempts"] *= 2
    text = report(again)
    assert "a bug in the share emailed" in verdict_part(text)
    assert "2 attempts" in verdict_part(text)


# --- rehearsals and files ---------------------------------------------------------------------------------------------


def test_a_rehearsal_says_so_first(results):
    numbers = results(block(), kind="rehearsal")
    del numbers["run"]
    text = report(numbers)
    assert "REHEARSAL" in first(text)
    assert text.splitlines()[2].startswith("**FAIL.**")
    assert "REHEARSAL" not in report(results(block()))


def test_the_report_and_charts_are_written_and_the_same_each_time(results, tmp_path):
    numbers = results(block())
    write_report(numbers, tmp_path / "a", load_economics())
    write_report(numbers, tmp_path / "b", load_economics())
    names = {str(p.relative_to(tmp_path / "a")) for p in (tmp_path / "a").rglob("*") if p.is_file()}
    assert names == {"evaluation.md", "figures/qini_profit.png", "figures/qini_conversion.png"}
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    text = (tmp_path / "a" / "evaluation.md").read_text()
    for link in re.findall(r"\]\((figures/[^)]+)\)", text):
        assert (tmp_path / "a" / link).exists()


def test_make_evaluation_reads_the_judges_file_only(results, tmp_path):
    with pytest.raises(EvaluationError, match="make judge"):
        main(tmp_path)
    path = tmp_path / judge.RESULTS
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(results(block(), kind="rehearsal")))
    with pytest.raises(EvaluationError, match="rehearsal"):
        main(tmp_path)
    assert not (tmp_path / judge.REPORT).exists()
    path.write_text(json.dumps(results(block())))
    main(tmp_path)
    assert first((tmp_path / judge.REPORT).read_text()).startswith("**FAIL.**")


def test_the_report_never_judges():
    """Rewording the report must not be able to value a policy again (D108)."""
    source = Path(evaluation.__file__).read_text()
    for name in ("paired_bootstrap", "measure(", "import measure", "load_scores", "load_data", "run_judge"):
        assert name not in source


def test_the_script_asks_for_the_result_first(tmp_path):
    """Run a copy in an empty folder: in this repository, the script would rewrite the committed report."""
    script = tmp_path / "scripts" / "evaluation.py"
    script.parent.mkdir()
    script.write_text((ROOT / "scripts" / "evaluation.py").read_text())
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert done.returncode != 0 and "make judge" in done.stderr
