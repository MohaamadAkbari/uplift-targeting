# P02 Uplift Targeting — Review before the judging run (pull request 7)

*23 December 2026. Manager. Reviewed: `feature/phase6-evaluation` at `bbe10fb`, the rehearsal the owner ran on the Mac,
and the official files on the Mac. The same assistant wrote the brief, this code and this review, so the evidence below is
tests, planted faults and comparisons, not a second opinion. **No real uplift score has met a real outcome.** Next
decision: D115.*

## Verdict

**GO. `make judge` may run once, on the owner's Mac, with the code of `bbe10fb`** (D113).

| Condition (D105–D107) | Result |
| --- | --- |
| The rehearsal matches the brief on the Mac | Met: all 72 numbers |
| CI is green on Python 3.10 and 3.13 | Met (owner's output) |
| Every check refuses its planted fault | Met: 52 faults planted. 5 survived at first; tests now catch them |
| The set-up gives the known numbers again | Met on Intel, with the real files: the baselines report rebuilt byte for byte, then the run was stopped before any uplift score was valued |
| The Mac is ready | Met: clean tree at `bbe10fb`, same as GitHub; library versions, score files and ADR 0003 as recorded; no earlier judging run |

## What I checked beyond the brief's table

- **Mac against Intel:** all 1,920 numbers in the two rehearsal files agree to 14 decimal places.
- **Against separate code:** 240 numbers from my throwaway judge agree within rounding. They include seeds 2 and 3, and the
  comparisons with random targeting and emailing everyone, which the brief didn't list.

**Checked by tests only:** the calibration table, uplift@k, conversions at the other budgets, and the wording. None of them
decides the verdict.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| Z1 | Low | **The baselines check hasn't run on the Mac with this code.** If it failed inside `make judge`, nothing would be valued, but the attempt would be on record | Run `make baselines` first; it takes a few minutes and uses no uplift score |
| Z2 | Low | **A file edited in the repository during the run makes the judge refuse to save** | Touch nothing until it says "Done" |
| Z3 | Note | The unit tests take 6 to 8 minutes in CI, about twice as long as before | Accepted: these checks protect a run that can't be repeated |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D113 | **The manager's go (D105): `make judge` may run once,** on a commit whose code is that of `bbe10fb`. Only documents may differ | Accepted |
| D114 | **Whatever the judge says is committed before it is discussed.** If it stops with an error, nothing is edited or deleted, and the owner sends the message | Accepted |

## Instructions: owner

About 15 minutes, with the Mac plugged in. Run the blocks in order. **If any line fails, stop there and send me the output.**

**1. Commit this review, and make the backup if you haven't yet**

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
git add docs/06a_manager_prerun_review.md docs/decision_log.md
git commit -m "Review before the judging run: go (D113, D114)"
git push
ls ~/Documents/uplift-outputs-*.tgz || tar czf ~/Documents/uplift-outputs-2026-12-23.tgz outputs
```

**2. Check that nothing has moved.** The last line must say "ready".

```bash
make baselines
git diff --quiet bbe10fb -- src scripts configs reports Makefile pyproject.toml && test -z "$(git status --porcelain)" && echo ready
```

**3. The judging run, once.** It prints no result. Wait for "Done".

```bash
caffeinate -i make judge
```

**4. Build the report and commit it straight away, before discussing it**

```bash
make evaluation
git add reports/evaluation.json reports/evaluation.md reports/figures
git commit -m "Phase 6 step 5: the judging run"
git push
head -1 reports/evaluation.md
```

Then send me that first line. **Pass or fail, nothing is retuned.** Next come my review of the result and step 6: the model
card, limitations and README.
