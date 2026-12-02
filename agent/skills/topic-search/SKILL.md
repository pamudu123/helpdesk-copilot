---
name: topic-search
description: Answer open "how do we…" / "what do we know about…" questions by searching ServiceNow, Jira and SharePoint in parallel, deduplicating, and returning a cited topic answer grouped by source with version applicability.
---

# Topic and knowledge search

Use for questions that name a topic, symptom, feature or error rather than one record.

## Procedure

1. **Plan keywords.** Live search is keyword-only. Prepare 2 phrasings: the user's words and a
   rewording with synonyms (e.g. "signed out" / "session expired" / "token refresh"). Detect product
   (Portal/Billing/Reporting) and version if stated.
2. **Search in parallel (one step):**
   - `sharepoint_search_documents(query, product?)` — runbooks, release notes, designs;
   - `servicenow_search_cases(query, product?, state="Resolved")` — how it was solved before;
   - `jira_search_issues(text, project?)` — known defects and fixes;
   - if the history index is AVAILABLE: `history_search_all(query, k=10)` (semantic; catches different wording).
3. **Second phrasing** only for sources that returned < 3 relevant items.
4. **Confirm index candidates** with the matching `*_check_access` tool before citing them.
5. **Read the best 1–3 documents** (`sharepoint_get_document`) to extract the actual steps and the
   version scope. Read a resolved case (`servicenow_get_case`) only if its resolution notes are needed.
6. **Deduplicate**: the same fix described in a document, a Jira issue and cases is one finding with several cites.
7. **Answer** with `show_answer`, `kind: "topic"`:
   - `title`: one-line answer;
   - `knowledge`: documents with `applies_to` (version scope) and `note` (the steps or section);
   - `engineering`: related Jira issues (status, fix version, link `inferred` unless a case references it);
   - `similar`: resolved cases with their resolution (other customers redacted);
   - `next_steps`: concrete steps, each cited;
   - `gaps`: sources that failed, truncated results, "guidance found only for 8.x", etc.

## Rules
- "How many…" inside a topic question → do not count search hits; use `servicenow_aggregate_cases`
  or hand to the `data-analyst` subagent.
- If nothing relevant is found: say so, list the searches run (sources + keywords), and offer a
  similar-case search or a narrower question.
- Outside Aurelion's data → say it is out of scope.
