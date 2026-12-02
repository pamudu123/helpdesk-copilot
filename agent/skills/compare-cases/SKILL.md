---
name: compare-cases
description: Compare two ServiceNow cases side by side ("compare CS0012345 with CS0011902", "is CS0012398 the same problem as CS0012345?") - product, version, priority, state, symptoms, linked Jira issues, resolution, and what they share or differ in. Read-only.
---

# Compare two cases

## Procedure

1. **Identify both case numbers** from the message or the conversation (normalise to `CS` + 7 digits).
   More than two → compare the first two and offer the rest as a follow-up. Only one → ask which case to compare with.
2. **Read both cases live, in one parallel step:** `servicenow_get_case(a)`, `servicenow_get_case(b)`,
   `servicenow_get_case_notes(a)`, `servicenow_get_case_notes(b)` (skip notes already read in this conversation).
   - `not_found_or_denied` for a case → that side is NOT described anywhere: no product, no symptoms, no
     guesses, nothing from the history index. Render its side as `{"number": "<id>", "unavailable": true}`
     and say "not found or you do not have access" (do not say which). Leave `shared` / `different` empty.
   - `source_unavailable` → stop with a gap; offer a retry.
3. **Linked issues.** Jira keys referenced in either case's text → `jira_get_issue(key)` in one parallel step
   (status, fix version). A denied key (e.g. `SEC-…`) is not listed; add a Gaps line "<key> referenced: no access".
   If the history index is AVAILABLE you may add `history_get_links` for each case; confirm with `jira_check_access`.
4. **Compare** only what the records say:
   - symptoms: 2–4 short phrases per case from description / notes (each with [n]);
   - `shared`: same product/version family, same symptom, same linked issue, same workaround/resolution;
   - `different`: version, customer impact, priority/state, environment, resolution, anything that argues against "same problem".
   Each line cites [n]. If the cases belong to different customers the user can see, you may name both cases,
   but never copy one customer's people or contact details into the comparison.
5. **Answer** with ONE `render_ui` surface: optional short `Text` with the verdict ("Likely the same problem: …",
   labelled as an assessment, not a fact), `CaseCompare` {left, right, shared, different} (each side: number,
   product, version, priority, state, symptoms, linked_issues (Jira keys you read), resolution if resolved, cites),
   `Gaps`, `FollowUp` (e.g. "Draft L3 summary for CS0012345", "Find other cases like these", "When does PORT-4821's fix ship?").
   Fallback when `render_ui` is absent: `show_answer` kind `similar` with a `table` (one column per case) and `gaps`.

## Rules
- An application check hides any side that is not a case retrieved in this conversation and drops issue keys
  that were not read; do not rely on it — follow step 2.
- Never compare against a redacted (other customer) case by id; describe it only as in `similar-cases`.
