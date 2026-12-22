"""The baselines report (Phase 4): the checks run before any value, and the numbers and words follow the protocol."""

from pathlib import Path

import numpy as np
import pytest

from uplift_targeting.config import customer_profit, load_economics
from uplift_targeting.data.folds import outer_folds
from uplift_targeting.evaluate import baselines
from uplift_targeting.evaluate.baselines import (
    budgets,
    build_report,
    evaluate,
    headline,
    per_email_rows,
    reading,
    run_checked,
    versus_nothing,
)
from uplift_targeting.evaluate.bootstrap import Interval
from uplift_targeting.evaluate.judge_guard import FreezeError, LeakError
from uplift_targeting.evaluate.policy_value import budget_count
from uplift_targeting.evaluate.preliminary import fmt
from uplift_targeting.models.response import CrossFit, cross_fit

ROOT = Path(__file__).resolve().parents[1]
ECON = load_economics()


@pytest.fixture(scope="module")
def df():
    from conftest import make_campaign

    return make_campaign(3_000)


@pytest.fixture(scope="module")
def folds(df):
    return outer_folds(df, 0)


@pytest.fixture(scope="module")
def run(df, folds):
    return cross_fit(df, folds, 0, ECON)


@pytest.fixture(scope="module")
def results(df, folds, run):
    return evaluate(df, folds, run, ECON)


# --- the checks come first --------------------------------------------------------------------------------------


@pytest.fixture
def steps(monkeypatch, run):
    """Record the order of the steps. The recorded folds belong to the real file, so that check is only recorded."""
    order = []

    def recorded(name, real):
        def step(*args, **kwargs):
            order.append(name)
            return real(*args, **kwargs)

        return step

    monkeypatch.setattr(baselines, "check_freeze", recorded("freeze", baselines.check_freeze))
    monkeypatch.setattr(baselines, "check_folds", recorded("folds", lambda *_: None))
    monkeypatch.setattr(baselines, "cross_fit", recorded("fit", lambda *_: run))
    monkeypatch.setattr(baselines, "check_no_leak", recorded("leak", baselines.check_no_leak))
    monkeypatch.setattr(baselines, "paired_bootstrap", recorded("value", baselines.paired_bootstrap))
    return order


def test_every_check_passes_before_any_value_is_computed(df, steps, tmp_path):
    run_checked(df, ECON, ROOT, tmp_path)
    assert steps[:4] == ["freeze", "folds", "fit", "leak"]
    assert set(steps[4:]) == {"value"}


def test_a_leak_stops_the_run_before_any_value(df, folds, run, steps, tmp_path, monkeypatch):
    held = int(np.flatnonzero((folds == 0) & df["emailed"].to_numpy())[0])
    log = {**run.logs[0], "indices": {**run.logs[0]["indices"], "refit": [*run.logs[0]["indices"]["refit"], held]}}
    leaky = CrossFit(run.response, run.spend, run.mu, run.model_id, [log, *run.logs[1:]])
    monkeypatch.setattr(baselines, "cross_fit", lambda *_: leaky)
    with pytest.raises(LeakError, match="held-out"):
        run_checked(df, ECON, ROOT, tmp_path)
    assert "value" not in steps


def test_scores_from_another_folds_model_stop_the_run(df, run, steps, tmp_path, monkeypatch):
    shifted = CrossFit(run.response, run.spend, run.mu, np.roll(run.model_id, 1), run.logs)
    monkeypatch.setattr(baselines, "cross_fit", lambda *_: shifted)
    with pytest.raises(LeakError, match="came from"):
        run_checked(df, ECON, ROOT, tmp_path)
    assert "value" not in steps


def test_a_changed_protocol_stops_the_run_before_any_fit(df, steps, tmp_path):
    (tmp_path / "docs/decisions").mkdir(parents=True)
    (tmp_path / "configs").mkdir()
    (tmp_path / baselines.ADR).write_text((ROOT / baselines.ADR).read_text() + "\n")
    (tmp_path / baselines.FREEZE).write_text((ROOT / baselines.FREEZE).read_text())
    with pytest.raises(FreezeError):
        run_checked(df, ECON, tmp_path, tmp_path)
    assert steps == ["freeze"]


# --- the values -------------------------------------------------------------------------------------------------


def test_the_budgets_are_the_owners(results):
    assert budgets(ECON) == (0.1, 0.2, 0.3, 0.5)
    assert set(results) == {(o, e) for o in ("profit", "profit_no_discount", "conversion") for e in ("AIPW", "IPW")}


def test_random_targeting_is_the_budgets_share_of_emailing_everyone(results):
    for result in results.values():
        for b in budgets(ECON):
            expected = b * result.values["everyone"].estimate
            assert result.values[f"random {b:.0%}"].estimate == pytest.approx(expected, abs=1e-12)


