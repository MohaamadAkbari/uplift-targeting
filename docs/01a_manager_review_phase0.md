# P02 Uplift Targeting — Phase 0 manager review

*18 December 2026. Manager. Reviewed: pull request #2 (`feature/phase0-problem` at `0c5e375`, CI green on 3.10 and
3.13), the problem brief, ADR 0001–0002, `docs/limitations.md`, `reports/preliminary_check.md`, the code and tests
behind it, and pull request #1 (Dependabot). Numbers were re-run on the Hillstrom file. Next decision: D20.*

## Verdict

**Good work, not ready to merge yet.** The engineering is solid. The economics are in code and tested to the cent,
the report rebuilds byte-identical from a fresh download on both Python versions, and the engineer caught and logged
three real problems (D17–D19). But our headline finding says more than the data shows (F1), and it is my wording from
the manager brief, copied into four documents. Fix F1–F3 on the same branch (about an hour); then the owner confirms
D03–D09 and merges.

## Checked against the brief's "done when" list

| Item | Status |
| --- | --- |
| Economics in `configs/economics.yaml`; four types to the cent, tested | ✅ |
| `make data && make preliminary` rebuild the report and match the brief | ✅ (one correction, 36 → 37, logged as D17) |
| `docs/01_problem_brief.md`, seven headings | ✅ (761 words: over one page, accepted) |
| ADR 0001, ADR 0002, `docs/limitations.md` | ✅ |
| README roadmap, CI green on the pull request | ✅ |
| Owner confirms D03–D09 on the pull request; merged | ❌ not yet: no comment; the PR title and description are GitHub's defaults |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| F1 | **High** | **"Emailing everyone loses money" overstates the evidence.** Only the women's email loses money with confidence (−$0.080 [−$0.143, −$0.021]). The men's email is −$0.011 [−$0.079, +$0.054], and *any email vs none*, the main comparison under D02, is **−$0.046 [−$0.108, +$0.009]**. Both intervals include zero. The email clearly changes behaviour: conversions rise by **+0.50 points [+0.35, +0.64]**. The honest claim is that *emailing everyone doesn't pay*: no evidence that it earns money, a likely loss, and a certain loss for the women's email. The phrase is in the manager brief (my error), the problem brief §3, ADR 0001, ADR 0002 and the README | Reword in all five, with the pooled numbers (D21) |
| F2 | Medium | **The report has no pooled row.** D02 makes *any email vs none* the main analysis, but the report only shows each email separately | Add a pooled row to the uplift table: profit with and without the discount, and conversion uplift (D22) |
| F3 | Low | **A failed download leaves a `.part` file in `data/raw/`.** D19 says a file that fails is deleted. That holds for a bad checksum, but not for a network error, which is the likelier failure | Delete the partial file on any failure; add a test (D23) |
| F4 | Low | **Pull request #1 (Dependabot) fails CI, but not because of its change.** It was branched from `5a93c43`, the commit missing the `models` package. Its change (checkout and setup-python to v7) is fine | Ask Dependabot to rebase; merge after Phase 0 (D24) |
| F5 | Low | **Reproduced on Linux only.** The owner's Mac runs Python 3.14, which CI doesn't cover | Owner runs the report on the Mac and records the result (D25) |
| F7 | Medium | **`make data` fails on the owner's Mac** with `CERTIFICATE_VERIFY_FAILED`. Python from python.org on macOS ships without trusted root certificates, so `urllib` can't verify GitHub. Any reader with that setup hits the same wall | Owner: run Python's `Install Certificates.command` once. Engineer: give the download an SSL context that adds the `certifi` roots to the system's, so it works on a fresh Mac without that step (D27) |
| F8 | Medium | **My D25 check was wrong.** `git diff --exit-code reports/` also passes when the report was never rebuilt, and that is exactly what happened: `make data` failed, and the check still printed "identical" | The check deletes the report first, so it can only pass after a real rebuild (D25 restated) |
| F6 | Note | **We have already looked at outcomes on all the data** (the segment table). With no untouched test set, that is a forking-paths risk: segments seen now could steer later choices | Add to L5: the segment table informs no feature, model or protocol choice; Phase 1 commits the protocol before any model runs |

What the engineer did well, worth keeping as the standard: every number comes from a script, not a notebook. A
clean-checkout test caught a broken download on 3.10 that a working-folder test would have missed. And a corrected
manager number was logged openly, not silently fixed.

## Decisions

