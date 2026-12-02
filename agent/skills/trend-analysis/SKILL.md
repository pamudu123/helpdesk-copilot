---
name: trend-analysis
description: Answer trend and anomaly questions ("Is Portal login trouble increasing?", "Any spike in Billing P1s lately?", "weekly SLA breaches since August") with exact time-bucketed counts, a deterministic spike rule, nearby Jira releases and a TrendChart whose points list the cases behind them.
---

# Trend and anomaly analysis

## Procedure

1. **Scope.** Work out product, topic, bucket and window.
   - Topic → filters. Prefer exact fields (`product`, `priority`, `assignment_group`, `sla_breached`). Categories are
     inconsistent in ServiceNow, so for a topic ("login trouble") use `text` with OR'ed keywords:
     `"login OR sign-in OR signin OR SSO OR session OR password OR authentication"`. Say in the answer that the topic
     filter is keyword-based (it can miss differently worded cases).
   - Bucket: `week` for "lately / recently / last few weeks / since <month>" (window ≤ 6 months); `month` otherwise.
   - Window: default the last 26 weeks or 12 months up to now (2026-12-02); or `opened_after` / `opened_before`.
   - Ask with the A2UI scope Form only if the product or topic is genuinely unclear; otherwise state the assumption.
2. **Count exactly** with ONE call: `servicenow_case_trend(bucket, filters={product?, text?, ...}, periods?)`
   (or delegate to `data-analyst` with those exact arguments). Never count from search results.
   The tool returns zero-filled `buckets` (`count`, `baseline`, `threshold`, `spike`, `partial`, `nearby_releases`),
   `spikes`, `trend` (`direction`, `recent_mean`, `prior_mean`, `recent_vs_prior_pct`), `releases` (Jira versions in
   the window, for the product's project when `product` is set) and `spike_rule`.
3. **Read the result, do not re-derive it.** Increasing / decreasing / flat is `trend.direction` (last 4 buckets vs
   the 8 before, ±25%). A spike is only what the tool flagged (`count > mean + 2 sd of the previous 8 buckets` and at
   least 3 above it). The last bucket may be `partial` (the period is not over): never call it a drop or a spike.
4. **Releases.** For each spike, mention `nearby_releases` (e.g. "the spike in the week of 2026-08-10 follows the
   PORT 8.2.1 release on 2026-08-10"). This is a correlation, label it as a hypothesis, never as the cause.
   If the user asks why, offer to investigate the spike's cases (do not start unasked).
5. **Answer** with ONE `render_ui` surface (root `Column`), children in order:
   - `Title`: the verdict with numbers, e.g. "Portal login cases: increasing (6.5/week vs 3.1/week before), 1 spike";
   - `TrendChart` with the tool's numbers copied exactly:
     `{"id":"trend","component":"TrendChart","title":"Portal login-related cases per week","bucket":"week",
       "points":[{"bucket":"2026-06-08","count":3,"threshold":5.2,"spike":false}, ...],
       "releases":[{"bucket":"2026-08-10","label":"PORT 8.2.1"}],
       "drill":{"filters":{"product":"Portal","text":"login OR sign-in OR SSO OR session"}}}`
     (`drill.filters` = the exact filters you passed, without `opened_after`/`opened_before`; clicking a point lists
     the cases of that bucket);
   - `Table`: columns ["Week" or "Month", "Cases", "Baseline", "Spike"], only the spike buckets and the last 4 buckets;
   - `Text`: filters, window, bucket, the spike rule in one sentence and "counts from ServiceNow over records you can access";
   - `Gaps` (keyword-based topic filter, partial last bucket, Jira down → releases not annotated) and `FollowUp`
     (e.g. "Which cases made up the August spike?", "What changed in PORT 8.2.1?", "Same trend for Billing").
   No [n] citations are needed for counts; cite records only if you name specific cases.
6. Fallback without `render_ui`: `show_answer` kind `analytics` with `chart` type `line` and the same table.

## Failure behaviour
- `case_trend` returns an error → say the trend is unavailable; never estimate it from search hits.
- Fewer than 5 buckets of history → say a spike cannot be judged yet (the tool returns no verdict).