def test_ipw_for_everyone_is_the_difference_in_means(df, results):
    t = df["emailed"].to_numpy()
    for outcome, y in {
        "profit": customer_profit(df["spend"], t, ECON),
        "profit_no_discount": customer_profit(df["spend"], t, ECON.with_discount(0.0)),
        "conversion": df["conversion"].to_numpy(),
    }.items():
        found = results[(outcome, "IPW")].values["everyone"].estimate
        assert found == pytest.approx(y[t].mean() - y[~t].mean(), abs=1e-12)


def test_each_ranking_is_valued_on_the_top_of_each_fold_with_its_own_outcome_models(df, folds):
    """Worked out again with a plain sort, on made-up scores: no ties, a different scale in every fold (so ranking all
    customers together would differ), and different outcome models for every outcome."""
    rng = np.random.default_rng(0)
    n, t = len(df), df["emailed"].to_numpy()
    made_up = CrossFit(
        response=rng.random(n) + folds,
        spend=rng.random(n) - folds,
        mu={name: (rng.normal(size=n), rng.normal(size=n)) for name in ("profit", "profit_no_discount", "conversion")},
        model_id=np.empty(n),
        logs=[],
    )
    results = evaluate(df, folds, made_up, ECON)
    e = t.mean()
    ys = {
        "profit": customer_profit(df["spend"], t, ECON),
        "profit_no_discount": customer_profit(df["spend"], t, ECON.with_discount(0.0)),
        "conversion": df["conversion"].to_numpy(),
    }
    for outcome, y in ys.items():
        mu0, mu1 = made_up.mu[outcome]
        gammas = {
            "AIPW": mu1 - mu0 + np.where(t, (y - mu1) / e, -(y - mu0) / (1 - e)),
            "IPW": np.where(t, y / e, -y / (1 - e)),
        }
        for estimator, gamma in gammas.items():
            result = results[(outcome, estimator)]
            assert result.spread == pytest.approx(gamma.std(), abs=1e-12)
            for kind, scores in {"response": made_up.response, "expected spend": made_up.spend}.items():
                total = 0.0
                for k in range(5):
                    rows = np.flatnonzero(folds == k)
                    top = rows[np.argsort(scores[rows])[::-1][: budget_count(0.3, rows.size)]]
                    total += gamma[top].sum()
                assert result.values[f"{kind} 30%"].estimate == pytest.approx(total / n, abs=1e-12)


def test_differences_are_the_response_model_minus_the_baseline(results):
    result = results[("profit", "AIPW")]
    for b in budgets(ECON):
        for other in (f"random {b:.0%}", "everyone"):
            expected = result.values[f"response {b:.0%}"].estimate - result.values[other].estimate
            assert result.differences[(f"response {b:.0%}", other)].estimate == pytest.approx(expected, abs=1e-12)


def test_the_share_emailed_is_the_budget(results):
    shares = results[("profit", "AIPW")].share_emailed
    assert shares["everyone"] == 1
    for b in budgets(ECON):
        for kind in ("response", "expected spend", "random"):
            assert shares[f"{kind} {b:.0%}"] == pytest.approx(b, abs=1e-9)


# --- the words (D80) --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("interval", "difference", "alone"),
    [
        (Interval(0.03, 0.01, 0.05), "better", "earns money"),
        (Interval(-0.03, -0.05, -0.01), "worse", "loses money"),
        (Interval(-0.03, -0.07, 0.01), "no evidence of a difference", "no evidence that it earns or loses money"),
        (Interval(0.03, 0.0, 0.05), "no evidence of a difference", "no evidence that it earns or loses money"),
    ],
)
def test_strong_words_need_an_interval_that_excludes_zero(interval, difference, alone):
    assert reading(interval) == difference
    assert versus_nothing(interval) == alone


def test_the_headline_gives_the_main_result_with_its_interval():
    value, difference = Interval(-0.0313, -0.0762, 0.01), Interval(-0.0167, -0.0495, 0.0145)
    assert headline(value, difference, 0.3) == (
        "**At the 30% budget, the response model's incremental profit is -0.031 [-0.076, +0.010] USD per customer: "
        "no evidence that it earns or loses money. Against random targeting at the same budget: "
        "-0.017 [-0.050, +0.015], no evidence of a difference.**"
    )


# --- the report -------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def report(results, run):
    return build_report(results, run.logs, (ROOT / "reports/preliminary_check.md").read_text(), ECON)


def test_the_first_line_is_the_headline(report, results):
    result = results[("profit", "AIPW")]
    first = next(line for line in report.splitlines()[1:] if line)
    assert first == headline(result.values["response 30%"], result.differences[("response 30%", "random 30%")], 0.3)


def test_the_report_shows_the_values_it_was_given(report, results):
    profit, conversion = results[("profit", "AIPW")], results[("conversion", "AIPW")]
    iv = profit.values["response 50%"]
    assert f"| Response model | 50% | {iv.estimate:+.3f} [{iv.low:+.3f}, {iv.high:+.3f}] |" in report
    iv = conversion.values["everyone"]
    points = f"{100 * iv.estimate:+.2f} [{100 * iv.low:+.2f}, {100 * iv.high:+.2f}]"
    assert f"| Email everyone | 100% | {points} |" in report
    assert "nan" not in report


