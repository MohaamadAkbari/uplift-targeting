# P02 Uplift Targeting — Pull request 9 final review (Phase 8)

*28 December 2026. Manager. Reviewed: `feature/phase8-deployment` at `e623bd9`, from a fresh clone, and the owner's runs on the
Mac. The same assistant wrote and reviewed this work, so the evidence below is tests, planted faults and separate code, not a
second opinion. Next decision: D143.*

## Verdict

**Approved to merge once CI is green on the last commit.** Phase 8 closes with the merge. The project's verdict is still FAIL, and
every list and every budget answer says so.

| Phase 8 is done when | Result |
| --- | --- |
| The owner approved D131 and D132; the rehearsal matches on the Mac | Met: all 8 rows |
| The list has no control customers, no money, and the warning on every row | Met |
| The Mac and the container give identical lists | Met: the same SHA-256, `e1d63c4c…` |
| The API answers the 24 measured points and refuses everything else | Met |
| `docker compose up` works from a fresh clone; CI builds the image | Met: 832 MB of files, against a limit of 1,000 |
| Deployment guide, README, model card and L15 | Met |
| CI green on Python 3.10 and 3.13 | Green on `e623bd9`, with the `image` job. Owner confirms the last commit |

**Also checked:**

- I rebuilt the `demo-001` list with separate code, from the model file and the brief's rules. All 17,304 customers, their order
  and their emails are the same.
- The model comes out byte for byte the same on the Mac and on Linux with an Intel processor.
- 60 faults were planted in the new code and the container's files. The unit tests caught 59. The last one, a missing system library, can
  only show in a real image, which CI builds and runs.
- No earlier report, record, setting or model code changed. No list, model or customer data is in the repo.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| Y1 | Medium | **Two problems showed only on the owner's Mac:** a file that only its owner could read stopped the container, and Docker's own size figure was a third too high | Fixed. The image opens its files' permissions, and the test counts the files itself (D141) |
| Y2 | Medium | **CI now takes about 15 minutes,** the limit set in review 07a. Phase 8 isn't the cause: its tests take about 10 seconds. The older tests take 10 to 14 minutes, depending on GitHub's machine | Pull request 10 runs them in parallel, first (D142) |
| Y3 | Low | **1,808 control customers would have been emailed, against about 1,896 expected.** Chance gives a gap this large about 2% of the time. The rule was checked with separate code | The control group stays (D140) |
| Y4 | Low | The base image is pinned, so it gets no security updates by itself | Dependabot watches it from pull request 10 (D142) |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D139 | **Pull request 9 is accepted; Phase 8 closes when it is merged,** once CI is green | Accepted |
| D140 | **The control group is never redrawn,** even when a count looks unlucky | Accepted |
| D141 | **The image's size is the files inside it,** at most 1,000 MB, whatever Docker reports | Accepted |
| D142 | **Pull request 10 starts by running CI's tests in parallel** and adding the base image to Dependabot. The target is under 8 minutes | Accepted |

## Carried to Phase 9

- **Simulated campaigns can't use the production model** (D133, L15). The brief will say which scores they use.
- **The fair comparison is with `would_email`,** about 1,800 customers a campaign. The smallest effect that one campaign can detect
  must be worked out again (D38).

## Next

Pull request 10, Phase 9: monitoring (2 hours). It starts with a brief.
