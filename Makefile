PY ?= python

.DEFAULT_GOAL := help
.PHONY: help install install-uplift hooks lint format test coverage check clean data preliminary

help:  ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

install:  ## Install the package and dev tools (editable)
	$(PY) -m pip install -e ".[dev]"

install-uplift:  ## Also install the uplift model libraries (scikit-uplift, LightGBM)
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

clean:  ## Remove caches and build outputs
	rm -rf build dist .pytest_cache .ruff_cache .coverage htmlcov
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
