# P02 Uplift Targeting — Pull request 10 review (Phase 9)

*29 December 2026. Manager. Reviewed: `feature/phase9-monitoring` at `76f559d`, from a fresh clone. The same assistant wrote and
reviewed this work, so the evidence below is a rebuild, separate code and attempts to break it, not a second opinion. I couldn't
open GitHub's pages, so CI and the comments on the pull request are for the owner to confirm. Next decision: D160.*

## Verdict

**Not yet. The numbers are right, but two serious sending mistakes still read "No alerts".** One small round of fixes (about 30
minutes), then it can be merged without another full review. The scenarios are not run again.

| Phase 9 is done when | Result |
| --- | --- |
| The owner approved D145 and D146 | **Owner to confirm** |
| CI under 8 minutes and green on Python 3.10 and 3.13 | **Owner to confirm.** After step 1 it was 3 min 49 s and 6 min 52 s; the tests have grown by about 150 since |
| The rehearsal matches on the owner's Mac | Met: the scenarios start only if it does |
| The four scenarios ran once, and the report shows every reading | Met: one attempt, at `9425884` |
| A broken experiment stops the lift from being shown | Met |
| The runbook has a page for every alert; README, model card and L16 | Met, with V1 and V3 to add |

**Also checked:**

- **I rebuilt the official run** on Linux with Python 3.13. All 32 readings are identical to the Mac's.
- **Separate code** read the raw results files and worked out every lift and profit again. The largest difference is 10⁻¹⁶.
- **Exact probabilities** instead of random draws give the rehearsal's rows: 47.2%, 1.6%, 97.9% and 36.2%. The fifth, 2.2%, comes
  from new draws.
- All 1,069 tests pass from the clean clone. No earlier report, setting or model code changed, and no customer data is in the repo.

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| V1 | **High** | **A failed or mixed-up send reads "No alerts".** I read a campaign where nobody on the list got an email: "Experiment: ok", no alert. I also saved one campaign's results under another's name: about half the list had the wrong email, and still no alert. D154 only counts these. The lift alert can't help before campaign 4 | A `send` alert (D156) |
| V2 | Medium | **Correcting an old campaign leaves later readings out of date.** After I corrected campaign 3, the saved reading of campaign 5 still showed +17.1 points; read again, it was +12.5. Nothing says so | The command names the campaigns to read again (D157) |
| V3 | Medium | **"About 2% false alarms" is for 8 campaigns.** With a campaign every week, a healthy email raises at least one false alarm in about 9% of half-years and 19% of years | State it in the runbook and L16 (D158) |
| V4 | Low | **A results file with two `spend` columns is accepted,** and the second is ignored | Refuse a repeated column |
| V5 | Low | A damaged `history.json` stops the command with a technical message | Say what to do: restore the file, or read the campaigns again, oldest first |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D155 | **Pull request 10 is accepted once V1–V5 are fixed,** the owner has confirmed the two open rows, and CI is green. No second review, unless a fix changes a saved number | Accepted |
| D156 | **A `send` alert:** more than 5% of the list got no email, or more than 5% got the other one. The lift is still shown, because the comparison stays fair (changes D154) | **Proposed, owner confirms** |
| D157 | **After a correction, the command names every later campaign whose reading is out of date.** It doesn't rewrite them by itself (D150) | Accepted |
| D158 | **The false-alarm rate is always quoted with its number of campaigns:** 2% in 8, 9% in 26, 19% in 52. The window stays at 4 (D146) | Accepted |
| D159 | **The scenarios are not run again.** The new alert was added after they ran, and the report says so. In all 32 readings every email was sent as planned, so none of them changes | Accepted |

**Why 5% in D156:** some emails always bounce, so any limit near zero would alert every time. It is a judgement, not a measurement. A
real sender would set it from its own bounce rate.

## Instructions: owner (5 minutes)

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
git add docs/09a_manager_review_pr10.md docs/decision_log.md
git commit -m "Phase 9 review (D155-D159)"
git push
gh pr comment 10 --body "Owner: D145 (invented outcomes), D146 (4-campaign lift alert) and D156 (send alert above 5%) approved."
gh pr checks 10
```

Posting the comment is your approval, so change the wording if you disagree. Send the times of the two `test` jobs, then tell the
engineer: **"Be the engineer. Fix V1 to V5 in docs/09a."**

## Instructions: engineer (30 minutes, one commit, tests first)

1. **V1:** `send_limit: 0.05` in `configs/monitoring.yaml`, and a `send` alert in `monitor/run.py`. Add it to the runbook, before
   the lift alert. *Tests:* a whole failed send alerts at campaign 1; another campaign's results alert; 5% exactly doesn't.
2. **V2:** `make monitor … CORRECTED=…` ends with "Read these again, in this order: …". *Test:* exactly the later campaigns.
3. **V3:** the three rates in the runbook and L16.
4. **V4 and V5:** refuse a repeated column; a clear message for a damaged history.
5. **The report** gets one fixed sentence for D159. `reports/monitoring.json` must not change by a single byte: its SHA-256 is
   `deb22a0e…`.
6. If a `test` job takes over 8 minutes, speed up `test_policy_run.py` and `test_per_email.py` in the same commit.

**Stop and ask me if** a fix changes any number in `reports/monitoring.md`.

## Carried to Phase 10

- **The control group limits everything.** 1,808 comparison customers, and not the 17,304 emailed ones, set how much a campaign can
  show. Phase 10 checks whether 10% is right (D11).
- **How long a halved effect stays hidden.** It is missed more often than not after 8 campaigns. The power calculation should say
  how many it takes.

## Next

Merge, then pull request 11: Phase 10 and the `v1.0.0` release (4 hours). It starts with a brief.
