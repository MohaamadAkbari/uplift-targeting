**This is a plan. Nobody has run this campaign.** Hillstrom's emails had no discount, so nothing here says whether a discount works.

# Test design: what should the next campaign find out? (Phase 10)

*Built by `make test-design`, which stops if a number differs from the ones approved in the [Phase 10 brief](../docs/10_manager_brief_phase10.md). It uses only the averages and spreads of whole groups in the 2008 campaign: no customer, no score and no model. The economics are illustrative (D03).*

- **Test the discount, not the targeting** (D162). One campaign settles it 82% of the time if the discount changes nothing, and 69% of the time if it doubles purchases. In between, often not.
- **Keep the control group at 10%** (D161).
- **A slightly better targeting policy can't be tested** at this size: it takes about 460,000 customers in each group (D166).

## The next campaign

The business keeps 30% of a basket without the discount and 20% with it. So the discount pays only if it brings **1.5 times as many purchases**, with baskets of the same size.

| Group, chosen at random | Customers |
| --- | ---: |
| Email with the discount, half men's and half women's | 9,600 |
| Email without the discount, half men's and half women's | 9,600 |
| No email: the permanent control group and everyone else | 44,800 |

**This is a little over the usual budget.** The 30% limit counts only customers outside the control group (D11), and 19,200 emails are 33% of them. Staying inside it means 8,640 in each group, and a 77% chance of dropping a useless discount instead of 82%.

**The rule, fixed now (D163):** take the purchase rate with the discount, minus 1.5 times the rate without it, with a 95% interval.

- **Below zero:** drop the discount.
- **Above zero:** keep it.
- **Otherwise it isn't settled,** and the discount is dropped too: it is a cost that hasn't been shown to pay.

How likely each answer is:

| If the discount multiplies purchases by | Drop it | Keep it | Not settled |
| --- | ---: | ---: | ---: |
| 1.0 (it changes nothing) | 82% | under 1% | 18% |
| 1.25 | 27% | under 1% | 73% |
| 1.5 (it just pays for itself) | 2% | 3% | 95% |
| 2.0 | under 1% | 69% | 31% |

- **Purchases decide, not profit.** Baskets vary so much that profit alone would show a useless discount to be worse only 54% of the time, against 82%. Profit and the average basket are shown beside the rule, because the rule assumes that baskets stay the same size.
- **The same campaign shows whether the email works without a discount:** over 99% likely, if it is as good as the average email in 2008.
- **Whether that email also pays takes longer.** One campaign can detect a profit of about $0.15 per customer, and in 2008 it earned $0.079. To detect that takes about 4 campaigns like this one, read together.
- **It may also show whether the men's email beats the women's:** 70% likely, if they differ as in 2008 (1.25% of customers bought, against 0.88%).
- The interval is the simple one. With about 100 buyers or more in each group, it is right as often as it should be. The monitor needs another one, because it compares with about 10 buyers.

## The permanent control group

64,000 customers, and a list of 30% of those outside the control group. The effect is the average one from 2008: +0.50 points.

| Control group | One campaign misses the effect | 4 together miss it | Campaigns to detect $0.05 of profit per customer on the list | Purchases given up per campaign, against today |
| --- | ---: | ---: | ---: | ---: |
| 5% | 73% | 10% | 42 | -5 |
| **10%** (today) | 44% | 0.4% | 22 | 0 |
| 20% | 15% | under 1% | 13 | +10 |

- **10% is enough for the lift alert.** A larger group gains almost nothing there.
- **It can grow later** if profit has to be proven sooner. Everyone in it today would stay in it, because the group is chosen by a limit on a hash of the customer ID (D134, D140).
- All of this assumes that a customer's purchases in one campaign say nothing about the next one ([L16](../docs/limitations.md)), so a real programme may need more campaigns.

## When the email only gets weaker

The lift alert asks whether there is any effect at all. Half an effect is still an effect, so a larger control group makes the alert come later: an 80% chance takes about 12 campaigns with 10%, and about 34 with 20%.

**Another rule fits this question (D164):** flag the email if the upper end of the 4-campaign interval is below the effect measured in the last experiment. With today's control group, one reading finds a halved effect 85% of the time, and flags a healthy email 3% of the time. It is designed and not built, because it needs a measured effect to compare with. The next campaign would give one.

## What is out of reach

To see a gain of $0.02 per customer from a better targeting policy, in a live comparison of two policies, takes about 460,000 customers in each group. That is 14 or more campaigns of 64,000. The policy in this project failed its test, so it isn't the one to spend them on.

All chances use 95% intervals, and "to detect" means with an 80% chance.
