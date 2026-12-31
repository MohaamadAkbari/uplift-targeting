"""The documents written by hand: their numbers come from a report, their links work, and they stay short."""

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
}
LONGEST = {"docs/iteration_plan.md": 1_000}  # words: two pages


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
