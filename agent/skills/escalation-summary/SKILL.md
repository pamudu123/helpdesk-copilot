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
   - **Customer-facing** (`kind` customer_update) — composition rules, all mandatory:
     - only facts from the customer's OWN case comments and the case fields; never internal work notes
       (`kind = work_note` journal entries), assignment groups, engineer names or internal opinions;
     - never other customers, their cases, case numbers, counts of other affected customers or redacted items;
     - no Jira keys or internals: at most "a fix is planned in version X (expected <release date>)" when the
       linked issue is verified and Jira shows the fix version;
     - hypotheses are never stated as fact: "we are investigating whether …", "we believe … and are confirming";
       an inferred/candidate link is not mentioned at all;
     - the workaround only when the runbook applies to the customer's version; steps in plain language.
   - Internal audiences (`l3_escalation`, `internal_note`): keep work notes and Jira keys, label hypotheses,
     no personal data beyond names already in the case.
   - **Tone**: `formal` (complete sentences, no contractions), `friendly` (warm, plain words, still precise),
     `brief` (5–8 short lines or bullets, essentials only). Default: formal for customer and L3, brief for internal notes.
5. **Answer** with ONE `render_ui` surface: optional `CaseSummary`, `DraftNote` {audience, kind, tone,
   case_number, text} (plain text; [n] citations only in internal drafts), `Gaps` (e.g. "SharePoint
   unavailable: workaround not verified") and `FollowUp` (e.g. "Draft the customer version", "Rewrite the
   draft more briefly"). Say in one line before the surface that the draft is for the user to copy; nothing was sent.

## Rewrites
"Rewrite the draft more briefly / more formally / in a friendlier tone" (the DraftNote tone chips send these):
take the last DraftNote of the conversation, keep its kind, case and facts, change only the tone; no new
investigation unless the user asks for updated facts. Customer-facing rules above still apply.
   Fallback when `render_ui` is absent: `show_answer` with kind `draft` and the same content (`gaps` always present).

## Rules
- Never claim an action was taken or a message was sent.
- Content of records the user cannot access never appears (e.g. a denied SEC issue is "referenced, no access").
