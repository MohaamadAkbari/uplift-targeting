# P02 Uplift Targeting — Phase 0 closing review

*19 December 2026. Manager. Reviewed: pull request #2 at `d25923f` (CI green on 3.10 and 3.13), the fix commit
against [the review](01a_manager_review_phase0.md), pull request #1 (Dependabot) and `main` at `acd2ca3`. Next
decision: D28.*

## Verdict

**The Phase 0 work is accepted. Only owner actions on GitHub remain,** and they close the phase. Every finding from the
review is fixed and checked. The pushed commit is the one that was tested (tree `1f6ae98`), and CI passed on it.
Dependabot ignored the rebase request, so pull request #1 is handled differently (D30).

## The review's findings, checked

| # | Finding | Fix | Checked |
| --- | --- | --- | --- |
| F1 | "Emailing everyone loses money" overstated the evidence | "Doesn't pay", with the pooled −$0.046 [−$0.108, +$0.009], in the README, problem brief, ADR 0001–0002, manager brief and D04 (D21) | ✅ No unqualified "loses money" remains; the women's email, which does lose money with confidence, is the only one described that way |
| F2 | No pooled *any email vs none* row | The uplift table leads with **Any email**, plus conversion uplift in points (D22) | ✅ Numbers match the review exactly; every other figure in the report is unchanged |
| F3 | A failed download left a `.part` file | Deleted on any failure, including network errors (D23) | ✅ Tested with a `file://` URL that doesn't exist |
| F4 | Pull request #1 failed CI from its stale base | Rebase requested (D24) | ⚠️ Dependabot didn't act in five hours; replaced by D30 |
| F5 | Not reproduced on the owner's Mac | Deleted, rebuilt and compared on macOS, Python 3.14 (D25) | ✅ Byte-identical |
| F6 | Outcomes already seen on all the data | L5 states the segment table informs no later choice (D26) | ✅ |
| F7 | `make data` failed on a fresh python.org Mac | System roots plus `certifi`'s (D27) | ✅ Tested, and a real download works through it here, behind a proxy with its own root |
| F8 | My D25 check could pass without a rebuild | The check deletes the report first (D25) | ✅ Used for every rebuild since |

Also checked: every relative link in the Markdown files resolves. No stale decision range or control-buyer count
remains, and the report rebuilds byte-identical from a fresh download on Python 3.10, 3.13 and 3.14.

## Still open, all owner actions

1. **Pull request #2 still has GitHub's default title ("Feature/phase0 problem") and the blank template as its
   description.** Set both before merging. The description becomes the merge record, so it should be the brief.
2. **D03–D09 are not confirmed on the pull request.** This is the one gate only the owner can pass. Read the problem
   brief and ADR 0001–0002 first. A change to any of them goes back to the engineer before the merge.
3. **Pull request #1:** Dependabot ignored "@dependabot rebase" (posted 03:31 UTC, no reply, branch unchanged). Its
   change, `actions/checkout` and `actions/setup-python` from v4/v5 to v7, is sound; both tags exist. Ask Dependabot to
   *recreate* the pull request after #2 is merged, which rebuilds it from the new `main`.

## Decisions

| ID | Decision |
| --- | --- |
| D28 | **Phase 0's engineering is accepted:** F1–F3 and F5–F8 are resolved as shown above, and CI is green on `d25923f` |
| D29 | **Pull request #2 is merged with a merge commit, titled "Phase 0: problem brief, economics, preliminary check", with `docs/01_problem_brief.md` as its description**, once the owner confirms D03–D09 on it |
| D30 | **Pull request #1 is recreated by Dependabot after #2 is merged, then merged once CI is green** (replaces D24's rebase, which Dependabot ignored). If Dependabot doesn't respond within a day, close #1; its monthly run (`.github/dependabot.yml`) opens a fresh one |
| D31 | **Phase 0 closes when #2 and #1 are merged.** The Phase 1 brief follows, starting with the cross-fitting protocol in ADR 0002, which is committed before any model is fitted |

## Instructions (owner)

This review and D28–D31 are already committed on `feature/phase0-problem` on your Mac. Push them:

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git push
gh pr checks 2 --watch
```

Then set the pull request's title and description, read the brief, confirm and merge:

```bash
gh pr edit 2 --title "Phase 0: problem brief, economics, preliminary check" --body-file docs/01_problem_brief.md

# Read docs/01_problem_brief.md and docs/decisions/0001-economics.md, 0002-success-target.md, then:
gh pr comment 2 --body "Owner: D03-D09 confirmed as written. OK to merge."
gh pr merge 2 --merge --delete-branch
git checkout main && git pull
```

Then pull request #1:

```bash
gh pr comment 1 --body "@dependabot recreate"
# when the new run is green:
gh pr checks 1 --watch && gh pr merge 1 --merge --delete-branch
git pull
```

If you want to change any of D03–D09 instead of confirming them, say which, and the engineer changes them on the
branch before the merge.
