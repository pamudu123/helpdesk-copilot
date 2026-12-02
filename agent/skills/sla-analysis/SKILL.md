---
name: sla-analysis
description: Answer SLA and volume analytics ("what breached SLA last quarter?", "how many P1s by product?", "trend of cases per month") with exact counts from source aggregation, a clarifying scope form when needed, a table and a chart.
---

# SLA and volume analytics

## Procedure

1. **Scope.** Needed: period, product(s), assignment group(s) (and priority if asked).
   - If the question does not fix the period or the grouping and the choice changes the answer,
     call the frontend tool `ask_scope` BEFORE any query, e.g.
     `{"question": "Which scope?", "fields": [
        {"name": "period", "label": "Period", "options": ["Q3 2026", "Q2 2026", "Last 90 days", "2026 YTD"], "default": "Q3 2026"},
        {"name": "product", "label": "Product", "options": ["All products", "Portal", "Billing", "Reporting"], "default": "All products"},
        {"name": "group", "label": "Assignment group", "options": ["All my groups", "Portal Support", "Billing Support", "Engineering"], "default": "All my groups"}]}`
     The tool result is the user's choice. Do not query until it arrives.
   - Otherwise state the assumption ("Q3 2026 = 2026-07-01 to 2026-09-30") and proceed.
   - Quarters: Q1 Jan–Mar, Q2 Apr–Jun, Q3 Jul–Sep, Q4 Oct–Dec. "Last quarter" on 2026-12-02 = Q3 2026.
2. **Count exactly** — never from search results. Either call the tools directly or delegate to the
   `data-analyst` subagent with the exact filters:
   - totals: `servicenow_aggregate_cases(group_by=["product"], filters={opened_after, opened_before, assignment_group?, product?})`;
   - breaches: same call with `filters.sla_breached=true`;
   - trend: `group_by=["month"]` (add `"product"` for one series per product);
   - cross-source questions (cases per linked issue / fix version): `history_cross_source_stats` when available.
   Use `opened_after` inclusive start date and `opened_before` exclusive end date.
3. **Compute** rates = breached / total per row and overall, one decimal place.
4. **Verify**: the sum of rows equals `total`; the filters echoed by the tool match the scope.
5. **Answer** with `show_answer`, `kind: "analytics"`:
   - `title`: headline with denominator, e.g. "Q3 2026: 412 of 6,180 cases breached SLA (6.7%)";
   - `table`: columns `["Product", "Cases", "Breached", "Rate"]`, rows, `note` with filters and
     "counts from ServiceNow aggregation over records you can access";
   - `chart`: bar by product, or line by month for trends (`labels` = categories/months, one series per measure);
   - `gaps`: e.g. counts limited to the user's visible customers, a source down.
   No [n] citations are needed for aggregate numbers (they are not records); cite records only if you mention specific cases.
6. Offer the next investigation (e.g. "Portal breaches cluster in August — look at what changed?"); do not start it unasked.

## Failure behaviour
- Aggregation tool down → say counts are unavailable; never fall back to counting search hits.
