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
- **Fixed seeds and one judging run.** Every split and model takes an explicit seed. There is no test split (L5): the official
  scores were judged once, and that result doesn't change.
- **Tests run without the data.** Unit tests use small synthetic frames. Anything that needs the real data is marked
  `@pytest.mark.slow` and is skipped in CI.

## Check the official scores

`make uplift-verify` rebuilds one of the five seeds and compares its hash with the recorded one. It refuses to run when the code has
changed since the official run, so it needs the code of that time, in a folder of its own:

```bash
git worktree add ../uplift-verify e0ca1f3 && cd ../uplift-verify
python -m venv .venv && source .venv/bin/activate
make install-uplift && make uplift-verify
```

The hash matches only on a Mac like the one of the official run. Seed 0 was rebuilt on Linux with the same library versions: 6 of the
64,000 scores differ, each in its last digit (2 × 10⁻¹⁶), so the check fails there. The chosen models are the same, and so is every
customer on the 30% list (D172).

Afterwards, go back to this folder and run `git worktree remove --force ../uplift-verify`.
