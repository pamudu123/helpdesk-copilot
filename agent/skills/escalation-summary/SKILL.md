---
name: escalation-summary
description: Draft an escalation or handover note (for L3, engineering, a team lead or the customer) about a case, from evidence already retrieved plus a live re-read of current status. Draft only - nothing is sent or written anywhere.
---

# Escalation / handover summary

## Procedure

1. **Identify the case** from the request or the conversation (active case in the evidence register).
2. **Re-read current facts live** (one parallel step): `servicenow_get_case(number)`; for each linked
   Jira issue in the register `jira_get_issue(key)` (status and fix version may have changed).
   Read `servicenow_get_case_notes` only if the case was not investigated in this conversation.
3. **If the case was not investigated yet**, follow the `case-investigation` skill steps 1–5 first.
4. **Compose the draft** (plain text, short paragraphs, [n] citations):
   - Audience line (L3 / engineering / team lead / customer).
   - Problem: one or two sentences, customer impact, product and version.
   - Status and SLA position.
   - What has been tried (from the journal), with dates.
   - Engineering: linked issue(s), link label (verified / inferred), status, fix version.
   - Workaround available (document + section + version applicability).
   - Likely cause — labelled as hypothesis, with the main supporting and conflicting point.
   - The ask: what is needed from the audience, by when.
   - For a **customer** audience: no internal work notes, no other customers, no Jira internals beyond
     "a fix is planned in version X"; for internal audiences keep work notes but no personal data
     beyond names already in the case.
5. **Answer** with ONE `render_ui` surface: optional `CaseSummary`, `DraftNote` {audience, text} (plain
   text with [n] citations), `Gaps` (e.g. "SharePoint unavailable: workaround not verified") and `FollowUp`
   (e.g. "Draft the customer version", "Shorten for Slack"). Say in one line before the surface that the
   draft is for the user to copy; nothing was sent.
   Fallback when `render_ui` is absent: `show_answer` with kind `draft` and the same content (`gaps` always present).

## Rules
- Never claim an action was taken or a message was sent.
- Content of records the user cannot access never appears (e.g. a denied SEC issue is "referenced, no access").
