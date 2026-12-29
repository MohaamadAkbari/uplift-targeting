"""PSI against the training customers (D148)."""

import json

import numpy as np
import pandas as pd
import pytest
from conftest import make_campaign

from uplift_targeting.features.build import FEATURES
from uplift_targeting.monitor.drift import (
    ALERT,
    LOOK,
    OK,
    REFERENCE,
    TOO_FEW,
    DriftError,
    build_reference,
    load_reference,
    psi,
    read_drift,
)
from uplift_targeting.monitor.rules import load_rules
from uplift_targeting.serve.final_model import MANIFEST

RULES = load_rules()
THEN = make_campaign(5_000)[list(FEATURES)]
SCORES = np.random.default_rng(0).normal(size=5_000)
GROUPS = build_reference(THEN, SCORES)


def test_the_same_customers_have_no_drift():
    found = read_drift(THEN, SCORES, GROUPS, RULES)
    assert found.status == OK
    assert set(found.psi) == {*FEATURES, "score"} and set(found.psi.values()) == {0.0}


def test_psi_by_hand():
    expected = (0.5 - 0.8) * np.log(0.5 / 0.8) + (0.5 - 0.2) * np.log(0.5 / 0.2)
    assert psi([0.8, 0.2], [0.5, 0.5], 0.0001) == pytest.approx(expected)


def test_an_empty_group_counts_as_a_small_share_and_not_as_infinity():
    assert psi([0.5, 0.5], [1.0, 0.0], 0.0001) == pytest.approx(0.5 * np.log(2) + (0.0001 - 0.5) * np.log(0.0001 / 0.5))


@pytest.mark.parametrize(("moved", "status"), [(0.05, OK), (0.20, LOOK), (0.40, ALERT)])
def test_the_limits(moved, status):
    """Move a share of the customers from old to new. The share of new ones starts at one half."""
    now = THEN.assign(newbie=(np.arange(5_000) < 5_000 * (THEN["newbie"].mean() + moved)).astype(int))
    found = read_drift(now, SCORES, GROUPS, RULES)
    assert found.statuses["newbie"] == status == found.status
    assert found.statuses["channel"] == OK


def test_scores_can_drift_alone():
    found = read_drift(THEN, SCORES + 1, GROUPS, RULES)
    assert found.statuses["score"] == ALERT and set(found.statuses.values()) == {OK, ALERT}


@pytest.mark.parametrize(("n", "status"), [(999, TOO_FEW), (1_000, OK)])
def test_a_small_campaign_gets_no_verdict(n, status):
    assert read_drift(THEN[:n], SCORES[:n], GROUPS, RULES).status == status


@pytest.mark.parametrize("n", [500, 5_000])
def test_a_category_that_training_never_saw_is_refused_at_any_size(n):
    now = THEN[:n].assign(channel=["App", *THEN["channel"][1:n]])
    with pytest.raises(DriftError, match="channel.*App"):
        read_drift(now, SCORES[:n], GROUPS, RULES)


def test_a_value_beyond_the_training_range_belongs_to_the_last_group():
    now = THEN.assign(history=1e9)
    assert read_drift(now, SCORES, GROUPS, RULES).statuses["history"] == ALERT


def test_the_groups_by_hand():
    """Repeated cut points are kept once, and a customer on a cut point belongs to the group below it."""
    history = np.repeat([1.0, 2.0, 3.0], [510, 310, 180])
    group = build_reference(THEN[:1_000].assign(history=history), SCORES[:1_000])["history"]
    assert group == {"cuts": [1.0, 2.0, 3.0], "shares": [0.51, 0.31, 0.18, 0.0]}


def test_the_committed_reference_holds_shares_and_no_customer():
    reference = load_reference()
    assert set(reference) == {"customers", "data_sha256", "model_sha256", "groups"}
    assert reference["customers"] == 64_000
    assert set(reference["groups"]) == {*FEATURES, "score"}
    for group in reference["groups"].values():
        assert set(group) in ({"cuts", "shares"}, {"levels", "shares"})
        assert len(group["shares"]) <= 10 and sum(group["shares"]) == pytest.approx(1)
    assert len(json.dumps(reference)) < 5_000


def test_the_committed_reference_belongs_to_the_recorded_model():
    import yaml

    record = yaml.safe_load((REFERENCE.parents[1] / MANIFEST).read_text())
    assert load_reference()["model_sha256"] == record["model_sha256"]
    assert load_reference()["data_sha256"] == record["data_sha256"]


def test_psi_of_a_missing_number_is_refused():
    with pytest.raises(DriftError, match="finite"):
        read_drift(THEN, np.where(np.arange(5_000) == 3, np.nan, SCORES), GROUPS, RULES)


def test_pandas_order_doesnt_matter():
    order = np.random.default_rng(1).permutation(5_000)
    found = read_drift(THEN.iloc[order], pd.Series(SCORES[order]), GROUPS, RULES)
    assert max(found.psi.values()) == 0
