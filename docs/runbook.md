# Runbook: reading a campaign, and what to do about an alert

**An alert never changes anything by itself (D150).** The engineer checks, and the campaign's owner decides and writes down why.
The policy behind these campaigns [failed its test](../reports/evaluation.md), so this runbook is part of a demonstration.

## After every campaign

Two weeks after the emails went out, save the results as `outputs/results/<ID>.csv`. **Every customer needs a row,** also those who
bought nothing:

| Column | Holds |
| --- | --- |
| `customer_id` | As in the campaign, as text: `0007` isn't `7` |
| `sent` | The email that really went out: `mens`, `womens`, or empty for none |
| `converted` | 1 if they bought within the two weeks, or 0 |
| `spend` | What they spent, in USD, with a decimal point |

```bash
make monitor ID=week-03                          # add CUSTOMERS=new.csv if they weren't Hillstrom's
make monitor ID=week-03 CORRECTED="late returns" # only if the results of a campaign already read were corrected
```

Read the campaigns **oldest first.** "The last 4 campaigns" are the last 4 in the order they were first read (D152).

| It says | Go to |
| --- | --- |
| `broken_experiment` | [Broken experiment](#broken-experiment) |
| `lift` | [Lift alert](#lift-alert) |
| `drift`, or "look" | [Drift](#drift) |
| "Nothing was read or saved" | [A refused reading](#a-refused-reading) |
| "No alerts" | Nothing to do. **It doesn't mean that the campaign earns money:** see [the limits](#what-no-alerts-doesnt-say) |

## Broken experiment

**It means** that emailed customers and control customers can't be compared fairly any more. Lift and profit are not calculated.

**First: stop sending,** until the cause is known.

| The message | Check |
| --- | --- |
| Control customers were emailed | Was `targeting_list.csv` used, or another list? Did another team email them? |
| Customers who weren't on the list were emailed | The same, and whether two campaigns were mixed up |
| A group has the wrong size | Were customers lost or added before the job ran? Did the format of the IDs change? |

**Then**

- **Don't read the campaign's results another way.** Later readings leave the campaign out by themselves.
- **Don't correct the results file** to hide the mistake. `sent` holds what really happened.
- **Never redraw the control group** or take the emailed customers out of it (D140).
- The owner decides when sending starts again, once the cause is fixed.

## Lift alert

**It means** that the last 4 campaigns together show no clear effect on purchases. In 8 healthy campaigns, about 2% of the time
this is a false alarm.

**Check the send first,** in this order:

1. **Did the emails go out?** The "Sending" line counts customers on the list who got none. Many of them make the lift look small.
2. **Are the results complete?** Two full weeks, every shop and channel, returns treated as before.
3. **What changed?** The email, the offer, the season, or the customers (see [Drift](#drift)).

**Then pause:** the next campaign waits until the owner decides.

- **A fault was found:** fix it and go on. The next 4 readings show whether it helped.
- **Nothing was found:** the email may have stopped working. Stop, or test another email against the control group.
- **Don't retrain first.** A new model changes who is emailed. It can't repair an email that doesn't work, and it hides the cause.

## Drift

**It means** that the customers, or their scores, no longer look like the 64,000 the model learned from. A PSI from 0.10 is a
"look", and from 0.25 an alert (D148). It says nothing about whether the email works.

1. **Which one moved?** The reading names it.
2. **Is it real?** A new export, unit or category can look like new customers.
3. **Who are the new ones?** For example, a sign-up campaign brings in many new web customers at once.

**Then**

- **"Look":** write down the cause, and go on.
- **Alert:** the owner decides whether the model still fits these customers. Until then, read the lift with care.
- **Drift alone is no reason to retrain.** A new model needs new randomised results to learn from, and its own test.
- **After a model is replaced,** delete `configs/monitoring_reference.yaml`, run `make monitor-reference` and commit the new file.

## A refused reading

Nothing was saved, so it is safe to fix the file and run the command again.

| The message | Do |
| --- | --- |
| Missing, unknown or repeated customers | Ask for the whole file again. Don't add rows by hand |
| The results file can't be read | Often a decimal comma, such as `40,50`. Export it with a point |
| The campaign's files have changed | Go back to the original files. Never edit a list after it was written (D138) |
| Read before, with other results | If it is a real correction, add `CORRECTED="why"`. The reason is kept |
| These aren't the customers | Give the file that the campaign was made from, with `CUSTOMERS=` |
| The drift reference was made with another model | See the last step under [Drift](#drift) |

## Rollback

To go back to an older model, follow [Deployment](deployment.md#the-model). The control group doesn't move, and lists already
written stay as they were.

## What "no alerts" doesn't say

- **Not that the email pays.** The lift alert only asks whether the email changes purchases. The profit line shows money. It needs
  many campaigns, and never raises an alert (D149).
- **Not that the effect is as strong as before.** A dead email usually takes 2 to 4 campaigns to show. If the effect only halves, the
  alarm has still not come after 8 campaigns more often than not ([monitoring report](../reports/monitoring.md)).
- **Not that customers don't mind.** Unsubscribes and complaints aren't in the results file (L2).
