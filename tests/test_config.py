import numpy as np
import pytest
import yaml

from uplift_targeting.config import DEFAULT_PATH, Economics, customer_profit, email_value, load_economics, unset_keys

# The committed economics (D03-D11). Tests below use these exact values.
VALID = {
    "currency": "USD",
    "margin_rate": 0.30,
    "discount_rate": 0.10,
    "discount_sensitivity": [0.0, 0.10],
    "cost_per_contact": 0.10,
    "budget_share": 0.30,
    "budget_sensitivity": [0.10, 0.20, 0.30, 0.50],
    "control_share": 0.10,
    "objective": "profit",
}
BASKET = 116.36  # a buyer's average basket on Hillstrom (D16, reports/preliminary_check.md)


def write(tmp_path, values):
    path = tmp_path / "economics.yaml"
    path.write_text(yaml.safe_dump(values))
    return path


@pytest.fixture
def econ():
    return load_economics()


def test_committed_config_is_the_agreed_economics():
    assert yaml.safe_load(DEFAULT_PATH.read_text()) == VALID


# The value of one email to each customer type, as priced in the Phase 0 brief: (spend if emailed, spend if not).
FOUR_TYPES = {
    "persuadable": (BASKET, 0.0, 23.17),
    "sure thing": (BASKET, BASKET, -11.74),
    "lost cause": (0.0, 0.0, -0.10),
    "do-not-disturb": (0.0, BASKET, -35.01),
}


@pytest.mark.parametrize("name", FOUR_TYPES)
def test_four_customer_types_to_the_cent(econ, name):
    emailed, not_emailed, expected = FOUR_TYPES[name]
    assert round(email_value(emailed, not_emailed, econ), 2) == expected


def test_profit_without_and_with_email(econ):
    assert customer_profit(100.0, False, econ) == pytest.approx(30.0)
    assert customer_profit(100.0, True, econ) == pytest.approx(19.9)
    assert customer_profit(0.0, True, econ) == pytest.approx(-0.10)


def test_profit_is_vectorised(econ):
    out = customer_profit(np.array([0.0, 100.0, 100.0]), np.array([1, 0, 1]), econ)
    np.testing.assert_allclose(out, [-0.10, 30.0, 19.9])


def test_no_discount_sensitivity(econ):
    # D04: without the discount a sure thing costs only the email
    assert round(email_value(BASKET, BASKET, econ.with_discount(0.0)), 2) == -0.10


def test_unset_values_are_refused(tmp_path):
    path = write(tmp_path, {**VALID, "budget_share": None})
    assert unset_keys(yaml.safe_load(path.read_text())) == ["budget_share"]
    with pytest.raises(ValueError, match="budget_share"):
        load_economics(path)


@pytest.mark.parametrize(
    "key, value",
    [
        ("discount_rate", 0.30),  # a discount as large as the margin
        ("discount_sensitivity", [0.0, 0.35]),
        ("margin_rate", 0.0),
        ("cost_per_contact", -0.01),
        ("budget_share", 0.0),
        ("budget_sensitivity", [0.1, 1.5]),
        ("control_share", 1.0),
        ("objective", "spend"),
    ],
)
def test_inconsistent_values_are_refused(tmp_path, key, value):
    with pytest.raises(ValueError):
        load_economics(write(tmp_path, {**VALID, key: value}))


def test_economics_is_immutable(econ):
    with pytest.raises(AttributeError):
        econ.margin_rate = 0.5  # type: ignore[misc]
    assert isinstance(econ, Economics)
