PY ?= python
# Test processes, one per core. To debug: make test WORKERS=0 runs the tests one by one
WORKERS ?= logical

.DEFAULT_GOAL := help
.PHONY: help install install-uplift hooks lint format test coverage check clean data preliminary eda folds baselines uplift uplift-verify experiments judge judge-rehearsal evaluation policy policy-rehearsal policy-report final-model campaign campaign-rehearsal monitor monitor-reference monitor-rehearsal monitor-scenarios monitor-report test-design reproduce api image image-smoke

help:  ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

install:  ## Install the package, dev tools and the API, without EconML (editable)
	$(PY) -m pip install -e ".[dev,serve]"

install-uplift:  ## Install the package, dev tools, the API and EconML, the same as CI (D89)
	$(PY) -m pip install -e ".[dev,uplift,serve]"

hooks:  ## Install the git pre-commit hooks
	$(PY) -m pre_commit install

lint:  ## Static checks and formatting check (what CI runs)
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

format:  ## Fix lint issues and format the code
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

test:  ## Unit tests, in parallel (no data needed)
	OMP_NUM_THREADS=1 $(PY) -m pytest -m "not slow" -n $(WORKERS) --dist worksteal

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

judge-rehearsal: data  ## Rehearse the judging run on shuffled outcomes and invented scores -> outputs/rehearsal/ (D106)
	$(PY) scripts/judge_rehearsal.py

judge: data  ## The judging run -> reports/evaluation.json. ONCE, and only after the manager's written go (D105)
	$(PY) scripts/judge.py

evaluation:  ## The report and charts from the judge's saved numbers -> reports/evaluation.md
	$(PY) scripts/evaluation.py

policy-rehearsal: data  ## Rehearse the decision layer on shuffled outcomes and invented scores -> outputs/rehearsal/
	$(PY) scripts/policy_rehearsal.py

policy: data  ## The decision layer's run -> reports/decision_policy.json. ONCE (ADR 0005, D124)
	$(PY) scripts/policy.py

policy-report:  ## The report from the decision layer's saved numbers -> reports/decision_policy.md
	$(PY) scripts/policy_report.py

final-model: data  ## The production model -> models/, configs/final_model.yaml (after the rehearsal matches; D133)
	$(PY) scripts/final_model.py

campaign-rehearsal: data  ## Rehearse a campaign on shuffled outcomes -> outputs/rehearsal/campaign/
	$(PY) scripts/campaign_rehearsal.py

campaign: data  ## One campaign's targeting list -> outputs/campaigns/ID/ (make campaign ID=demo-001)
	@test -n "$(ID)" || { echo "Give the campaign an ID: make campaign ID=demo-001"; exit 1; }
	$(PY) scripts/campaign.py "$(ID)"

monitor:  ## Read a campaign after two weeks: make monitor ID=demo-001 (results in outputs/results/ID.csv)
	@test -n "$(ID)" || { echo "Give the campaign's ID: make monitor ID=demo-001"; exit 1; }
	$(PY) scripts/monitor.py "$(ID)" $(if $(RESULTS),--results "$(RESULTS)") $(if $(CUSTOMERS),--customers "$(CUSTOMERS)") $(if $(CORRECTED),--corrected "$(CORRECTED)")

monitor-reference: data  ## Check the drift reference, or write a new one -> configs/monitoring_reference.yaml (D148)
	$(PY) scripts/monitor_reference.py

monitor-rehearsal:  ## Rehearse the lift rules on invented counts, against the Phase 9 brief (seconds)
	$(PY) scripts/monitor_rehearsal.py

monitor-scenarios: data  ## Four invented stories -> reports/monitoring.json. ONCE, after the rehearsal matches (D151)
	$(PY) scripts/monitor_scenarios.py

monitor-report:  ## The report from the scenarios' saved numbers -> reports/monitoring.md
	$(PY) scripts/monitor_report.py

test-design: data  ## What the next campaign should test, and what it can show -> reports/test_design.md (seconds)
	$(PY) scripts/design.py

reproduce: data  ## Rebuild every result that can be rebuilt, and compare it with git (about 3 minutes; ALL=1 adds more)
	$(PY) scripts/reproduce.py $(if $(ALL),--all)

api:  ## The what-if API on http://127.0.0.1:8000 (Ctrl-C stops it)
	$(PY) -m uvicorn --factory uplift_targeting.serve.api:create_app --host 127.0.0.1 --port 8000

image:  ## Build the container for the API and the batch job (needs Docker)
	COMMIT=$$(git rev-parse HEAD) docker compose build

image-smoke:  ## Build the image and try it on invented customers, the same as CI (needs Docker, and port 8000 free)
	$(PY) tests/image_smoke.py

clean:  ## Remove caches and build outputs
	rm -rf build dist .pytest_cache .ruff_cache .coverage htmlcov
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
