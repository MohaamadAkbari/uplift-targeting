# A targeting model that failed its test

**The verdict is FAIL.** This project built a system that picks the customers whose behaviour a discount email will change, and tested
it once, under rules fixed in advance. At a 30% budget its estimated profit is $0.0195 per customer above that of emailing the
likeliest buyers, with a 95% interval of [−$0.0146, +$0.0560]: **no evidence of a difference**. It can't be told apart from emailing
people at random either: +$0.003 [−$0.027, +$0.029].

*The business is a story around real data: a [randomised email test](../data/README.md) by an online retailer in 2008, with 64,000
customers. The costs are illustrative: a 30% margin, $0.10 per email and a 10% discount for emailed buyers.*

## Why not just email the likeliest buyers?

Because many of them would have bought anyway, and now they get a discount too. With a typical basket, one email is worth:

| Customer | What the email does | Worth |
| --- | --- | ---: |
| Persuadable | Turns a non-buyer into a buyer | +$23.17 |
| Sure thing | Gives a discount to someone who was going to buy | −$11.74 |

Nobody can see which type a customer is. But a randomised test shows how similar customers differ with and without the email. The model
ranks them by that difference, called uplift.

Here **emailing everyone doesn't pay, with the discount we assumed.** It brings purchases (+0.50 percentage points [+0.35, +0.64]), but
profit changes by −$0.046 per customer [−$0.108, +$0.009]: no evidence of a gain.

**The real 2008 emails had no discount,** and counted that way they earned +$0.079 [+$0.007, +$0.144]. The verdict doesn't depend on
it: without the discount, the model's gap to the likeliest buyers is −$0.0016 [−$0.0400, +$0.0390].

## How the test was protected from us

With 42 candidate models, something always looks good. And only 578 customers bought, too few to set some aside for a final exam. These
rules took its place:

- **The rules came first.** The [protocol](decisions/0003-evaluation-protocol.md) fixed the target, the budget and the candidates
  before any model ran. If one letter changes, the judging code refuses to run.
- **Nobody is scored by a model that has seen them.** Choosing a model happens inside the training data only.
- **One run.** The code was rehearsed on shuffled data and reviewed. Then it judged the real scores once.
- **The words for a failure were written before the result,** so they couldn't be softened.

All five random seeds miss the target. The test could detect a gap of about $0.050 per customer, so a smaller gain could still exist.

## What broke on the way

- **A check that couldn't fail.** The first "the report is identical" compared the old file with itself, because the new one was never
  built. Now every important check is tested by breaking something on purpose.
- **A model marking its own homework.** On shuffled data, where there is nothing to find, a model valued on its own training customers
  looked $0.088 per customer better than random targeting, every time. So the production model is never valued on this data.
- **An alarm that stayed silent.** The first monitor said "no alerts" about a campaign where no email had been sent. Now it checks that first.

## What was built

A batch job that writes each campaign's list, a budget simulator, a small API, one Docker image, and monitoring against a permanent
control group. **After the verdict, this is a demonstration:** every list and every answer says that the policy failed its test.

There is also no evidence that choosing between the men's and the women's email for each customer helps: −$0.006 per customer [−$0.026,
+$0.012].

## What comes next

**Not a better model on the same data.** It has been judged on once, and a gain of $0.02 per customer would take about 400,000
customers to see. The bigger question is whether a discount pays at all: nobody has measured it, and it must bring 1.5 times as many
purchases.

The [iteration plan](iteration_plan.md) tests that on random customers: 9,600 with the discount and 9,600 without. One campaign drops a
useless discount 82% of the time.

**The lesson:** ask how small a gain the data can show before building anything to find it.

## How it was made

An AI assistant, Claude, played both the manager, who wrote the briefs and reviews, and the engineer, who wrote the code and the
documents, including this one. I made the business decisions, ran the official runs on my own computer, and merged each pull request.
One assistant in both roles isn't an independent review, so the project relies on checks that anyone can run, such as `make reproduce`.
See also the [limitations](limitations.md).
