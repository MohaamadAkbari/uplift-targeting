"""The final model: one fixed learner, saved as text, and refused if anything about it has changed (D133, D136)."""

from dataclasses import replace

import numpy as np
import pytest
import yaml
from conftest import commit, git, make_buying_campaign

from uplift_targeting.config import customer_profit, load_economics
from uplift_targeting.data.hillstrom import SHA256
from uplift_targeting.features.build import build_features
from uplift_targeting.models.uplift import fit_learner
from uplift_targeting.serve import final_model
from uplift_targeting.serve.final_model import (
    MANIFEST,
    MODEL,
    FinalModelError,
    fit_final,
    load_final_model,
    make_final_model,
    save_final_model,
)

ECON = load_economics()


@pytest.fixture(scope="module")
def df():
    return make_buying_campaign(8_000)  # row G4 needs 800 customers per leaf, so a small campaign gives no trees


@pytest.fixture(scope="module")
def learner(df):
    return fit_final(df, ECON)


@pytest.fixture
def saved(tmp_path, learner):
    save_final_model(learner, ECON, tmp_path / MODEL, tmp_path / MANIFEST, commit="abc")
    return tmp_path


def load(root, econ=ECON):
    return load_final_model(root / MODEL, root / MANIFEST, econ)


def edit_manifest(root, **changes):
    record = yaml.safe_load((root / MANIFEST).read_text())
    (root / MANIFEST).write_text(yaml.safe_dump({**record, **changes}))


def test_it_is_the_fixed_learner_on_every_customer(df, learner):
    X, profit = build_features(df), customer_profit(df["spend"], df["emailed"], ECON)
    expected = fit_learner("S", "G4", X, profit, df["conversion"], df["emailed"], np.arange(len(df)), 0)
    assert np.array_equal(learner.predict(X), expected.predict(X))
    assert np.array_equal(learner.rows, np.arange(len(df)))


def test_a_reloaded_model_gives_identical_scores(df, learner, saved):
    X = build_features(df)
    scores = load(saved).predict(X)
    assert np.unique(scores).size > 10  # not a constant, which would match anything
    assert np.array_equal(scores, learner.predict(X))


def test_the_manifest_says_what_made_the_model(saved):
    record = yaml.safe_load((saved / MANIFEST).read_text())
    assert (record["learner"], record["grid_row"], record["seed"]) == ("S", "G4", 0)
    assert record["commit"] == "abc"
    assert record["data_sha256"] == SHA256
    assert record["economics"] == {
        "currency": "USD",
        "margin_rate": 0.30,
        "discount_rate": 0.10,
        "cost_per_contact": 0.10,
    }
    assert {"python", "lightgbm", "numpy", "pandas"} <= set(record["versions"])
    assert record["columns"][-1] == "emailed"


def test_one_changed_byte_is_refused(saved):
    content = bytearray((saved / MODEL).read_bytes())
    content[len(content) // 2] ^= 1
    (saved / MODEL).write_bytes(content)
    with pytest.raises(FinalModelError, match="SHA-256"):
        load(saved)


def test_reordered_columns_are_refused(df, saved):
    X = build_features(df)
    with pytest.raises(ValueError, match="columns"):
        load(saved).predict(X[X.columns[::-1]])


def test_a_manifest_with_other_columns_is_refused(saved):
    columns = yaml.safe_load((saved / MANIFEST).read_text())["columns"]
    edit_manifest(saved, columns=[columns[1], columns[0], *columns[2:]])
    with pytest.raises(FinalModelError, match="columns"):
        load(saved)


@pytest.mark.parametrize("change", [{"margin_rate": 0.31}, {"discount_rate": 0.0}, {"cost_per_contact": 0.2}])
def test_changed_economics_are_refused(saved, change):
    with pytest.raises(FinalModelError, match=next(iter(change))):
        load(saved, replace(ECON, **change))


def test_the_budget_is_not_part_of_the_model(saved):
    load(saved, replace(ECON, budget_share=0.2))


@pytest.mark.parametrize("missing", [MODEL, MANIFEST])
def test_a_missing_file_says_what_to_do(saved, missing):
    (saved / missing).unlink()
    with pytest.raises(FinalModelError, match="make final-model"):
        load(saved)


# --- make final-model -------------------------------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(final_model, "check_package", lambda root: None)
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "economics.yaml").write_text("x: 1\n")
    (tmp_path / ".gitignore").write_text("/models/\n")
    git(tmp_path, "init", "-q")
    for key, value in {"user.email": "t@example.com", "user.name": "T", "commit.gpgsign": "false"}.items():
        git(tmp_path, "config", key, value)
    commit(tmp_path, "start")
    return tmp_path


def test_make_final_model_records_the_commit(repo, df):
    make_final_model(repo, load_data=lambda root: df)
    assert yaml.safe_load((repo / MANIFEST).read_text())["commit"] == git(repo, "rev-parse", "HEAD")
    load(repo)


def test_it_rebuilds_a_missing_model_without_touching_the_manifest(repo, df):
    make_final_model(repo, load_data=lambda root: df)
    commit(repo, "the model")
    manifest, model = (repo / MANIFEST).read_bytes(), (repo / MODEL).read_bytes()
    (repo / MODEL).unlink()
    make_final_model(repo, load_data=lambda root: df)
    assert (repo / MANIFEST).read_bytes() == manifest
    assert (repo / MODEL).read_bytes() == model


def test_a_different_rebuild_is_refused_and_changes_nothing(repo, df):
    make_final_model(repo, load_data=lambda root: df)
    commit(repo, "the model")
    manifest, model = (repo / MANIFEST).read_bytes(), (repo / MODEL).read_bytes()
    with pytest.raises(FinalModelError, match="recorded"):
        make_final_model(repo, load_data=lambda root: df.assign(spend=df["spend"] * 2))
    assert (repo / MANIFEST).read_bytes() == manifest
    assert (repo / MODEL).read_bytes() == model


def test_uncommitted_changes_are_refused(repo, df):
    (repo / "configs" / "economics.yaml").write_text("x: 2\n")
    with pytest.raises(RuntimeError):
        make_final_model(repo, load_data=lambda root: df)
    assert not (repo / MODEL).exists()
