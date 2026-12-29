# Working on this project

## Set up

```bash
python -m venv .venv && source .venv/bin/activate
brew install libomp   # macOS only: LightGBM needs it
make install-uplift   # the package, dev tools and EconML, editable
make hooks     # pre-commit: ruff, formatting, whitespace, large-file and secret checks on every commit
make check     # lint + tests, the same as CI (make test WORKERS=0 runs the tests one by one)
```

EconML is needed from Phase 5 on, by the causal forest and its tests. It keeps scikit-learn below 1.10. Its version is
pinned in `pyproject.toml` (D89): change it only with a new decision. `make install` leaves it out.

## Workflow

- **One branch per phase step**, named `feature/phaseN-short-name` (for example `feature/phase2-randomisation-check`).
  `main` always passes CI.
- **Open a pull request** into `main` and fill in the template. Merge only when CI is green and the phase's review
  notes are written.
- **Commit messages:** an imperative summary under 72 characters ("Add Qini curve with bootstrap bands"), then a
  blank line and the why, if it isn't obvious.

## Rules that keep the results honest

- **No data in git.** `data/` is ignored; the pre-commit hook refuses files over 1 MB. Record each dataset's source,
  version and checksum in [`data/README.md`](data/README.md).
- **No numbers without a decision.** Economic values live in [`configs/economics.yaml`](configs/economics.yaml) and
  every choice that shapes results goes in the [decision log](docs/decision_log.md). Larger ones get an ADR in
  [`docs/decisions/`](docs/decisions/), starting from the template.
- **Fixed seeds and locked splits.** Every split and model takes an explicit `random_state`; the test split is
  scored once, at the end.
- **Tests run without the data.** Unit tests use small synthetic frames. Anything that needs the real data is marked
  `@pytest.mark.slow` and is skipped in CI.
- **Notebooks explore; `src/` decides.** Logic that a result depends on moves from a notebook into the package, with
  a test. Notebooks are numbered (`01_eda.ipynb`, `02_…`) and committed executed.
