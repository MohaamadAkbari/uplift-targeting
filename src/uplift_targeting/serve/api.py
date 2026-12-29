"""The "what if the budget changes?" API (D129, D137).

It answers only from the budgets that were measured, in reports/decision_policy.json. It never fills in between them,
and it refuses anything it doesn't fully understand: a misspelled parameter would otherwise get the default's numbers.
It needs no model and no customer data.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[3]
RESULTS = Path("reports/decision_policy.json")
VERDICT = "FAIL"  # final (D115); a test compares it with reports/evaluation.json
UNIT = "USD of profit per customer over two weeks, against emailing no one, with a 95% interval"
NOTE = (
    "The policy failed its test. These numbers describe the judged policy on one 2008 campaign, not the production "
    "model's list, under illustrative economics. They are descriptive and don't show that a budget pays."
)
PARAMETERS = ("budget", "discount")


class Interval(BaseModel):
    estimate: float
    low: float
    high: float


class Change(BaseModel):
    from_budget: float
    change: Interval


class Answer(BaseModel):
    verdict: str
    note: str
    budget: float
    discount: float
    share_emailed: float  # can be below the budget: nobody scored at or below zero is emailed (D07)
    unit: str
    uplift_policy: Interval
    random_targeting: Interval
    change_from_previous_budget: Change | None  # none at the smallest budget


class Refusal(BaseModel):
    problem: str
    measured_budgets: list[float]
    measured_discounts: list[float]


class Health(BaseModel):
    status: str
    results_commit: str


class Refused(Exception):
    """A request for something that wasn't measured, or that isn't clear."""


def _interval(numbers: list[float]) -> Interval:
    estimate, low, high = numbers
    return Interval(estimate=estimate, low=low, high=high)


def _percent(name: str) -> int:
    return int(name.removesuffix("%"))


def _answers(results: dict) -> dict[tuple[float, float], Answer]:
    """Every answer the API can give, by discount and budget. Built at the start, so a bad file stops it there."""
    answers = {}
    for discount, simulated in results["simulator"].items():
        previous = None
        for percent in sorted(map(_percent, simulated["budgets"])):
            point = simulated["budgets"][f"{percent}%"]
            change = None
            if previous is not None:
                step = _interval(simulated["steps"][f"{previous}% to {percent}%"])
                change = Change(from_budget=previous / 100, change=step)
            # percent / 100 is the same float that "0.35" is read as, so an exact lookup finds it
            key = (_percent(discount) / 100, percent / 100)
            answers[key] = Answer(
                verdict=VERDICT,
                note=NOTE,
                budget=key[1],
                discount=key[0],
                share_emailed=point["share_emailed"],
                unit=UNIT,
                uplift_policy=_interval(point["uplift"]),
                random_targeting=_interval(point["random"]),
                change_from_previous_budget=change,
            )
            previous = percent
    return answers


def create_app(root: str | Path = ROOT) -> FastAPI:
    results = json.loads((Path(root) / RESULTS).read_text())
    if results["kind"] != "official":
        raise ValueError(f"{RESULTS} doesn't hold the official run, so it isn't served")
    answers, commit = _answers(results), results["run"]["commit"]
    discounts, budgets = (sorted(set(values)) for values in zip(*answers, strict=True))

    app = FastAPI(title="Uplift targeting: what if the budget changes?", description=NOTE)

    def refuse(problem: str) -> JSONResponse:
        refusal = Refusal(problem=problem, measured_budgets=budgets, measured_discounts=discounts)
        return JSONResponse(refusal.model_dump(), status_code=422)

    @app.exception_handler(Refused)
    async def refused(request: Request, error: Refused) -> JSONResponse:
        return refuse(str(error))

    @app.exception_handler(RequestValidationError)
    async def not_a_number(request: Request, error: RequestValidationError) -> JSONResponse:
        return refuse("; ".join(f"{problem['loc'][-1]}: {problem['msg']}" for problem in error.errors()))

    @app.get("/what-if", responses={422: {"model": Refusal}})
    async def what_if(request: Request, budget: float, discount: float = 0.1) -> Answer:
        """What the judged policy was worth at one of the measured budgets."""
        given = Counter(name for name, _ in request.query_params.multi_items())
        unknown = sorted(set(given) - set(PARAMETERS))
        if unknown:
            raise Refused(f"unknown parameters: {', '.join(unknown)}. Use only {' and '.join(PARAMETERS)}")
        repeated = sorted(name for name, count in given.items() if count > 1)
        if repeated:
            raise Refused(f"given more than once: {', '.join(repeated)}")
        answer = answers.get((discount, budget))
        if answer is None:
            raise Refused("this budget and discount weren't measured, and nothing is filled in between")
        return answer

    @app.get("/health")
    async def health() -> Health:
        return Health(status="ok", results_commit=commit)

    return app
