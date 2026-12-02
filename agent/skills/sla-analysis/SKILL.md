---
name: sla-analysis
description: Answer SLA and volume analytics ("what breached SLA last quarter?", "how many P1s by product?", "trend of cases per month") with exact counts from source aggregation, a clarifying scope form when needed, a table and a chart.
---

# SLA and volume analytics

## Procedure

1. **Scope.** Needed: period, product(s), assignment group(s) (and priority if asked).
   - If the question does not fix the period or the grouping and the choice changes the answer, ask
     BEFORE any query with an A2UI form (one `render_ui` surface), e.g.:
     `{"version":"1.0","createSurface":{"surfaceId":"scope-sla-1","dataModel":{"form":{"group":"All my groups","product":"All products","quarter":"Q3 2026"}},
       "components":[{"id":"root","component":"Form","children":["q","group","product","quarter","go"],
       "onSubmit":{"event":{"name":"scope","userMessage":"What breached SLA in the selected scope?",
       "context":{"group":{"@path":"/form/group"},"product":{"@path":"/form/product"},"quarter":{"@path":"/form/quarter"}}}}}]}}`
     then `updateComponents` with `{"id":"q","component":"Text","text":"For which scope?","strong":true}`,
     `Select`s `{"id":"group","component":"Select","label":"Assignment group","options":[...],"value":{"@path":"/form/group"}}`
     (product: All products / Portal / Billing / Reporting; quarter: Q3 2026 / Q2 2026 / Q1 2026 / Q4 2025),
     and `{"id":"go","component":"Button","label":"Continue","variant":"primary","submit":true}`.
     A form surface needs no Gaps/FollowUp content beyond what the check adds. The user's choice comes back as
     the next user message (event "scope" with the context values). Do not query until it arrives.
     (Fallback without `render_ui`: the `ask_scope` frontend tool with the same fields.)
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
5. **Answer** with ONE `render_ui` surface (root `Column`), children in order:
   - `Title`: the headline with denominator, e.g. "Q3 2026: 412 of 6,180 cases breached SLA (6.7%)";
   - `Chart`: `{"chartType":"bar","xKey":"product","series":[{"key":"cases","label":"Cases"},{"key":"breached","label":"Breached"}],"data":[{"product":"Portal","cases":…,"breached":…}]}`
     (line with xKey "month" for trends);
   - `Table`: columns ["Product", "Cases", "Breached", "Rate"] and the rows;
   - `Text`: filters, period, denominator and "counts from ServiceNow aggregation over records you can access";
   - `Gaps` (counts limited to visible customers, a source down…) and `FollowUp`
     (e.g. "Which Portal cases breached in August?", "Breaches by assignment group").
   No [n] citations are needed for aggregate numbers (they are not records); cite records only if you mention specific cases.
   Fallback when `render_ui` is absent: `show_answer` with kind `analytics` and the same content (`gaps` always present).
6. Offer the next investigation (e.g. "Portal breaches cluster in August — look at what changed?"); do not start it unasked.

## Failure behaviour
- Aggregation tool down → say counts are unavailable; never fall back to counting search hits.
