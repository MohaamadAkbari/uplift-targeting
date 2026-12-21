# P02 Uplift Targeting — Pull request 4 manager review (Phases 2–3)

*21 December 2026. Manager. Reviewed: pull request #4, `feature/phase2-data` at `74521f8`, from a fresh clone with a
clean install. `make check` passes (157 unit tests), `make folds` matches all five SHA-256 values, and test coverage is
96%. ADR 0003 is unchanged. I also attacked the code with cases its tests don't cover. I couldn't read GitHub's CI page;
the owner confirms it. Next decision: D72.*

## Verdict

**Not ready to merge: one High finding, and it is my mistake, not the engineer's.** The engineering is strong, and the
data is fine. The randomisation gate I specified has a hole. Fix R1–R4, finish the documents, and this merges without
another full review.

**What is good:** the features can't leak, the folds rebuild exactly, the report shows no outcome by feature, and the
engineer found and tested `preflight`, which had no tests.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| R1 | **High** | **The gate misses faults that aren't straight-line shifts.** The F-tests compare averages. I swapped 500 customers with extreme `recency` against 500 with middling `recency`, so the averages stayed equal. On the real features, the gate passed (p = 0.54). The AUC was 0.525, against a maximum of 0.511 in 200 shuffles. The report would have said "outside that range" under the title "the randomisation holds". In 6 of 6 simulated campaigns, the gate passed the same kind of fault | **The shuffles become the fourth test** (D69). The real data passes it: AUC 0.501, p = 0.37 |
| R2 | Medium | **A perfectly separated feature is reported as a difference of 0.000.** `standardised_differences` returns 0 when a column doesn't vary inside either group. If every emailed customer were new and nobody else were, the table would show 0.000 for `newbie`. The F-test still catches it, so the verdict is safe, but the table would be wrong | Return 0 only if the two means are equal; otherwise infinity, which trips the 0.1 limit |
| R3 | Low | **`check_contract` misses two cases:** a missing column gives a bare `KeyError`, and an infinite `history` passes | Name missing columns in a `ContractError`; require finite `history` and `spend` |
| R4 | Low | **The fold check claims more than it does.** Its message and its test say it catches changed data. It catches a changed arm, conversion or row order. I doubled every customer's spend and it passed | Reword the message and the test's description now. R6 closes the gap |
| R5 | Medium, for PR 5 | **The leak guard accepts empty logs.** A log that records no rows for any role passes, so a bug that forgets to log would look honest | PR 5: refuse an empty role, and require `refit` to be exactly the fold's training rows (the emailed ones for the response model) (D70) |
| R6 | Medium, for PR 7 | **`preflight` doesn't check the data file.** It takes a data frame on trust (see R4) | PR 7: the judge loads the file itself through `verify()` (D15) and passes that frame on. Do it with review 02c's F3 (D71) |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D68 | **The spend profile pools all arms** (the engineer's choice). The cap's effect by arm would hint at the capped result that ADR 0004 keeps inside `make judge` | Accepted |
| D69 | **The randomisation gate has a fourth test: the AUC's permutation p-value must be ≥ 0.01** (amends D60). p = (1 + shuffles with an AUC at least as high) / (1 + shuffles), from the 200 shuffles already run. With no shuffles, the gate doesn't pass. Men's vs women's email gets the same test in pull request 8, where that comparison is first used | Accepted. Set after I saw that the data passes; the reason is R1's planted fault |
| D70 | **Pull request 5 tightens the leak guard:** no empty role, and `refit` must be exactly the allowed training rows | Accepted |
| D71 | **Pull request 7's judge loads and verifies the data file itself,** and builds its paths from the repository root | Accepted |

## Instructions: owner (5 minutes)

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
gh pr checks 4            # both Python versions should be green
git add docs/03a_manager_review_pr4.md docs/decision_log.md
git commit -m "Pull request 4 manager review (D68-D71)"
git push
gh pr view 4 --comments   # is your ADR 0004 approval there?
```

If the approval is missing and you agree with ADR 0004:

```bash
gh pr comment 4 --body "Owner: ADR 0004 approved as written."
```

## Instructions: engineer

### Part 1: fix the code (one commit)

1. **R1.** Add the permutation p-value to `Propensity` and to `Randomisation.problems`. In the report, move the AUC row
   into the gate table, say **four** tests, and give its p-value. Keep the 0.55 and 0.1 limits.
   - *CI tests:* the pass rule on hand-made shuffles (AUC inside, AUC above all of them, no shuffles at all).
   - *CI test:* R1's fault on the 64,000-row synthetic campaign leaves the three older tests at p ≥ 0.01. This records
     why the fourth exists.
   - *Slow test:* the same fault on 12,000 rows (300 swaps, 100 shuffles) fails the new test, and the clean campaign
     passes it. It took me about a minute.
   - The existing planted-fault tests run without shuffles. Give them hand-made shuffles so each still fails only its
     own test.
2. **R2, R3, R4,** each with a test that fails before the fix.
3. Run `make eda` again. Only the gate section and the wording around it may change; every number already in the report
   stays the same. Update "all three" in `data/README.md`.

### Part 2: finish the documents (one commit)

1. `docs/limitations.md`: reword L3 (rare, not heavy-tailed: spend stops at $499, and the top 1% of buyers hold 4.5%
   of it). Add L8: no customer ID, so copied rows can't be told from two alike customers.
2. `docs/decisions/0004-capped-spend-sensitivity.md`: change the Status to Accepted, with the date, once the owner's
   approval is on the pull request. **Never do this to ADR 0003.**
3. `README.md`: Phases 2 and 3 to ✅; the status line and badge; one finding (the random split holds up); `make eda` and
   `make folds` under Getting started; the project structure (`configs/`, `docs/`, `reports/`).
4. `.github/workflows/ci.yml`: `actions/checkout@v7` and `actions/setup-python@v7` (D65).

D68–D71 are already in the decision log.

### Then

Run `make check` and `python -m pytest -m slow`, push, and wait for green CI on both Python versions. Mark the pull
request ready with `gh pr ready 4`, and ask me for a merge check. I'll check R1–R4 and Part 2 only.

## Pull request 4 merges when

- [ ] R1's fault fails the gate, and the real data passes all four tests
- [ ] R2–R4 are fixed, each with a test
- [ ] The owner has approved ADR 0004 on the pull request, and its Status says so
- [ ] README, limitations and the two version bumps are done
- [ ] CI is green on Python 3.10 and 3.13

After the merge, Dependabot's #1 should close by itself. If it doesn't, close it (D65). Then comes pull request 5, the
baselines, starting with D70.
