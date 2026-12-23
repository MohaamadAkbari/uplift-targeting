# P02 Uplift Targeting — Pull request 6 final review (Phase 5)

*22 December 2026. Manager. Reviewed: pull request #6, `feature/phase5-models` at `f7b134b`, from a fresh clone with a
clean install. 29 files changed; no conflicts with `main`. The owner confirms that CI is green. The same assistant wrote
and reviewed this code, so the evidence below is tests, planted faults and rebuilt files, not a second opinion. Next
decision: D104.*

## Verdict

**Approved to merge.** Phase 5 closes with the merge. **Nothing has been judged:** this pull request says which learners
were chosen, not whether targeting with them pays.

| Phase 5 is done when | Result |
| --- | --- |
| All seven learners pass the direction, repeat and leak tests, written first | Met |
| The shuffled-data numbers match, and the timing was committed before the official run | Met on Intel and on the owner's Mac. 79 seconds against a limit of 288 (D98) |
| All 25 logs pass the leak guard, and `configs/scores.yaml` holds five hashes | Met. The files were rechecked against the hashes, and all 25 choices were recomputed |
| No file combines an outer uplift score with an outcome | Met. The only policy built from the scores says who is emailed, not what it is worth |
| `reports/experiments.md` makes no claim about profit or performance | Met, and a test enforces it |
| README and L11 done, ADR 0003 unchanged, CI green on Python 3.10 and 3.13 | Met; the owner confirms CI |
| Criteo is reported, or its removal is logged | Cut by the owner (D101) |

**Also checked:**

- The baselines, the preliminary check and all five fold hashes rebuild byte-identical with the new libraries.
- The owner's Mac and an Intel machine build the same experiments report, byte for byte.
- The model code hasn't changed since the commit of the official run, `74e84b4`.
- 94 faults were planted across the phase. The first round missed five, and tests were added until all were caught.

## What Phase 5 found

- **No learner stands out.** Over 25 folds the rule chose the S-learner 14 times, class transformation 5, the transformed
  outcome 4 and the T-learner 2. The chosen candidate had the highest average only once. The features carry little signal
  (L9).
- **Seed 0's policy emails 28.8% of customers,** so the verdict can't be "PASS by abstention" (D52).
- **A score above zero is weak evidence** (L11).

## Findings for pull request 7

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| X1 | Medium | **The 0% discount sensitivity needs uplift scores that don't exist yet.** Gate 4 refits seed 0's chosen learners on profit without the discount (D43). Those scores aren't in `configs/scores.yaml`, and no log covers them | The judge fits them itself, from the choices in seed 0's logs, and checks them with the leak guard (D103) |
| X2 | Medium | **Gate 5 needs the response model for seeds 1–4,** which exists for seed 0 only | The judge fits it for every seed and checks its logs (D87) |
| X3 | Medium | **The scores exist on one computer.** Losing `outputs/` would mean a new official run | The owner keeps a backup, and changes no library on the Mac until the judge has run |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D102 | **Pull request 6 is accepted; Phase 5 closes when it is merged.** Carried to pull request 7: D71, D85, D87, D94 and D103 | Accepted |
| D103 | **The judge fits the 0% discount scores itself,** for seed 0 only: each fold's chosen candidate, refitted on profit without the discount, with its own logs, checked before any value is computed. No reselection (D43) | Accepted. Set before any uplift score has been valued |

## Next

Pull request 7, Phase 6: the judging run (4 hours). It starts with a brief. **The rule stays the same until
`make judge`:** no uplift score meets an outcome.
