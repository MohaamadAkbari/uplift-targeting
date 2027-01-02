# P02 Uplift Targeting — Closing review (pull request 11 and the whole project)

*1 January 2027. Manager. Reviewed: `feature/phase10-release` at `85312ed`, from a fresh clone. The same assistant wrote and reviewed
this work, so the evidence below is rebuilds, separate code and attempts to break it, not a second opinion. I couldn't open GitHub's
pages: the owner reports that CI was checked and that all 11 results reproduced. Next decision: D176.*

## Verdict

**Not yet: one fix to the text, then release.** I found no wrong number, and the project's FAIL stands. But the two pages that most people
will read leave out a fact that changes how the result sounds: **the 2008 emails carried no discount.** The fix takes about 30 minutes,
and no result changes.

| Phase 10 is done when | Result |
| --- | --- |
| Pull request 10 is merged, and the owner approved D162 and D163 | Met |
| `make test-design` matches, and the iteration plan follows from it | Met |
| `make reproduce` says "the same", on the owner's Mac and on Linux | Met. Linux: Python 3.10 and 3.13 |
| The write-up and README lead with the verdict, and a test traces every number | Met, with X1 to fix |
| CI is green in under 8 minutes | Met: 5 min 23 s and 4 min 27 s after step 4. The owner checked CI after step 5; its times weren't sent |
| The closing review, and `v1.0.0` tagged | This document. Tag after X1–X3 |

**Also checked:**

- **Separate code** gives the same answers as the test design: a useless discount is dropped 82% of the time with 9,600 in each group and
  77% with 8,640, one that doubles purchases is kept 69% of the time, and a live policy test needs 460,000 customers in each group.
- **Older libraries:** on Python 3.10, with NumPy 2.2 and scikit-learn 1.7, all 11 results still come out the same.
- **Run once means once:** each saved result was written in exactly one commit. The protocol still matches its frozen fingerprint.
- **Nothing private:** no data file, model or customer list is in the repository's history, and a search of the code found no password or key.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| X1 | **High** | **The README and the write-up say "emailing everyone doesn't pay", and never say that this depends on a discount we invented.** Without it, the same email earned +$0.079 per customer [+$0.007, +$0.144]. L1 promises that every headline result is shown with and without the discount (D04), and the model card's results leave it out too. The targeting verdict doesn't depend on it: uplift minus response is −$0.0016 [−$0.0400, +$0.0390] without the discount. The iteration plan quotes the $0.079 without its interval | D174 |
| X2 | Low | **The rule for the next campaign accepts impossible counts.** 300 buyers among 200 customers gives "not settled" with only a warning, and −5 buyers gives "drop the discount" | Refuse them with a clear message |
| X3 | Low | **D145, D146 and D156 still say "Proposed",** although pull request 10 is merged. I can't see the comments there | The owner confirms |

X1 is my miss as well: I approved a brief that asked for the verdict first and for traced numbers, and no test asks what is *missing*.

## The project against its plan

| Planned ([completion plan](01c_manager_completion_plan.md)) | Result |
| --- | --- |
| Formulation, frozen protocol, data checks, baselines | Done |
| Seven kinds of uplift model with nested selection, one judging run | Done. **FAIL** |
| Decision layer and budget simulator | Done, with SciPy instead of PuLP (D122) |
| Batch job, API, Docker, monitoring, runbook | Done, without Prefect (D132) |
| Power calculation, next campaign, write-up, release | Done after X1–X3 |
| The Criteo scale test | Cut (D101) |
| MLflow and a profit-weighted model | Dropped (D97) |
| An expected profit for each customer | Dropped, because the scores can't support it (D129) |

Every change from the plan has a decision and a reason.

**What the project shows:** how to ask a causal question, fix the rules first, report a failure as it is, and turn it into a better next
question. **What it doesn't show:** that uplift targeting works, or that it can't work. It is one campaign with 578 buyers.

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D173 | **Pull request 11 is accepted once X1–X3 are fixed** and CI is green in under 8 minutes. No second review, unless a saved result changes | Accepted |
| D174 | **The README, the write-up and the model card say that the 2008 emails had no discount, and give both results without it,** with intervals: emailing everyone, and uplift minus response. A test checks that they are there. The headline and the verdict don't change | Accepted |
| D175 | **`v1.0.0` is tagged on the merge commit,** and the release text is the changelog's entry. Phase 10 and the project close with it | Accepted |

## Instructions: engineer (30 minutes)

1. **X1 · README:** next to "Emailing everyone doesn't pay", say that this is with our assumed discount, that the real emails had none,
   and that without it the email earned +$0.079 [+$0.007, +$0.144]. Add the targeting result without the discount.
2. **X1 · Write-up:** the same, in the section that says why it matters. Use it to lead to "does the discount pay at all?". **Stay within
   two pages:** cut words, and don't shrink the type.
3. **X1 · Model card:** one line under the results. **Iteration plan:** add the interval to the $0.079.
4. **The test:** both results come from the reports, in all three documents. Remove one sentence, and the test must fail.
5. **X2:** `decide_discount` refuses negative counts, more buyers than customers, and empty groups.
6. **Record D173–D175** in the decision log, and the owner's answer on X3.

**Stop and ask if** a saved result, a setting or the verdict would change.

## Instructions: owner

1. **Answer X3:** do you accept D145 (simulated campaigns use invented purchases only), D146 (the lift alert reads the last 4 campaigns
   together) and D156 (an alert when more than 5% of the list got no email, or the wrong one)?
2. **After the fixes, and only with green CI,** merge and tag:

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
gh pr checks 11
gh pr merge 11 --merge
git checkout main && git pull
git tag -a v1.0.0 -m "v1.0.0: the targeting model failed its test"
git push origin v1.0.0
gh release create v1.0.0 --title "v1.0.0" --notes-file CHANGELOG.md
```
