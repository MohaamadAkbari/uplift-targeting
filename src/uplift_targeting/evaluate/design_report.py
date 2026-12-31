"""reports/test_design.md: the next campaign, the control group, and what is out of reach (Phase 10 brief, step 1)."""

from __future__ import annotations

from pathlib import Path

from uplift_targeting.config import Economics, load_economics
from uplift_targeting.data.hillstrom import load
from uplift_targeting.evaluate.design import (
    CUSTOMERS,
    DROP,
    KEEP,
    MULTIPLES,
    NOT_SETTLED,
    POLICY_GAIN,
    PROFIT_GOAL,
    WINDOW,
    Design,
    compare,
    make_design,
    numbers,
    read_facts,
)


class DesignError(RuntimeError):
    """The numbers aren't the ones that the brief was approved with."""


def _percent(share: float) -> str:
    """Whole percents, but never a 0% or 100% that is only rounded."""
    if 0 < share < 0.005:
        return "under 1%" if share < 0.001 else f"{share:.1%}"
    return "over 99%" if 0.995 <= share < 1 else f"{share:.0%}"


def _table(header, align, rows) -> list[str]:
    return [f"| {' | '.join(row)} |" for row in (header, align, *rows)]


def build_report(design: Design, econ: Economics) -> str:
    facts, today = design.facts, next(c for c in design.controls if c.share == econ.control_share)
    larger = design.controls[-1]
    settled = design.discount[1.0]
    words = {1.0: "1.0 (it changes nothing)", design.break_even: f"{design.break_even:g} (it just pays for itself)"}
    rest = CUSTOMERS - 2 * design.per_group
    kept, full = econ.margin_rate - econ.discount_rate, econ.margin_rate
    lines = [
        "**This is a plan. Nobody has run this campaign.** Hillstrom's emails had no discount, so nothing here says "
        "whether a "
        "discount works.",
        "",
        "# Test design: what should the next campaign find out? (Phase 10)",
        "",
        "*Built by `make test-design`, which stops if a number differs from the ones approved in the "
        "[Phase 10 brief](../docs/10_manager_brief_phase10.md). It uses only the averages and spreads of whole groups "
        "in the "
        "2008 campaign: no customer, no score and no model. The economics are illustrative (D03).*",
        "",
        "- **Test the discount, not the targeting** (D162). One campaign settles it "
        f"{_percent(settled[DROP])} of the time if the discount changes nothing, and "
        f"{_percent(design.discount[2.0][KEEP])} of the time if it doubles purchases. In between, often not.",
        f"- **Keep the control group at {econ.control_share:.0%}** (D161).",
        f"- **A slightly better targeting policy can't be tested** at this size: it takes about "
        f"{round(design.policy_customers, -4):,.0f} customers in each group (D166).",
        "",
        "## The next campaign",
        "",
        f"The business keeps {full:.0%} of a basket without the discount and {kept:.0%} with it. So the discount pays "
        f"only if it "
        f"brings **{design.break_even:g} times as many purchases**, with baskets of the same size.",
        "",
        *_table(
            ["Group, chosen at random", "Customers"],
            ["---", "---:"],
            [
                ["Email with the discount, half men's and half women's", f"{design.per_group:,}"],
                ["Email without the discount, half men's and half women's", f"{design.per_group:,}"],
                ["No email: the permanent control group and everyone else", f"{rest:,}"],
            ],
        ),
        "",
        f"**This is a little over the usual budget.** The {econ.budget_share:.0%} limit counts only customers outside "
        f"the control group (D11), and {2 * design.per_group:,} emails are "
        f"{2 * design.per_group / (CUSTOMERS * (1 - econ.control_share)):.0%} of them. Staying inside it means "
        f"{design.budget_per_group:,} in each group, and a {_percent(design.budget_drops)} chance of dropping a "
        f"useless discount instead of {_percent(settled[DROP])}.",
        "",
        f"**The rule, fixed now (D163):** take the purchase rate with the discount, minus {design.break_even:g} times "
        f"the rate "
        "without it, with a 95% interval.",
        "",
        "- **Below zero:** drop the discount.",
        "- **Above zero:** keep it.",
        "- **Otherwise it isn't settled,** and the discount is dropped too: it is a cost that hasn't been shown to "
        "pay.",
        "",
        "How likely each answer is:",
        "",
        *_table(
            ["If the discount multiplies purchases by", "Drop it", "Keep it", "Not settled"],
            ["---", "---:", "---:", "---:"],
            [
                [
                    words.get(m, str(m)),
                    *(_percent(design.discount[m][answer]) for answer in (DROP, KEEP, NOT_SETTLED)),
                ]
                for m in MULTIPLES
            ],
        ),
        "",
        "- **Purchases decide, not profit.** Baskets vary so much that profit alone would show a useless discount to "
        "be worse "
        f"only {_percent(design.profit_settles)} of the time, against {_percent(settled[DROP])}. Profit and the "
        f"average basket "
        "are shown beside the rule, because the rule assumes that baskets stay the same size.",
        f"- **The same campaign shows whether the email works without a discount:** {_percent(design.email_shown)} "
        f"likely, if it "
        "is as good as the average email in 2008.",
        f"- **Whether that email also pays takes longer.** One campaign can detect a profit of about "
        f"${design.email_profit_seen:.2f} per customer, and in 2008 it earned ${design.email_profit:.3f}. To detect "
        f"that takes about {design.email_profit_campaigns} campaigns like this one, read together.",
        f"- **It may also show whether the men's email beats the women's:** {_percent(design.mens_shown)} likely, if "
        f"they differ as in 2008 ({facts.rate_mens:.2%} of customers bought, against {facts.rate_womens:.2%}).",
        "- The interval is the simple one. With about 100 buyers or more in each group, it is right as often as it "
        "should be. The monitor needs another one, because it compares with about 10 buyers.",
        "",
        "## The permanent control group",
        "",
        f"{CUSTOMERS:,} customers, and a list of {econ.budget_share:.0%} of those outside the control group. The "
        f"effect is the "
        f"average one from 2008: +{100 * facts.effect:.2f} points.",
        "",
        *_table(
            [
                "Control group",
                "One campaign misses the effect",
                f"{WINDOW} together miss it",
                f"Campaigns to detect ${PROFIT_GOAL:.2f} of profit per customer on the list",
                "Purchases given up per campaign, against today",
            ],
            ["---", "---:", "---:", "---:", "---:"],
            [
                [
                    f"**{c.share:.0%}** (today)" if c is today else f"{c.share:.0%}",
                    _percent(c.missed_by_one),
                    _percent(c.missed_by_four),
                    str(c.campaigns_for_profit),
                    f"{c.purchases_given_up:+.0f}".replace("+0", "0").replace("-0", "0"),
                ]
                for c in design.controls
            ],
        ),
        "",
        f"- **{today.share:.0%} is enough for the lift alert.** A larger group gains almost nothing there.",
        "- **It can grow later** if profit has to be proven sooner. Everyone in it today would stay in it, because "
        "the group is "
        "chosen by a limit on a hash of the customer ID (D134, D140).",
        "- All of this assumes that a customer's purchases in one campaign say nothing about the next one "
        "([L16](../docs/limitations.md)), so a real programme may need more campaigns.",
        "",
        "## When the email only gets weaker",
        "",
        "The lift alert asks whether there is any effect at all. Half an effect is still an effect, so a larger "
        "control group makes "
        f"the alert come later: an 80% chance takes about {today.halved_alert} campaigns with {today.share:.0%}, and "
        f"about "
        f"{larger.halved_alert} with {larger.share:.0%}.",
        "",
        f"**Another rule fits this question (D164):** flag the email if the upper end of the {WINDOW}-campaign "
        f"interval is below the "
        f"effect measured in the last experiment. With today's control group, one reading finds a halved effect "
        f"{_percent(design.weaker_halved)} of the time, and flags a healthy email {_percent(design.weaker_healthy)} "
        f"of the time. It "
        "is designed and not built, because it needs a measured effect to compare with. The next campaign would give "
        "one.",
        "",
        "## What is out of reach",
        "",
        f"To see a gain of ${POLICY_GAIN:.2f} per customer from a better targeting policy, in a live comparison of "
        f"two policies, takes "
        f"about {round(design.policy_customers, -4):,.0f} customers in each group. That is "
        f"{2 * design.policy_customers / CUSTOMERS:.0f} or more campaigns of {CUSTOMERS:,}. The policy in this "
        f"project failed its "
        "test, so it isn't the one to spend them on.",
        "",
        'All chances use 95% intervals, and "to detect" means with an 80% chance.',
        "",
    ]
    return "\n".join(lines)


def main(data: Path, report: Path) -> None:
    econ = load_economics()
    design = make_design(read_facts(load(data), econ), econ)
    if problems := compare(numbers(design)):
        raise DesignError("the design doesn't match the Phase 10 brief. Stop and ask.\n" + "\n".join(problems))
    report.write_text(build_report(design, econ))
    print(f"All {len(numbers(design))} numbers match the Phase 10 brief. Wrote {report.name}")