| ID | Decision |
| --- | --- |
| D20 | **Phase 0 is accepted once F1–F3 are fixed and the owner confirms D03–D09** on pull request #2 |
| D21 | **The headline finding is reworded:** "Emailing everyone doesn't pay under the chosen economics. The email lifts conversions by +0.50 points [+0.35, +0.64], but profit from emailing everyone is −$0.046 per customer [−$0.108, +$0.009]: no evidence of a gain, and a certain loss for the women's email (−$0.080 [−$0.143, −$0.021]). Without the discount, emailing everyone earns +$0.079 [+$0.007, +$0.144]." |
| D22 | **`reports/preliminary_check.md` gains a pooled *any email vs none* row** (profit under both discounts; conversion uplift) |
| D23 | **`make data` deletes the partial file on any failure**, network errors included; a unit test covers it |
| D24 | **Pull request #1 is rebased by Dependabot and merged after Phase 0**, once its CI is green |
| D25 | **The owner reproduces the report on the Mac** (Python 3.14): the committed report is deleted, rebuilt from a fresh download, and compared. The result, identical or not, goes in the decision log. (First attempt, 18 Dec: download failed, F7; its "identical" was a false pass, F8.) **Result, 18 Dec 22:34: after `Install Certificates.command`, the report was deleted, rebuilt from a fresh download (SHA-256 verified) and is byte-identical on macOS, Python 3.14. Passed.** |
| D26 | **L5 gains F6:** the segment table is descriptive only and informs no later choice |
| D27 | **The download uses an SSL context with the system's roots plus `certifi`'s** (`certifi` becomes a dependency). Adding to the defaults, rather than replacing them, keeps working behind proxies that install their own root certificate |

## Instructions

### Engineer: fix F1–F3 on `feature/phase0-problem`

1. **F2 first**, because F1 uses its numbers: add the pooled row to `build_report` and a test for it, run
   `make preliminary`, and check that the pooled profit reads −0.046 [−0.108, +0.009] and +0.079 [+0.007, +0.144]
   without the discount.
2. **F1:** replace "loses money" with D21's wording in the README findings, the problem brief §3 and §5, ADR 0001
   (Consequences) and ADR 0002 (the fixed-lift alternative). In the manager brief, correct finding 1 and mark it
   "corrected in review, D21". Numbers come from the report, not from this review.
3. **F3:** wrap the download so the `.part` file is removed on any exception; test it with a `file://` URL that
   doesn't exist.
4. **F7:** build the download's SSL context with `ssl.create_default_context()`, then
   `load_verify_locations(certifi.where())`; add `certifi` to the dependencies and log D27.
5. **F6:** one sentence added to L5 in `docs/limitations.md`.
6. Log D20–D27 in the decision log, run `make check`, and commit this review with the fixes. Then push.

### Owner

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting

# F4: ask Dependabot to rebase pull request #1 onto the fixed main
gh pr comment 1 --body "@dependabot rebase"

# F7: give the python.org install its root certificates (once per Python version)
open "/Applications/Python 3.14/Install Certificates.command"

# F5/F8: delete the report, rebuild it from a fresh download, compare with the committed one
rm -f reports/preliminary_check.md data/raw/*.part
make data && make preliminary && git diff --exit-code reports/ && echo "IDENTICAL: rebuilt and matching"
```

Only the final line, printed after a real rebuild, counts. Afterwards `git status` must show a clean `reports/`
folder; if the rebuild failed, `git restore reports/` puts the committed copy back.

Tell the engineer the result for D25. Once the engineer has pushed the fixes and CI is green:

```bash
# Give the pull request a real title and the brief as its description
gh pr edit 2 --title "Phase 0: problem brief, economics, preliminary check" --body-file docs/01_problem_brief.md

# Read docs/01_problem_brief.md and ADR 0001-0002, then confirm (or change) D03-D09
gh pr comment 2 --body "Owner: D03-D09 confirmed as written. OK to merge."

gh pr merge 2 --merge --delete-branch
git checkout main && git pull
```

Then merge Dependabot's #1 once its rebased CI is green: `gh pr merge 1 --merge --delete-branch`.

## Phase 0 closes when

- [ ] F1–F3 and F7 fixed, D20–D27 logged, CI green on pull request #2
- [x] The report is deleted, rebuilt and identical on the owner's Mac (D25: passed 18 Dec, Python 3.14)
- [ ] The owner has confirmed D03–D09 on #2, with its title and description set; #2 merged
- [ ] #1 rebased and merged

After that, I write the Phase 1 brief. Phase 1 commits the cross-fitting protocol (ADR 0002's five points) before
any model is fitted.
