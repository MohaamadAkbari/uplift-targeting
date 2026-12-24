"""Who gets which email, within a budget (D06, D07, D122).

Every email costs the same, so without limits per email the best plan is simple: give each customer their better email,
rank them, and stop at the budget or at zero. With a limit on each email, that rule can miss the best plan, and a linear
program finds it. The program's corners are whole numbers, so nobody is ever sent half an email.

The scores are what is being added up here. They aren't dollars that anyone can count on (L13).

scores: one row per customer, with the men's email in column 0 and the women's in column 1.
decisions: one number per customer: NO_EMAIL, MENS or WOMENS.
"""

from __future__ import annotations

import numpy as np
from scipy import sparse
from scipy.optimize import linprog

from uplift_targeting.evaluate.policy_value import rank_order, uplift_policy

NO_EMAIL, MENS, WOMENS = 0, 1, 2


def _checked(scores) -> np.ndarray:
    scores = np.asarray(scores, dtype=float)
    if scores.ndim != 2 or scores.shape[1] != 2:
        raise ValueError("scores must have one row per customer and two columns: men's and women's")
    if not np.isfinite(scores).all():
        raise ValueError("every score must be a finite number")
    return scores


def total_score(scores, decisions) -> float:
    """The scores of the emails sent, added up."""
    scores, decisions = _checked(scores), np.asarray(decisions)
    sent = np.flatnonzero(decisions != NO_EMAIL)
    return float(scores[sent, decisions[sent] - 1].sum())


def best_email(scores) -> tuple[np.ndarray, np.ndarray]:
    """Each customer's better email and its score. A tie goes to the men's (ADR 0005 §3)."""
    scores = _checked(scores)
    return np.where(scores[:, 0] >= scores[:, 1], MENS, WOMENS), scores.max(axis=1)


def rank_policy(scores, budget: float, folds=None) -> np.ndarray:
    """The best plan when only the budget limits it: a share of the customers, inside each fold if folds are given."""
    email, score = best_email(scores)
    return np.where(uplift_policy(score, budget, folds), email, NO_EMAIL)


def solve(scores, emails: int, limits: tuple[int, int] | None = None) -> np.ndarray:
    """The best plan with at most `emails` emails in all, and at most limits[0] men's and limits[1] women's.

    When customers have equal scores, there can be several best plans, and which one comes back can depend on the
    machine. Only the total is certain, so a plan with limits is never valued on outcomes (D122).
    """
    scores = _checked(scores)
    decisions = np.full(len(scores), NO_EMAIL)
    customer, column = np.nonzero(scores > 0)  # the emails worth considering, one variable each
    if customer.size == 0:
        return decisions
    ones, variables = np.ones(customer.size), np.arange(customer.size)
    rows = [
        sparse.csr_matrix((ones, (customer, variables)), shape=(len(scores), customer.size)),  # one email each
        sparse.csr_matrix(ones),
    ]
    bounds = [np.ones(len(scores)), [emails]]
    if limits is not None:
        rows += [sparse.csr_matrix((column == email).astype(float)) for email in (0, 1)]
        bounds.append(limits)
    result = linprog(
        -scores[customer, column],
        A_ub=sparse.vstack(rows, format="csr"),
        b_ub=np.concatenate(bounds),
        bounds=(0, 1),
        method="highs-ds",  # the simplex method, which stops at a corner
    )
    if result.status != 0:
        raise RuntimeError(f"the solver found no plan: {result.message}")
    chosen = result.x.round()
    if np.abs(result.x - chosen).max() > 1e-6:
        raise RuntimeError("the solver's plan isn't in whole emails")
    sent = chosen == 1
    decisions[customer[sent]] = column[sent] + 1
    return decisions


def greedy_with_limits(scores, emails: int, limits: tuple[int, int]) -> np.ndarray:
    """The simple rule, for comparison: go down the ranking, and give each customer the best email still available."""
    scores = _checked(scores)
    decisions = np.full(len(scores), NO_EMAIL)
    left, sent = list(limits), 0
    for i in rank_order(scores.max(axis=1)):
        if sent == emails:
            break
        for column in (0, 1) if scores[i, 0] >= scores[i, 1] else (1, 0):
            if scores[i, column] > 0 and left[column]:
                decisions[i] = column + 1
                left[column] -= 1
                sent += 1
                break
    return decisions
