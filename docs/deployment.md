# Deployment

**The policy that this system runs failed its test ([evaluation](../reports/evaluation.md)). It shows how such a system is
built and run. Don't use its lists to choose customers for profit.**

Two parts share one container image: a **batch job** that writes a campaign's targeting list, and a small **API** that answers
"what if the budget changes?". Everything runs on one computer; there is no cloud (D12).

## Run it

With Docker, from a fresh clone:

```bash
docker compose up        # the API on http://127.0.0.1:8000/docs
```

The batch job starts too, says that the model and the data are missing, and stops. The API needs neither. To give the job what
it needs (with the Python set-up from the [README](../README.md#getting-started)):

```bash
make data                # Hillstrom, checked by SHA-256
make final-model         # rebuilds the recorded model in seconds, or refuses if it comes out different
CAMPAIGN_ID=demo-001 docker compose run --rm batch
```

| Without Docker | What it does |
| --- | --- |
| `make campaign ID=demo-001` | The same job |
| `python scripts/campaign.py spring --customers new.csv` | Other customers: a CSV file with `customer_id` and the seven features |
| `make api` | The same API |
| `make campaign-rehearsal` | The whole job on shuffled outcomes |
| `make image-smoke` | Builds the image and tries it on invented customers, as CI does |

On Linux, add `RUN_AS="$(id -u):$(id -g)"` before `docker compose`, so that the job can read and write your files.

## The batch job

1. **Read** customer IDs and seven features. Outcomes are never read.
2. **Set the control group aside:** a permanent 10%, chosen by a hash of the customer ID (D11, D134).
3. **Score** everyone, and email the highest scores: at most 30% of the customers outside the control group, and only scores
   above zero.
4. **Pick the email** at random, men's or women's, by another hash (D135).
5. **Write** the campaign's folder whole or not at all, in `outputs/campaigns/<ID>/`:

| File | Holds | For |
| --- | --- | --- |
| `targeting_list.csv` | Emailed customers: ID, email, rank, and the warning on every row. No score and no money (D129) | Whoever sends the emails |
| `assignments.parquet` | Everyone: group, `would_email`, email, rank, score | Monitoring only |
| `run.json` | Counts, hashes of what went in and out, the code's commit, library versions, the verdict | Checking a list later |

**`would_email` matters for measuring.** Emailed customers were picked by score, so comparing them with the whole control group
would mix the email's effect with who was picked. The fair comparison is with the control customers who *would have been* emailed.

**A campaign is written once (D138).** Running it again with the same inputs changes nothing. With other inputs, or if a file was
edited afterwards, the job refuses. Use a new ID.

### The first run: `demo-001`

| | Customers |
| --- | ---: |
| All | 64,000 |
| Control group | 6,320 |
| Outside the control group | 57,680 |
| Scored above zero | 26,412 |
| **Emailed** (30.0% of those outside the control group) | **17,304** |
| Men's / women's email | 8,601 / 8,703 |
| Control customers who would have been emailed | 1,808 |

- **It is reproducible:** the model and the list were rebuilt byte for byte on another processor (Mac on Arm, Linux on Intel).
- About 1,896 control customers were expected in the last row. A gap this large comes up by chance about 2% of the time. The
  groups were fixed before anyone was scored, so they stay as they are.
- **What the list "would have earned" is never computed.** The model has seen these customers' outcomes, so the answer would look
  like a gain even if there were none ([L15](limitations.md)).

### Two weeks later

`make monitor ID=demo-001` compares the campaign with its control group and checks for drift. The results file it needs, and what to
do about an alert, are in the [runbook](runbook.md). Never give it Hillstrom's own outcomes (D133).

## The API

| Request | Answer |
| --- | --- |
| `GET /what-if?budget=0.4&discount=0.1` | The share emailed, the value with its 95% interval, random targeting beside it, the change from the budget one step lower, and the verdict |
| `GET /health` | `ok`, and the commit that made the results |

- **Only what was measured:** budgets from 5% to 60% in steps of 5, with discounts of 0 and 10%. Anything else gets a 422 that lists
  these points, and so does a misspelled parameter (D129).
- **It describes the judged policy,** not the production model's list (D137).

## The model

`configs/final_model.yaml` records what made the model and its SHA-256. The file itself, `models/final_model.txt`, isn't
committed. The job refuses a model that doesn't match the record, or other economics (D136). A new budget needs no new model,
but it does need a new campaign ID.

**To replace the model:** delete the record, commit, run `make final-model`, and commit the new record.

**To go back to an older one:** its code and its record are at the same commit, so use both together:

```bash
git switch --detach <commit>     # any commit that holds the older record
make final-model                 # must say "identical to the recorded model"
make campaign ID=<a new ID>
```

The control group doesn't move, because it depends only on customer IDs. Lists already written stay as they were.

## On a schedule

Nothing here is scheduled. A weekly run needs one line in `crontab -e`, with a new ID each time:

```text
0 6 * * 1  cd /path/to/uplift-targeting && CAMPAIGN_ID="week-$(date +\%G-\%V)" docker compose run --rm batch >> outputs/cron.log 2>&1
```

A tool such as Prefect was planned and dropped: it is heavier than the job it would run (D132).

## The image

- It holds no customer data and no model. Both are mounted, read-only, and only `outputs/` can be written to.
- It doesn't run as root, the batch job has no network, and the API is open on this computer only.
- The base image is pinned by digest, and the libraries are the versions that made the model. A test compares them.
- It has 832 MB of files; the limit in `make image-smoke` is 1,000 MB.

**Before real use** it would need a login and encryption for the API, a real customer ID (L8), and above all a policy that has
passed its test.
