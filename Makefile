PY ?= python

.DEFAULT_GOAL := help
.PHONY: help install install-uplift hooks lint format test coverage check clean data preliminary eda folds baselines uplift uplift-verify experiments

help:  ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

install:  ## Install the package and dev tools, without EconML (editable)
	$(PY) -m pip install -e ".[dev]"

install-uplift:  ## Install the package, dev tools and EconML, the same as CI (D89)
	$(PY) -m pip install -e ".[dev,uplift]"

hooks:  ## Install the git pre-commit hooks
	$(PY) -m pre_commit install

lint:  ## Static checks and formatting check (what CI runs)
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

format:  ## Fix lint issues and format the code
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

test:  ## Unit tests (no data needed)
	$(PY) -m pytest -m "not slow"

coverage:  ## Unit tests with a coverage report
	$(PY) -m pytest -m "not slow" --cov --cov-report=term-missing

check: lint test  ## Everything CI checks

data:  ## Download Hillstrom into data/raw and verify its SHA-256 (D15)
	$(PY) -m uplift_targeting.data.hillstrom

preliminary: data  ## Phase 0 preliminary check -> reports/preliminary_check.md
	$(PY) scripts/preliminary_check.py

eda: data  ## Phase 2 data checks -> reports/data_checks.md (a few minutes)
	$(PY) scripts/data_checks.py

folds: data  ## Outer folds for seeds 0-4 -> outputs/, checked against configs/folds.yaml (D64)
	$(PY) -m uplift_targeting.data.folds

baselines: data  ## Phase 4 baselines -> reports/baselines.md (about 2 minutes)
	$(PY) scripts/baselines.py

uplift: data  ## The official uplift scoring run -> outputs/scores/, configs/scores.yaml (once; D94, D99)
	$(PY) scripts/uplift.py

uplift-verify: data  ## Rebuild seed 0 and compare it with configs/scores.yaml
	$(PY) scripts/uplift.py --verify

experiments:  ## Phase 5 choices -> reports/experiments.md (needs the official run in outputs/)
	$(PY) scripts/experiments.py

clean:  ## Remove caches and build outputs
	rm -rf build dist .pytest_cache .ruff_cache .coverage htmlcov
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
