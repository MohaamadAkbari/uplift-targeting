import pytest
import yaml

from uplift_targeting.config import DEFAULT_PATH, Economics, load_economics, unset_keys

VALID = {
    "currency": "CAD",
    "cost_per_contact": 0.5,
    "margin_per_conversion": 25.0,
    "budget_contacts": 10_000,
    "control_share": 0.05,
    "outcome": "conversion",
}


def write(tmp_path, values):
    path = tmp_path / "economics.yaml"
    path.write_text(yaml.safe_dump(values))
    return path


def test_committed_config_has_every_key():
    raw = yaml.safe_load(DEFAULT_PATH.read_text())
    assert set(raw) == set(Economics.__dataclass_fields__)


def test_unset_values_are_refused(tmp_path):
    path = write(tmp_path, {**VALID, "budget_contacts": None})
    assert unset_keys(yaml.safe_load(path.read_text())) == ["budget_contacts"]
    with pytest.raises(ValueError, match="budget_contacts"):
        load_economics(path)


def test_valid_config_loads_with_break_even(tmp_path):
    econ = load_economics(write(tmp_path, VALID))
    assert econ.break_even_uplift == pytest.approx(0.02)


@pytest.mark.parametrize(
    "key, value",
    [("control_share", 0.0), ("control_share", 1.0), ("margin_per_conversion", 0), ("outcome", "spend")],
)
def test_out_of_range_values_are_refused(tmp_path, key, value):
    with pytest.raises(ValueError):
        load_economics(write(tmp_path, {**VALID, key: value}))
