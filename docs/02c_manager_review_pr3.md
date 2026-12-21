# P02 Uplift Targeting — Pull request 3 manager review (Phase 1 complete)

*21 December 2026. Manager. Reviewed: pull request #3, `feature/phase1-formulation` at `3c584c6`. The pushed files
are byte-identical to the ones the engineer tested. On a clean checkout of that commit, `make lint` passes and
**80 unit tests pass on Python 3.10** (CI's oldest version) and on 3.13. The slow real-data test passes with
`make data`. I could not read GitHub's CI page from here; the owner checks it below. Next decision: D56.*

## Verdict

**Approve, after one wording fix to ADR 0003 and the freeze commit.** Phase 1 delivers what the completion plan
asked for: a formulation, a protocol written before any model runs, and the code that will hold everyone to it.

- **`evaluate/policy_value.py`** builds every metric on one per-customer quantity, as the formulation said it
  would. Its tests are the right ones: a known answer recovered on simulated data (both estimators); AIPW
  beating IPW on variance when its outcome models are good; the oracle Qini area of exactly 1/6; a bootstrap
  that depends only on its seed (D18); and the Phase 0 numbers reproduced exactly on the real file
  (−$0.046, +$0.079 without the discount, +0.50 points).
- **`evaluate/judge_guard.py`** was written test-first (the tests failed before the guard existed). It refuses
  every leak, freeze and rerun case in ADR 0003 §10.
- I checked that the guard's "clean tree" rule won't misfire on the owner's Mac. `.venv/`, `__pycache__/` and
  `.DS_Store` are all ignored by git, so a normal working copy reads as clean.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| F1 | Low | **ADR 0003 §8 says "each arm is resampled on its own".** Hillstrom has three arms, but the code (correctly, under D35) resamples two groups: emailed and not emailed. Once frozen, the ADR and the code would disagree | Fixed in this review, before the freeze: §8 now says "each treatment group (emailed and not emailed)" (D57) |
| F2 | Low | **There is no command to record the freeze.** `record_freeze` exists, but nothing calls it | The owner runs the one-line command below as the last commit of this pull request (D58) |
| F3 | Low, for PR 7 | `check_not_already_judged` resolves the report's path from the current folder, not from the repository | When `make judge` is written (PR 7), pass paths built from the repository root |
| F4 | Low, for PR 4 | The leak guard trusts the fold file it is given. A wrong or edited fold file would pass | PR 4: the judge rebuilds the folds from the seed and refuses if they differ from the saved file |
| F5 | Note, for PR 5 | The response model is also fitted inside the training folds | PR 5 logs its rows under the same four roles (`inner_fit`, `selection`, `mu_fit`, `refit`) so the guard covers it too |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D56 | **Pull request 3 is accepted.** Phase 1 closes when it is merged with ADR 0003 frozen | Accepted |
| D57 | **The paired bootstrap resamples the two treatment groups (emailed, not emailed) separately**, matching D35 and the code. Phase 7's per-email analysis will resample the three arms | Accepted |
| D58 | **The freeze is recorded by `record_freeze` as the last commit of pull request 3**, after the owner approves the protocol on the pull request. It writes `configs/protocol_freeze.yaml` | Accepted |

## Instructions (owner)

### 1. Check CI and commit this review with the ADR fix

The review and the one-line ADR fix are already saved in your repo folder.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git checkout feature/phase1-formulation && git pull
gh pr checks 3            # both Python versions should be green
git add docs/02c_manager_review_pr3.md docs/decisions/0003-evaluation-protocol.md docs/decision_log.md
git commit -m "PR 3 manager review (D56-D58); ADR 0003 bootstrap wording"
```

### 2. Approve the protocol, then freeze it

Read `docs/decisions/0003-evaluation-protocol.md` once more. After the freeze, any change needs a new ADR that says
what had been seen before the change. Then:

```bash
gh pr comment 3 --body "Owner: ADR 0003 approved as written. Freezing it."

python -c "from uplift_targeting.evaluate.judge_guard import record_freeze; \
print(record_freeze('docs/decisions/0003-evaluation-protocol.md', 'configs/protocol_freeze.yaml'))"

python -c "from uplift_targeting.evaluate.judge_guard import check_freeze; \
print('frozen:', check_freeze('docs/decisions/0003-evaluation-protocol.md', 'configs/protocol_freeze.yaml'))"

git add configs/protocol_freeze.yaml
git commit -m "Freeze ADR 0003 (D58)"
git push
gh pr checks 3 --watch
```

The two printed hashes must match. If a pre-commit hook changes the ADR (it shouldn't), run the `record_freeze` line
again before committing.

### 3. Merge

```bash
gh pr merge 3 --merge --delete-branch
git checkout main && git pull
```

`--delete-branch` didn't remove the branch last time (G2). If `git ls-remote --heads origin` still lists
`feature/phase1-formulation`, run `git push origin --delete feature/phase1-formulation`.

## What comes next: PR 4 (Phases 2–3, about 4 hours)

As in the [completion plan](01c_manager_completion_plan.md):
- the randomisation check (a propensity model's AUC ≈ 0.5, with standardised differences below 0.1);
- the buyer-spend profile and the capped-spend definition;
- the data card;
- `features/build.py` (the seven features by name, and a test that `segment`, `visit`, `conversion` and `spend`
  can never reach the matrix);
- `data/folds.py` (ADR 0003 §2 and §3, saved with its seed, with the F4 check).

The engineer starts on `feature/phase2-data` from the new `main`.
