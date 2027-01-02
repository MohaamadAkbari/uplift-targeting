# Iteration plan: what should happen next

*Phase 10. The numbers come from the [test design](../reports/test_design.md) unless another source is named. The business is a story
around real 2008 data ([D01](decision_log.md)), so this is a plan for that story: nobody has run it.*

**The targeting policy failed its test, so the next step isn't a better model. It is to find out whether the discount pays, on customers
picked at random.**

## 1. First, real costs

Every number below depends on a 30% margin, a 10% discount and $0.10 per email, and these are illustrative (L1). Replace them before
anything is sent. They set what the discount must achieve: with a margin *m* and a discount *d*, it has to bring *m* ÷ (*m* − *d*)
times as many purchases. That is 1.5 times here, and it would be 1.2 times with a 5% discount.

## 2. The next campaign: does the discount pay?

| Group, chosen at random | Customers |
| --- | ---: |
| Email with the discount, half men's and half women's | 9,600 |
| Email without the discount, half men's and half women's | 9,600 |
| No email, with the permanent control group in it | 44,800 |

The 19,200 emails are a one-time exception to the budget (D169): 33% of the customers outside the control group, where the limit is 30%.
Staying inside it means 8,640 in each group, and a 77% chance of dropping a useless discount instead of 82%.

**The rule was fixed before the campaign (D163):** the purchase rate with the discount, minus 1.5 times the rate without it, with a 95%
interval. It is read once, two weeks after the emails.

| The interval is | Decision | What comes next |
| --- | --- | --- |
| Below zero | **Drop the discount** | Does the email pay without it? In 2008 it earned $0.079 per customer [+$0.007, +$0.144]. Seeing that takes about 4 such campaigns, read together. If it pays, test a budget above 30% |
| Above zero | **Keep it** | Would a smaller discount do as well? Test 5% against 10% |
| Across zero: not settled | **Drop it,** because it is a cost that hasn't been shown to pay | The same as "drop". Don't add customers until the answer looks clear: that makes false answers more likely |

**Expect "not settled" if the truth is in between.** One campaign drops a useless discount 82% of the time, and keeps one that doubles
purchases 69% of the time. At 1.25 times, it settles nothing 73% of the time.

**What is missing to run it:** the batch job picks customers by score and knows one offer. This campaign needs a job that assigns the
groups by a hash of the customer ID, and a command that reads the result. The rule itself exists and is tested (`decide_discount`).

## 3. The control group stays at 10%

- Four campaigns together miss a working email 0.4% of the time, against 10% with a 5% group (D161).
- If profit has to be proven sooner, 20% would need 13 campaigns instead of 22 to detect $0.05 per customer on the list.
- It can grow, but nobody ever leaves it (D140).

## 4. "Weaker than expected"

The lift alert asks whether the email does anything at all, so it is slow to notice one that only does half as much. After the next
campaign there is a measured effect to compare with. Then add a second rule (D164): **flag the email if the upper end of the
4-campaign interval is below that effect.** One reading finds a halved effect 85% of the time, and flags a healthy email 3% of the
time. The expected effect is itself uncertain, so a flag means "look", and not "stop".

## 5. When to train again

Only when all four are true:

1. **There are new randomised results.** The next campaign gives some, because its customers are picked at random.
2. **The offer is settled.** A model learns the effect of the offer that was sent. If the discount goes, today's model is out of date.
3. **There is something new to learn from:** many more customers, or features that say more about how people react (L9). In a test like
   this project's, where everyone is randomised and both policies are valued on the same customers, it takes about 400,000 customers to
   see a gain of $0.02 per customer (L12).
4. **The rules come first:** a written protocol, and one judging run, as in [ADR 0003](decisions/0003-evaluation-protocol.md).

**Never because of drift, a lift alert or the calendar** (D150). The [runbook](runbook.md) says what to do then.

## 6. What isn't planned, and why

- **Testing the failed policy live** (D166). Comparing two policies in real campaigns takes about 460,000 customers in each group to see
  $0.02, more than the 400,000 above, because each customer then gets only one of the two policies.
- **A new model on the 2008 data** (D115). It has been judged on once, and there is no untouched part left.
- **Choosing the email for each customer** (L14). The next campaign shows only which email is better on average: 70% likely, if they
  differ as in 2008. More than two such campaigns are needed just to match the number of emailed customers in the 2008 data, which
  couldn't settle it.
- **A bandit** (D165), which would move customers towards the better email as results come in. Here they come in after two weeks, so it
  could only adapt between campaigns, and each group brings about 100 purchases. A fixed comparison learns as much and is easier to
  trust. It becomes worth another look with many emails to choose from, or with results within hours.
- **The Criteo scale test** (D101). It would show that the code handles millions of rows, and nothing about this business.
