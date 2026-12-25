"""The what-if API: only measured points, exactly as saved, and never a quiet wrong answer (D129, D137)."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from uplift_targeting.evaluate.evaluation import verdict
from uplift_targeting.serve.api import RESULTS, VERDICT, create_app

ROOT = Path(__file__).resolve().parents[1]
SAVED = json.loads((ROOT / RESULTS).read_text())
BUDGETS = list(range(5, 65, 5))
POINTS = [(budget, discount) for discount in (0, 10) for budget in BUDGETS]


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(ROOT))


def three(interval):
    return [interval["estimate"], interval["low"], interval["high"]]


@pytest.mark.parametrize(("budget", "discount"), POINTS)
def test_every_measured_point_is_the_saved_one(client, budget, discount):
    answer = client.get(f"/what-if?budget={budget / 100}&discount={discount / 100}")
    assert answer.status_code == 200
    body, saved = answer.json(), SAVED["simulator"][f"{discount}%"]
    point = saved["budgets"][f"{budget}%"]
    assert (body["budget"], body["discount"]) == (budget / 100, discount / 100)
    assert body["share_emailed"] == point["share_emailed"]
    assert three(body["uplift_policy"]) == point["uplift"]
    assert three(body["random_targeting"]) == point["random"]
    if budget == 5:
        assert body["change_from_previous_budget"] is None
    else:
        change = body["change_from_previous_budget"]
        assert change["from_budget"] == (budget - 5) / 100
        assert three(change["change"]) == saved["steps"][f"{budget - 5}% to {budget}%"]


def test_there_are_24_points():
    assert len(POINTS) == 24 == sum(len(s["budgets"]) for s in SAVED["simulator"].values())


def test_every_answer_carries_the_verdict_and_whose_numbers_they_are(client):
    body = client.get("/what-if?budget=0.3").json()
    assert body["verdict"] == "FAIL"
    assert "failed its test" in body["note"]
    assert "not the production model's list" in body["note"]
    assert "per customer" in body["unit"]


def test_the_verdict_is_the_judges():
    main = json.loads((ROOT / "reports" / "evaluation.json").read_text())["main"]["profit"]["AIPW"]
    judged = verdict(main["differences"]["response"], main["values"]["uplift"], main["share_emailed"]["uplift"])
    assert judged == VERDICT


def test_the_discount_is_10_percent_unless_given(client):
    assert client.get("/what-if?budget=0.3").json() == client.get("/what-if?budget=0.3&discount=0.1").json()


@pytest.mark.parametrize("same", ["0.40", "4e-1", ".4"])
def test_other_ways_to_write_a_measured_budget_work(client, same):
    assert client.get(f"/what-if?budget={same}").json() == client.get("/what-if?budget=0.4").json()


@pytest.mark.parametrize(
    "query",
    [
        "budget=0.3&dicsount=0",  # misspelled: the default discount would have answered
        "budget=0.3&discount=0.104",
        "budget=0.3&discount=nan",
        "budget=nan",
        "budget=inf",
        "budget=0.33",  # between two measured points
        "budget=0.3000001",
        "budget=0.65",
        "budget=0",
        "budget=-0.3",
        "budget=30",
        "budget=abc",
        "budget=",
        "budget=0.3&discount=",
        "budget=0.3&budget=0.4",
        "budget=0.3&discount=0&discount=0.1",
        "Budget=0.3",
        "discount=0.1",
        "",
    ],
)
def test_everything_else_is_refused_with_the_measured_points(client, query):
    answer = client.get(f"/what-if?{query}")
    assert answer.status_code == 422
    body = answer.json()
    assert body["measured_budgets"] == [b / 100 for b in BUDGETS]
    assert body["measured_discounts"] == [0.0, 0.1]
    assert body["problem"]


def test_a_refusal_names_the_problem(client):
    assert "dicsount" in client.get("/what-if?budget=0.3&dicsount=0").json()["problem"]
    assert "budget" in client.get("/what-if").json()["problem"]
    assert "more than once" in client.get("/what-if?budget=0.3&budget=0.4").json()["problem"]


def test_health_says_which_results_it_serves(client):
    assert client.get("/health").json() == {"status": "ok", "results_commit": SAVED["run"]["commit"]}


def test_no_answer_uses_a_strong_word(client):
    """The analysis is descriptive, so it is numbers and intervals only (D125)."""
    pages = ["/health", "/openapi.json", "/what-if?budget=0.33"]
    pages += [f"/what-if?budget={b / 100}&discount={d / 100}" for b, d in POINTS]
    for page in pages:
        text = client.get(page).text
        assert not re.search(r"\b(better|best|beats?|earns?|wins?|worse|loses?)\b", text, re.I), page


def test_it_is_read_only(client):
    assert client.post("/what-if?budget=0.3").status_code == 405


def copy_of_results(tmp_path, change):
    results = json.loads((ROOT / RESULTS).read_text())
    change(results)
    (tmp_path / RESULTS).parent.mkdir(parents=True)
    (tmp_path / RESULTS).write_text(json.dumps(results))
    return tmp_path


def test_a_rehearsals_numbers_are_never_served(tmp_path):
    root = copy_of_results(tmp_path, lambda r: r.update(kind="rehearsal"))
    with pytest.raises(ValueError, match="official"):
        create_app(root)


def test_a_file_with_a_missing_point_stops_it_at_the_start(tmp_path):
    root = copy_of_results(tmp_path, lambda r: r["simulator"]["10%"]["steps"].pop("35% to 40%"))
    with pytest.raises(KeyError):
        create_app(root)


def test_it_needs_only_the_results_file(tmp_path):
    (tmp_path / RESULTS).parent.mkdir(parents=True)
    shutil.copy(ROOT / RESULTS, tmp_path / RESULTS)
    assert TestClient(create_app(tmp_path)).get("/what-if?budget=0.3").status_code == 200


def test_it_loads_no_model_library():
    code = (
        "import sys, uplift_targeting.serve.api as api; api.create_app(); "
        "print([m for m in ('lightgbm', 'sklearn', 'pandas') if m in sys.modules])"
    )
    done = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert done.stdout.strip() == "[]"
