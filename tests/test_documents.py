"""The documents written by hand: their numbers come from a report, their links work, and they stay short."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = "\n".join(
    path.read_text()
    for path in [
        *sorted((ROOT / "reports").glob("*.md")),
        ROOT / "docs" / "limitations.md",
        ROOT / "configs" / "economics.yaml",
    ]
)
# Numbers that aren't results, and why. Anything else must be in a report
EXPLAINED = {
    "docs/iteration_plan.md": {
        "1.2": "worked out in the sentence: 30% / (30% - 5%)",
    },
    "docs/writeup.md": {},
    "CHANGELOG.md": {"2027": "the date of the release"},
    "README.md": {"3.10": "the oldest Python that works, from pyproject.toml"},
}
LONGEST = {"docs/iteration_plan.md": 1_000, "docs/writeup.md": 850, "README.md": 1_200}  # words: about two pages


def plain(text):
    """The text without links' targets, code, decision and limitation IDs, headings' numbers and list numbers."""
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"`[^`]*`", "", text)
    text = re.sub(r"\b(?:[DL]\d+|ADR \d{4})\b", "", text)
    text = re.sub(r"\bPhases? \d+(?:–\d+)?", "", text)
    return re.sub(r"^(?:#+ )?\d+\. ", "", text, flags=re.M)


def figures(text):
    """Every number as it is written, with its percent sign: 0.4%, 460,000, −0.0118."""
    return set(re.findall(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?%?", plain(text).replace(", ", " , ")))


def known(figure):
    """Whether a report holds this number, as a whole and not as part of a longer one."""
    return re.search(rf"(?<![\d.,]){re.escape(figure)}(?![\d%]|[.,]\d)", SOURCES) is not None


@pytest.mark.parametrize("name", EXPLAINED)
def test_every_number_comes_from_a_report(name):
    found = figures((ROOT / name).read_text())
    assert len(found) > 10  # the search works
    assert sorted(figure for figure in found if not known(figure) and figure not in EXPLAINED[name]) == []


@pytest.mark.parametrize("name", EXPLAINED)
def test_no_explanation_is_left_over(name):
    found = figures((ROOT / name).read_text())
    assert set(EXPLAINED[name]) == {figure for figure in found if not known(figure)}


@pytest.mark.parametrize("name", LONGEST)
def test_it_stays_short(name):
    assert len((ROOT / name).read_text().split()) <= LONGEST[name]


def test_a_changed_digit_would_be_noticed():
    text = (ROOT / "docs" / "iteration_plan.md").read_text()
    for right, wrong in (("460,000", "461,000"), ("0.4%", "0.6%"), ("9,600", "9,700"), ("82%", "87%")):
        assert right in text and wrong in figures(text.replace(right, wrong)) and not known(wrong)
    assert not known("60,000") and not known("4%") and not known("0.9")  # parts of longer numbers


# --- the verdict ------------------------------------------------------------------------------------------------------


def money(numbers, digits):
    """[0.0195, -0.0146, 0.0560] as the documents write it: the estimate without its sign, and the interval."""
    estimate, *ends = (f"{'−' if number < 0 else '+'}${abs(number):.{digits}f}" for number in numbers)
    return estimate, f"[{ends[0]}, {ends[1]}]"


def one_line(name):
    return " ".join((ROOT / name).read_text().replace("> ", "").replace("**", "").split())


@pytest.mark.parametrize("name", ["README.md", "CHANGELOG.md", "docs/writeup.md", "docs/model_card.md"])
def test_the_verdict_is_quoted_with_everything_that_belongs_to_it(name):
    """D116: the interval, "no evidence of a difference" and random targeting, straight from the judge's numbers."""
    judged = json.loads((ROOT / "reports" / "evaluation.json").read_text())["main"]["profit"]["AIPW"]["differences"]
    estimate, interval = money(judged["response"], 4)
    against_random = " ".join(money(judged["random"], 3))
    text = one_line(name)
    start = text.index(estimate[1:])  # the documents write "$0.0195 per customer above"
    assert "above" in text[start : start + 40]
    quoted = text[start : start + 420]
    assert interval in quoted and "no evidence of a difference" in quoted and against_random in quoted.replace("(", "")


@pytest.mark.parametrize("name", ["README.md", "docs/writeup.md"])
def test_choosing_the_email_is_quoted_as_no_evidence(name):
    """D128."""
    saved = json.loads((ROOT / "reports" / "decision_policy.json").read_text())["per_email"]["AIPW"]["differences"]
    estimate, interval = money(saved["same_random"], 3)
    before, _, after = one_line(name).partition(estimate)
    assert interval in after[:45] and "o evidence that choosing" in before[-160:]


@pytest.mark.parametrize("name", ["README.md", "docs/writeup.md", "docs/model_card.md"])
def test_the_results_without_the_assumed_discount_are_there(name):
    """D174: a reader must learn that the discount is ours, and what both headline results are without it."""
    report = (ROOT / "reports" / "preliminary_check.md").read_text()
    row = re.search(r"^\| \*\*Any email\*\* \|.*", report, re.M).group(0)
    earned = [float(number) for number in re.findall(r"[+-][\d.]+", row.split("|")[-2])]
    judged = json.loads((ROOT / "reports" / "evaluation.json").read_text())["no_discount"]["profit"]
    text = one_line(name)
    assert " ".join(money(earned, 3)) in text
    assert " ".join(money(judged["differences"]["response"], 4)) in text
    assert re.search(r"2008 emails (had|carried) no discount", text)


def test_the_iteration_plan_gives_the_interval_of_what_the_email_earned():
    assert "$0.079 per customer [+$0.007, +$0.144]" in one_line("docs/iteration_plan.md")


def test_the_failure_comes_first():
    first = (ROOT / "docs" / "writeup.md").read_text().split("\n\n")[1]
    assert first.startswith("**The verdict is FAIL.**")
    top = (ROOT / "README.md").read_text().split("\n## ")[0].split("</div>")[1].strip()
    assert top.startswith("**The targeting model failed its test.**")


def test_an_ai_assistants_part_is_said():
    assert "An AI assistant, Claude, played" in one_line("docs/writeup.md")
    assert "An AI assistant, Claude, played" in one_line("README.md")


# --- links and the version --------------------------------------------------------------------------------------------

DOCUMENTS = sorted(
    str(path.relative_to(ROOT))
    for pattern in ("*.md", "docs/**/*.md", "reports/*.md", "data/*.md", ".github/*.md")
    for path in ROOT.glob(pattern)
)


def anchor(title):
    title = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", title)  # a link in a heading counts as its words
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


@pytest.mark.parametrize("name", DOCUMENTS)
def test_links_lead_somewhere(name):
    path = ROOT / name
    text = re.sub(r"```.*?```", "", path.read_text(), flags=re.S)
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if target.startswith("http"):
            continue
        file, _, part = target.partition("#")
        linked = (path.parent / file).resolve() if file else path
        assert linked.exists(), target
        if part:
            assert part in map(anchor, re.findall(r"^#+ (.+)$", linked.read_text(), re.M)), target


def test_every_document_is_looked_at():
    assert {"README.md", "CHANGELOG.md", "docs/decisions/0001-economics.md", "data/README.md"} <= set(DOCUMENTS)


def test_the_release_has_one_version():
    version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    newest = re.search(r"^## ([\d.]+)", (ROOT / "CHANGELOG.md").read_text(), re.M).group(1)
    cited = re.search(r"version = \{([^}]+)\}", (ROOT / "README.md").read_text()).group(1)
    assert version == newest == cited