def test_the_differences_stand_in_the_right_columns(report, results):
    result = results[("profit", "AIPW")]
    random, everyone = (result.differences[("response 10%", other)] for other in ("random 10%", "everyone"))
    assert fmt(random) != fmt(everyone)
    assert f"| 10% | {fmt(random)} | {reading(random)} | {fmt(everyone)} | {reading(everyone)} |" in report


@pytest.mark.parametrize("estimator", ["AIPW", "IPW"])
def test_each_estimator_shows_its_own_numbers(report, results, estimator):
    result = results[("profit", estimator)]
    cells = " | ".join(fmt(result.values[name]) for name in ("response 30%", "random 30%", "everyone"))
    assert f"| {estimator} | {cells} | {result.spread:.3f} |" in report


def test_the_conversion_table_explains_why_fewer_emails_win_fewer_customers(report):
    section = report.split("## Conversions")[1].split("\n## ")[0]
    assert "The fair test of the ranking is random targeting at the same budget." in section
    assert report.count("The fair test of the ranking") == 1


def test_the_report_shows_how_each_fold_chose(report, run):
    for k, log in enumerate(run.logs):
        chosen, constant = np.mean(log["inner_scores"][log["choice"]]), np.mean(log["constant_scores"])
        assert f"| {k} | {log['choice']} | {log['best']} | {chosen:.5f} | {constant:.5f} |" in report


def test_each_emails_numbers_are_quoted_from_the_preliminary_check(report):
    quoted = per_email_rows((ROOT / "reports/preliminary_check.md").read_text())
    assert [row.split(" | ")[0] for row in quoted] == ["| Mens E-Mail", "| Womens E-Mail"]
    assert quoted[0].endswith("| -0.011 [-0.079, +0.054] | +0.131 [+0.049, +0.216] |")
    assert all(row in report for row in quoted)
    with pytest.raises(ValueError, match="preliminary"):
        per_email_rows("# Another report\n")


def test_the_report_is_the_same_every_time(df, folds, run, report):
    again = evaluate(df, folds, run, ECON)
    assert build_report(again, run.logs, (ROOT / "reports/preliminary_check.md").read_text(), ECON) == report


# --- the real file ----------------------------------------------------------------------------------------------


@pytest.mark.slow
def test_the_real_file_reproduces_the_managers_dry_run(tmp_path):
    """The table in docs/04_manager_brief_phase4.md, step 5. The first check on ARM is the owner's Mac."""
    from uplift_targeting.data.hillstrom import DEFAULT_DIR, FILENAME, load, verify

    results, logs = run_checked(load(verify(DEFAULT_DIR / FILENAME)), ECON, ROOT, tmp_path)
    assert [log["choice"] for log in logs] == ["G1"] * 5
    losses = [np.mean(log["inner_scores"]["G1"]) for log in logs]
    assert losses == pytest.approx([0.05899, 0.05911, 0.05915, 0.05870, 0.05883], abs=2e-5)
    constants = [np.mean(log["constant_scores"]) for log in logs]
    assert constants == pytest.approx([0.05913, 0.05926, 0.05913, 0.05900, 0.05900], abs=2e-5)

    def interval(outcome, estimator, name, scale=1):
        result = results[(outcome, estimator)]
        found = result.differences[name] if isinstance(name, tuple) else result.values[name]
        return [scale * found.estimate, scale * found.low, scale * found.high]

    for args, expected in {
        ("profit", "AIPW", "response 30%"): [-0.0313, -0.0762, 0.0100],
        ("profit", "AIPW", "random 30%"): [-0.0146, -0.0319, 0.0013],
        ("profit", "AIPW", "expected spend 30%"): [-0.0309, -0.0719, 0.0054],
        ("profit", "AIPW", "everyone"): [-0.0486, -0.1062, 0.0045],
        ("profit", "AIPW", ("response 30%", "random 30%")): [-0.0167, -0.0495, 0.0145],
        ("profit", "AIPW", ("response 30%", "everyone")): [0.0174, -0.0169, 0.0543],
        ("profit_no_discount", "AIPW", "response 30%"): [0.0215, -0.0279, 0.0694],
        ("conversion", "AIPW", "response 30%", 100): [0.1837, 0.0822, 0.2804],
    }.items():
        assert interval(*args) == pytest.approx(expected, abs=5e-4), args
    for budget, expected in {"10%": -0.0053, "20%": -0.0031, "50%": -0.0302}.items():
        assert interval("profit", "AIPW", f"response {budget}")[0] == pytest.approx(expected, abs=5e-4)
    assert interval("profit", "IPW", "everyone")[0] == pytest.approx(-0.0459, abs=5e-4)
    assert results[("profit", "AIPW")].spread == pytest.approx(7.270, abs=1e-3)
    assert results[("profit", "IPW")].spread == pytest.approx(7.263, abs=1e-3)
