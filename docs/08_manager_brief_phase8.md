# P02 Uplift Targeting — Phase 8 brief (pull request 9)

*24 December 2026. Manager. Reviewed: `main` at `93f1552` (the merge of pull request #8), the completion plan and the code
Phase 8 builds on. I built a throwaway version of the model, the batch job and the API to test the brief. **It ran only on
shuffled outcomes.** That code isn't in the repo. I couldn't build a Docker image or read CI from here. Next decision: D139.*

## Verdict

**Phase 7 is closed, and Phase 8 can start now.** This phase makes the system runnable by someone else: one command writes a
campaign's targeting list, and a small API answers "what if the budget changes?".

**It is still a demonstration.** The policy failed its test, and every output says so (D117).

| Phase | Status |
| --- | --- |
| 0–7 | ✅ Closed. Verdict: FAIL |
| **8 · Deployment** | **Starts now. 3 hours** |
| 9 · Monitoring | Next, in its own pull request. 2 hours |
| 10 · Iteration and release | Not started |

## Findings

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| X1 | **High (forward)** | **The final model would fake a success in Phase 9.** It is fitted on all 64,000 customers, and the plan then measures its lift on those same customers. On 20 shuffles, where scores can't help, it still looked $0.088 per customer better than random targeting, every time. Cross-fitted scores averaged −$0.005 | The final model's list is never valued on Hillstrom outcomes (D133). Phase 9 gets its own rules first (D131) |
| X2 | **High** | **The plan assigns the control group and then forgets it.** A fair reading compares emailed customers with the control customers who *would have been* emailed. Without that flag, the comparison mixes the email's effect with who was picked | The job scores everyone and records `would_email` for the control group too (D134) |
| X3 | Medium | **Prefect costs more than it gives.** The current version adds about 100 packages, needs Python 3.11 (we support 3.10) and sends usage data by default. An empty flow took 15 seconds; our whole job takes about 3 | A plain command, with the schedule documented (D132) |
| X4 | Medium | **A normal install can't find `configs/`.** `config.py` looks for it relative to the source folder, so an ordinary `pip install` in the image breaks | The image keeps the repo's layout and installs with `-e` |
| X5 | Medium | **A simple API gives wrong answers quietly.** In my trial, a misspelled `dicsount=0` returned the 10% discount's numbers, a discount of 0.104 was rounded to 0.10, and `nan` crashed it | Refuse all three (step 4) |
| X6 | Low | **`rank_order` breaks ties by position in the file,** so the same customers in another order gave a list with one different customer | The job breaks ties by a hash of the customer ID (D134) |
| X7 | Low | **The plan's API promises conversions,** which `decision_policy.json` doesn't hold | Dropped. Profit and the share emailed only (D129) |

## Decisions

| ID | Decision | Status |
| --- | --- | --- |
| D130 | **Phase 7 is closed,** with #8 merged at `93f1552`. Pull request 9 uses `feature/phase8-deployment` | Accepted |
| D131 | **Phases 8 and 9 get separate pull requests** (changes D33): 3 hours and 2 hours, the same total. The release becomes pull request 11 | Accepted (owner, 25 Dec 2026) |
| D132 | **No Prefect.** The batch job is `make campaign` | Accepted (owner, 25 Dec 2026) |
| D133 | **The final model is an S-learner on row G4, any email against none, seed 0, fitted on all 64,000 customers.** It was chosen most often in Phase 5 (6 of 25 folds). It is not one of the models that were judged, and **its list is never valued on Hillstrom outcomes** | Accepted |
| D134 | **Control, ties and the email come from hashes of the customer ID,** so they don't depend on file order or machine. The 10% control is permanent. Everyone is scored, and control customers get `would_email` | Accepted |
| D135 | **The list sends the men's or women's email at random, 50/50** (as D35). Choosing by score showed no benefit (L14), and random emails let a later campaign measure the difference | Accepted |
| D136 | **The model file isn't committed;** its SHA-256, settings and versions are, in `configs/final_model.yaml`. The job refuses a model or economics that don't match | Accepted |
| D137 | **The API describes the judged policy, not the final model's list,** and says so in every answer | Accepted |
| D138 | **A campaign is written once.** The same ID with the same inputs gives identical files; with different inputs, the job refuses | Accepted |

## Instructions: owner (10 minutes)

Read D131 and D132 first. Posting the comment is your approval, so change the wording if you disagree.

```bash
cd ~/Documents/Claude/Projects/ML_projects/uplift-targeting
source .venv/bin/activate
git switch main && git pull
gh run list --branch main --limit 1              # must be green
git switch -c feature/phase8-deployment
git add docs/08_manager_brief_phase8.md docs/decision_log.md
git commit -m "Phase 8 manager brief (D130-D138)"
git push -u origin feature/phase8-deployment
gh pr create --draft --base main --title "Phase 8: deployment" --body "Brief: docs/08_manager_brief_phase8.md"
gh pr comment --body "Owner: D131 (separate pull requests) and D132 (no Prefect) approved."
docker info                                      # Docker Desktop must be running for step 5
```

## Instructions: engineer

Make one commit per step, tests first. **No real outcome is used until the rehearsal matches.**

### Step 1 · The final model (25 min)

`serve/final_model.py` and `make final-model`.

1. Fit with `fit_learner("S", "G4", …)`. Save LightGBM's text format in `/models/`, not a pickle.
2. Write `configs/final_model.yaml`: SHA-256, commit, data SHA-256, feature columns, economics and library versions.
3. Loading checks the hash, the columns and the economics.

*Tests:* a reloaded model gives identical scores; one changed byte, a reordered column or a changed margin is refused.

### Step 2 · Assignment (20 min)

`serve/assign.py`. Hash = the first 8 bytes, big-endian, of SHA-256 of `"{salt}:{customer_id}"`.

| Use | Salt | Rule |
| --- | --- | --- |
| Control | `control-v1` | Control if hash < int(0.10 × 2⁶⁴) |
| Ties | `tie-v1` | Lower hash first |
| Email | `email-v1:{campaign_id}` | Even: men's. Odd: women's |

*Tests:* shuffling the file changes nothing; adding customers moves nobody between groups; a new campaign ID changes the emails
but not the control group.

### Step 3 · The batch job (40 min)

`serve/campaign.py` and `make campaign ID=…`, in this order:

1. **Read** the customer ID and the seven features only. Hillstrom has no ID, so use the row number (L8). Refuse duplicate IDs.
2. **Assign** the control group, then **score** everyone.
3. **Decide:** the budget is 30% of the customers *outside* the control group (D11), and only scores above zero (D07). A control
   customer gets `would_email` if they rank above the last customer emailed.
4. **Write** to a temporary folder, then move it to `outputs/campaigns/<ID>/`:

| File | Holds |
| --- | --- |
| `targeting_list.csv` | Emailed customers only: `customer_id, email, rank, note`. The note says that the policy failed its test |
| `assignments.parquet` | Everyone: group, `would_email`, email, rank, score and the note. For Phase 9 only |
| `run.json` | Counts, input and model hashes, commit, versions, the verdict |

*Tests:* no control customer is ever on the list; the job works on a file with no outcome columns; the list has no score or
money column; a crash halfway leaves no folder; D138 holds.

**Rehearse** with `make campaign-rehearsal`: `shuffle_outcomes`, all rows, campaign ID `rehearsal`.

| Rehearsal | Expected | Tolerance |
| --- | ---: | --- |
| Control customers | 6,320 | Exact |
| First control customers (row numbers from 0) | 1, 4, 29, 64, 85, 111 | Exact |
| Outside control / budget | 57,680 / 17,304 | Exact |
| Emailed | 17,304 | Exact |
| Share of all customers scored above zero | 35.3% | ±0.5 points |
| Control customers with `would_email` | 1,899 | ±20 |
| Men's emails | 8,736 | ±90 |

### Step 4 · The API (25 min)

`serve/api.py`, with FastAPI. It reads `reports/decision_policy.json` only: no model and no customer data.

- `GET /what-if?budget=0.4&discount=0.1`: the share emailed, the value with its interval, random targeting beside it, the
  change from the budget one step lower (none at 5%), the verdict and D137's sentence.
- `GET /health`: the status and the results file's commit.
- **Only the measured points:** budgets from 5% to 60% in steps of 5, discounts of 0 and 0.10. Anything else gets a 422 that
  lists them. So do unknown parameters and `nan`.

*Tests:* all 24 points equal the JSON; every bad request in X5 gets a 422; no answer contains "better", "beats" or "earns".

### Step 5 · Docker and CI (35 min)

1. One image: `python:3.13-slim`, pinned by digest, non-root, versions pinned to `configs/final_model.yaml`. Install `libgomp1`,
   which LightGBM needs. Copy no data and no model.
2. `docker compose up` starts the API on `127.0.0.1:8000`. The batch job is a second service with `data/`, `models/` and
   `outputs/` mounted. With no model it stops with a clear message, and the API keeps running.
3. CI gets its own `image` job: build, call `/health` and `/what-if`, then run the batch job on invented customers.

### Step 6 · The real run and documents (35 min)

1. The rehearsal matches on the owner's Mac and CI is green. The owner runs `make final-model`, then `make campaign ID=demo-001`.
2. Run `demo-001` again in the container, into another folder. **The two lists must be identical.**
3. Write `docs/deployment.md`: how to run it, the files, a cron example, rolling back to an older model, and `run.json`'s counts.
   Never commit the list.
4. Update the README (Phase 8 to ✅, remove Prefect), the model card's status and limitations: L15 for X1.

**Budget: 3 hours** (D33). If it runs over, cut the cron example first, then the batch service in Compose. Never cut the
control-group tests, the refusals in step 4 or the rehearsal.

## Carried to Phase 9

- **Simulated campaigns can't use the final model** (X1). The Phase 9 brief will say which scores they use.
- **D38's conversion reading needs a new calculation.** The plan's 0.34 points compares emailed customers with the *whole*
  control group. Against the roughly 1,900 with `would_email`, one campaign can detect about 0.55 points. The effect measured among
  emailed customers is about 0.66, so a single campaign can show it, but only just.

## Stop and ask me if

- a rehearsal number is outside its tolerance, or the container's list differs from the Mac's;
- the real run emails fewer than 5% of customers. Don't change the model;
- you want to check how much the final model's list "would have earned". The answer is no (D133).

## Phase 8 is done when

- [ ] The owner approved D131 and D132, and the rehearsal matches on the Mac
- [ ] `make campaign` writes a list with no control customers, no money, and the warning on every row
- [ ] The Mac and the container give identical lists
- [ ] The API answers the 24 measured points and refuses everything else
- [ ] `docker compose up` works from a fresh clone, and CI builds the image
- [ ] `docs/deployment.md`, README, model card and L15 are written, and CI is green on Python 3.10 and 3.13

Then comes pull request 10: monitoring (2 hours).
