# Limitations

What this project cannot show, and what was decided about each. Started in Phase 0; every later phase adds to it.

| # | Limitation | Why it matters | Decision |
| --- | --- | --- | --- |
| L1 | **The economics are illustrative.** Margin, email cost and discount are stated values, not a real retailer's (D03) | A different cost structure can change which customers are worth emailing | Every headline result is reported with and without the discount (D04) and across budgets (D06); ADR 0001 |
| L2 | **Two-week profit only.** Outcomes are the two weeks after the email; unsubscribes, complaints and long-term effects are not observed (D13) | An email that earns this week can cost a customer later; do-not-disturbs may be undercounted | Named here; not modelled |
| L3 | **Buyers are rare.** 578 buyers (0.90%) carry all the profit; the no-email arm has 122 (D17). Spend itself is not heavy-tailed: it stops at $499, and the top 1% of buyers hold 4.5% of it ([data checks](../reports/data_checks.md)) | Profit intervals are wide; a real gain can fail to show | Judged by cross-fitting on all customers (D09, ADR 0002). A capped-spend sensitivity shows whether the largest baskets matter ([ADR 0004](decisions/0004-capped-spend-sensitivity.md)) |
| L4 | **One campaign, one retailer, 2008.** Hillstrom is a single randomised test | Results may not transfer to other products, seasons or customer bases | Criteo is a scale test only (D10); conclusions are stated for this campaign |
| L5 | **No untouched test set.** Cross-fitting uses every customer for judging | Without discipline, choosing and judging can share scores | The protocol is committed before any model runs; nested selection (ADR 0002). Phase 0 has already looked at outcomes on all the data (the segment table in `reports/preliminary_check.md`); that table is descriptive only and informs no feature, model or protocol choice (D26) |
| L6 | **The discount is hypothetical.** Hillstrom's emails had no discount; we assume one and that spend is unchanged by it | Real discounts can change how much people buy | Reported with the no-discount case beside it (D04) |
| L7 | **No fairness audit.** Hillstrom has no protected attributes (D14) | Targeting can still treat groups differently through proxies | Out of scope; stated here |
| L8 | **No customer ID.** 8,211 customers share all seven features with someone else, almost all of them at the minimum past-year spend | A copied row can't be told from two alike customers | Every row is kept (the protocol is frozen on all 64,000); customers are identified by row number |
