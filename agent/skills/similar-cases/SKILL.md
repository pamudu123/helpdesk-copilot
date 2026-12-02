---
name: similar-cases
description: Find past or current cases with the same problem as a given case or description ("have we seen this before?", "any other customers hitting this?"), using the history index when available and keyword search otherwise, with the cross-customer redaction rule.
---

# Similar-case discovery

## Procedure

1. **Anchor.** If a case number is given, make sure it is read (`servicenow_get_case`); take
   product, version, symptom words and error text from it. Otherwise use the user's description.
2. **Search.**
   - History index AVAILABLE: `history_find_similar_cases(case_number, k=10, include_other_customers=true)`;
     for a free-text description use `history_search_all(query, sources=["servicenow"], k=10)`.
   - History index OFF (or down): 2–3 calls of `servicenow_search_cases(query=..., product=...)` with
     DIFFERENT keyword sets (the same problem is described in different words). State in `gaps`
     that recall is limited to keyword matches.
   - "Right now" / "currently" → filter or post-select open states (New, In Progress, On Hold).
3. **Confirm.** Collect the non-redacted case numbers from index results and call
   `servicenow_check_access(numbers=[...])` once. Only `accessible` ones are cited. Redacted items
   (id null, `fields.redacted: true`) belong to customers the user cannot see: show them only as
   `redacted: true` with the technical summary and resolution — never an id, customer or person.
4. **Resolutions.** For up to 5 confirmed resolved cases whose resolution is not in the excerpt,
   `servicenow_get_case` to read `resolution_code` / `resolution_notes`.
5. **Counting.** "How many" → report the number of items the tool returned that you can see,
   plus "N further cases exist on accounts you cannot view" only when a redacted item or tool field
   says so. For exact totals across the whole dataset use `servicenow_aggregate_cases`.
6. **Answer** with ONE `render_ui` surface (or the `SimilarCases` card inside a case surface):
   a short `Text` stating how many you can see, which path was used (index or keyword search) and the
   grouped resolutions ("5 closed with the runbook workaround, 1 by upgrade") with [n]; `SimilarCases`
   (items: summary, resolution, similarity if given, redacted, cites; redacted items have NO id) — or a
   `Table` for a side-by-side comparison; then `Gaps` and `FollowUp` (e.g. "Draft L3 summary", "Show only open cases").
   Fallback when `render_ui` is absent: `show_answer` with kind `similar` and the same content (`gaps` always present).

## Failure behaviour
- History tools return `source_unavailable` → fall back to keyword search and say so in gaps.
- No similar cases → say none found, list the searches that were run.
