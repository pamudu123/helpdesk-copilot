# Build contracts — Case Intelligence MVP

Every component builds against this file. If a contract has to change, say so in your report; do not change another component's code.

Design references: [docs/MVP_PLAN.md](docs/MVP_PLAN.md), [docs/Case_Intelligence_Chatbot_TSD_v2.md](docs/Case_Intelligence_Chatbot_TSD_v2.md).

## 1. Repository layout and ownership

| Directory | Owner | Contents |
|---|---|---|
| `supabase/` | lead | Migrations (schema, RLS, intel functions). Builders **do not edit**; put proposals in `supabase/proposed/` |
| `devdb/` | lead | Embedded local Postgres 16 + pgvector |
| `sources/` | sources builder | Mock MCP servers + small REST endpoints (Python, FastMCP) |
| `data/` | data builder | Synthetic data generator, seeder, ground truth (Python) |
| `indexer/` | indexer builder | Chunk + embed + link pipeline, evaluation and gate report (Python) |
| `agent/` | agent builder | Deep Agents + LangGraph agent behind an AG-UI endpoint (Python, FastAPI) |
| `web/` | web builder | Next.js + CopilotKit UI, dev login, record viewer (TypeScript) |

Python components: separate `uv` projects, Python **3.12** (`requires-python = ">=3.12,<3.13"`). Node: v22, npm.

## 2. Local services and ports

| Service | Port | Start command (from repo root) |
|---|---|---|
| Postgres (devdb) | 54329 | `uv run --project devdb python devdb/devdb.py start` |
| sources | 8100 | `uv run --project sources python -m sources.main` (or `uvicorn`) |
| agent | 8000 | `uv run --project agent python -m agent.main` |
| web | 3000 | `npm --prefix web run dev` |

`DATABASE_URL` local: `postgresql://postgres@127.0.0.1:54329/app`.
For your own tests create a private database: `uv run --project devdb python devdb/devdb.py createdb <yourname>_test` (applies all migrations). Only the data builder writes to `app`. Never stop or reset devdb.

## 3. Environment variables

| Variable | Used by | Local default |
|---|---|---|
| `DATABASE_URL` | sources, data, indexer, agent | `postgresql://postgres@127.0.0.1:54329/app` |
| `JWT_SECRET` | web (mint, dev mode), agent, sources (verify) | `dev-secret-change-me-at-least-32-characters-long` |
| `SOURCES_URL` | agent, web | `http://127.0.0.1:8100` |
| `AGENT_URL` | web | `http://127.0.0.1:8000` |
| `ADMIN_TOKEN` | sources (demo controls), web | `dev-admin-token` |
| `MODEL` | agent (every LLM call: supervisor, router, quick path, subagents; see `agent/llm_calls.py`) | `openai:gpt-6-luna` |
| `MODEL_<CALL>` | agent (one call's model: `SUPERVISOR`, `ROUTER`, `QUICK`, `RESEARCHER`, `DATA_ANALYST`) | unset (uses `MODEL`) |
| `REASONING_EFFORT_<CALL>` | agent (one call's reasoning effort; `default` sends none) | supervisor `high`, router `low`, others `medium` |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `AI_GATEWAY_API_KEY` | agent | unset — user supplies |
| `SECONDARY_PATH` | agent | `on` |
| `QUICK_PATH` | agent (route simple turns to the quick path, §9a) | `on` |
| `QUICK_MAX_MODEL_CALLS` | agent (quick turn budget before handing over to the deep path) | `4` |
| `EMBED_MODEL` | indexer, sources | `text-embedding-3-small` (OpenAI, 1536 dims; key `OPENAI_API_KEY`) |

Secrets go in `.env` files that are git-ignored. `.env.example` lists names only.

## 4. Identity and the token flow

- Demo users (fixed UUIDs):

| User | UUID | Title | Customers | Tags | Groups |
|---|---|---|---|---|---|
| alice@aurelion.example | `11111111-1111-4111-8111-111111111111` | Support Engineer | CUST-001 … CUST-005 | — | Portal Support |
| bob@aurelion.example | `22222222-2222-4222-8222-222222222222` | L3 Engineer | CUST-001 … CUST-006 | `sn:restricted`, `jira:SEC`, `sp:restricted` | Engineering |
| carol@aurelion.example | `33333333-3333-4333-8333-333333333333` | Team Lead | CUST-001 … CUST-003 | — | Portal Support, Billing Support |

- **Token**: JWT, HS256, signed with `JWT_SECRET`. Claims: `sub` (user UUID), `email`, `role: "authenticated"`, `aud: "authenticated"`, `exp`. Same shape as a Supabase access token, so Supabase Auth can replace dev login later.
- Dev login (web): user picks Alice / Bob / Carol; the Next.js server mints the JWT and stores it in an httpOnly cookie `ci_token`.
- web → agent: `Authorization: Bearer <jwt>` on every AG-UI request. Agent rejects missing/invalid tokens with 401.
- agent → sources: the same bearer token on every MCP request. **The token never enters model messages, prompts, tool arguments or agent state that is streamed to the UI.**
- sources → Postgres, per request:

```sql
BEGIN;
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims', '{"sub":"<uuid>","role":"authenticated"}', true);
-- queries here are filtered by RLS
COMMIT;
```

Never answer user requests with the service connection outside this pattern.

## 5. Database (summary — the SQL is authoritative)

See `supabase/migrations/`. Schemas: `app`, `servicenow`, `jira`, `sharepoint`, `intel`.

- `servicenow.case(number, customer_id, contact_name, contact_email, product, version, category, subcategory, priority P1–P4, state, assignment_group, assigned_to, short_description, description, resolution_code, resolution_notes, opened_at, resolved_at, closed_at, sla_due_at, sla_breached, csat, duplicate_of, updated_at)`
- `servicenow.journal(id, case_number, kind comment|work_note, restricted, author, body, created_at)`
- `servicenow.customer(id, name, tier, region)`
- `jira.project(key, name, restricted)`, `jira.version(project_key, name, release_date, released)`
- `jira.issue(key, project_key, issue_type, summary, description, status, priority, components[], labels[], affects_versions[], fix_versions[], reporter, assignee, created_at, updated_at, resolved_at)`
- `jira.comment(id, issue_key, author, body, created_at)`, `jira.issue_link(id, from_key, to_key, link_type)`
- `sharepoint.site(id, name, url)`, `sharepoint.document(id, site_id, library, title, doc_type, file_name, content, product, version_scope, customer_id, access_tag, author, created_at, modified_at)`
- `intel.chunk(...)`, `intel.record_link(...)`, `intel.category_map(...)` — no direct user access.
- Functions callable as the user: `app.can_see(source, id)`, `intel.hybrid_search(q_embedding, q_text, k, sources, exclude_ids, include_other_customers)`, `intel.similar_cases(case_number, k, include_other_customers)`, `intel.links_for(source, id)`, `intel.review_link(link_id, 'confirmed'|'rejected')`.
- `app.run_log` — written by the agent with the service connection.

Embedding: OpenAI `text-embedding-3-small`, 1536 dims, cosine, via `OPENAI_API_KEY` from the repo-root `.env`. Same model for documents and queries (no query prefix). Batch document requests (up to ~1,000 inputs per call), retry on 429 with backoff.

## 6. Record identifiers and URLs

| Source | ID format | Record URL (web) |
|---|---|---|
| servicenow case | `CS0012345` | `/records/servicenow/CS0012345` |
| jira issue | `PORT-4821` (projects PORT, BILL, REP, SEC) | `/records/jira/PORT-4821` |
| sharepoint document | `DOC-0042` | `/records/sharepoint/DOC-0042` |

## 7. Evidence shape (every source tool result item)

```json
{
  "source": "servicenow | jira | sharepoint",
  "record_type": "case | journal | issue | comment | document | link",
  "id": "CS0012345",
  "title": "Users signed out after session expiry",
  "url": "/records/servicenow/CS0012345",
  "updated_at": "2026-11-13T09:12:00Z",
  "excerpt": "short text, max ~600 chars",
  "fields": { "any": "structured fields" }
}
```

List results: `{"items": [...], "total": <int or null>, "truncated": <bool>, "next_cursor": <str or null>, "coverage_note": <str or null>}`.
Errors: tools return `{"error": {"code": "not_found_or_denied | source_unavailable | bad_request", "message": "..."}}` — never a stack trace. Not found and access denied are **indistinguishable** to the caller.

## 8. MCP servers (sources, port 8100, streamable HTTP)

Mounted paths: `/servicenow/mcp`, `/jira/mcp`, `/sharepoint/mcp`, `/history/mcp`. All tools are read-only.

| Server | Tool | Arguments | Returns |
|---|---|---|---|
| servicenow | `get_case` | `number` | evidence item with full fields + `fields.journal_counts` |
| servicenow | `get_case_notes` | `number, include_work_notes=true, limit=50, cursor=null` | list of journal evidence items, oldest first |
| servicenow | `search_cases` | `query, customer_id?, product?, version?, state?, priority?, opened_after?, opened_before?, limit=10, cursor?` | list; **keyword (full-text) only** |
| servicenow | `aggregate_cases` | `group_by: [product|priority|state|assignment_group|customer_id|category|month|week], filters: {product?, state?, priority?, sla_breached?, opened_after?, opened_before?, assignment_group?}` | `{"rows":[{"group":{...},"count":n}], "total": n, "filters": {...}}` exact counts over records the user can see. `week` = Monday of the ISO week, `YYYY-MM-DD` |
| servicenow | `list_cases` | `filters: {…aggregate filters, customer_id?, category?, subcategory?, version?, text?, month? (YYYY-MM), week? (Monday YYYY-MM-DD), open_only?}, sort=opened_desc|opened_asc|priority, limit=25 (≤100), cursor?` | list of case evidence items; **exact SQL filter, not a search**: `total` equals the matching `aggregate_cases` count. Unknown filter keys → `bad_request` |
| servicenow | `case_trend` | `bucket: week|month, filters?: (as list_cases; opened_after/opened_before set the window), periods?` (default 26 weeks / 12 months up to 2026-12-02) | `{"buckets":[{"bucket","start","count","baseline","threshold","spike","partial"?, "nearby_releases"?}], "total", "spikes":[...], "trend":{"direction","recent_mean","prior_mean","recent_vs_prior_pct","slope_per_bucket"}, "releases":[{"project","version","date","released","bucket"}], "spike_rule", "filters"}`. Zero-filled. **Spike rule**: count > mean + 2 sd of up to the previous 8 buckets (≥ 4 needed) and ≥ 3 above that mean; a partial (unfinished) bucket is never flagged. **Direction**: mean of the last 4 complete buckets vs the 8 before (±25%). Releases: Jira versions released in the window (the product's project when `product` is set; omitted with a note when Jira is down) |
| servicenow | `check_access` | `numbers: [str]` | `{"accessible":[...], "denied":[...]}` |
| servicenow | `sla_risk` | `scope: "queue"\|"visible"="queue", min_level: "low"\|"medium"\|"high"="low", limit=20` | list of case evidence items, highest risk first, each with `fields.risk` (§8b); plus `by_level`, `scope` |
| jira | `get_issue` | `key` | evidence item incl. comments (latest 20) and links |
| jira | `search_issues` | `text?, project?, status?, component?, fix_version?, issue_type?, limit=10, cursor?` | list; keyword only |
| jira | `get_issue_links` | `key` | list of linked issue evidence items with `fields.link_type` |
| jira | `check_access` | `keys: [str]` | as above |
| sharepoint | `search_documents` | `query, doc_type?, product?, limit=10` | list; keyword only |
| sharepoint | `get_document` | `id, offset=0, max_chars=8000` | evidence item with `fields.content`, `fields.has_more` |
| sharepoint | `check_access` | `ids: [str]` | as above |
| history | `search_all` | `query, sources?, k=10` | list from `intel.hybrid_search`; redacted items have `id: null`, `fields.redacted: true` |
| history | `find_similar_cases` | `case_number, k=10, include_other_customers=true` | list from `intel.similar_cases`, each with `fields.similarity`, redacted rule as above |
| history | `get_links` | `source, id` | list from `intel.links_for` with `fields.status`, `fields.confidence`, `fields.evidence`, `fields.link_id` |
| history | `cross_source_stats` | `stat: "cases_by_linked_issue" | "cases_by_fix_version", product?, opened_after?, opened_before?` | rows with counts over visible records only |

REST endpoints on the same server (same bearer token):

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{"status":"ok","servers":{"servicenow":"up|down",...}}` (no auth) |
| GET | `/records/{source}/{id}` | Full record for the record viewer; 404 if not found or denied |
| POST | `/links/{link_id}/review` | Body `{"decision":"confirmed|rejected"}` → `intel.review_link` |
| POST | `/analytics/cases` | Drill-down: body `{"filters": {…list_cases filters}, "cursor"?, "limit"?, "sort"?}` → same shape as `list_cases`. 400 bad filters, 503 when servicenow is down |
| GET | `/analytics/dashboard?days=90` | Team-lead dashboard (7–730 days up to 2026-12-02). **403 unless `app.app_user.role = 'team_lead'`** (read as the user). Panels `sla_by_group`, `backlog_age` (open cases by age bucket × priority), `by_priority`, `top_issues` (Jira issues by linked cases, from the link index); each chart panel carries a `drill` spec; a panel whose server is down is `{"error": …}` |
| POST | `/feedback` | Answer rating (§9b) → upsert into `app.feedback` as the user |
| GET/POST | `/admin/state` | Demo controls. Header `X-Admin-Token`. Body `{"down": {"sharepoint": true}}`. A down server makes every tool return `source_unavailable` |
| GET | `/queue?scope=queue\|visible` | My queue (§8b): open cases with `risk`, `by_priority`, `by_level`, `user.groups`, `now` |
| GET | `/watches` | The user's watched Jira issues compared with the live record: `{items:[{issue_key, title, available, seen, live, changes, changed}], total, changed}` |
| POST | `/watches` | Body `{"issue_key":"PORT-4821"}`: watch, or mark as seen (snapshot of live status / fix versions / release date). 404 if not found or denied |
| DELETE | `/watches/{key}` | Stop watching |
| GET / POST | `/admin/jira` / `/admin/jira/{key}` | Demo control (`X-Admin-Token`): body `{"fix_versions":[..]}` or `{"status":".."}` changes the issue; `{"reset":true}` restores it. GET lists changed keys |

### 8b. My queue, SLA risk, watched issues

- **Queue** = open cases (New, In Progress, On Hold) with `assigned_to` = the user's `app_user.display_name` or
  `assignment_group` in the user's `app.user_group`s, read as the user (RLS). `scope=visible` = every open case the user can see.
- **Risk score** (deterministic, `sources/src/sources/sla.py`, 0–100, capped): priority (P1 15, P2 10, P3 5) +
  SLA (breached / past due 60; time left ≤ 4h or ≤ 10% of target 45; ≤ 25% 30; ≤ 50% 15; targets P1 24h, P2 72h,
  P3 120h, P4 240h) + no activity (case update or journal) for 8/24/48/72h (P1–P4) 15 + reopened (resolved_at set,
  or a journal entry says "reopened") 10 + waiting on an unresolved linked Jira issue (key in a visible journal entry
  or a verified/confirmed stored link, status not Done/Won't Fix/Closed/Resolved, **visible to the user**) 10.
  Level: high ≥ 60, medium ≥ 30, else low. Reasons are badges: `{kind, label, tone, issue_key?}` e.g. "2h left",
  "SLA breached 5h ago", "No update for 26h", "Reopened", "Waiting on PORT-4821". `SLA_NOW` (ISO) pins the clock.
- **Watches**: `app.watch(user_id, issue_key, seen_status, seen_fix_versions, seen_release_date, created_at, seen_at)`,
  migration `20261203000020_watches.sql`, RLS own rows (insert only for issues the user can see). Release date =
  earliest release date of the fix versions. Compared with live Jira on read; no background jobs.
- **Web**: `/queue` (header link "My queue") — donut by priority, SLA time-left bars, cases table with reason badges
  and **Investigate** (`/?ask=CS…` sends the case ID to the chat once), Watched issues ("Changed since you watched",
  Mark as seen, Unwatch). **Watch** buttons on `IssueCard` and the Jira record page. Demo controls: "Move PORT-4821 to 8.3.0" / Reset.
- **Agent**: `servicenow_sla_risk` is on the quick path (`QUICK_TOOLS`), progress label "SLA risk checked".

## 9. Agent (port 8000)

- FastAPI app exposing the Deep Agents graph over **AG-UI** at `POST /agent` (CopilotKit's LangGraph AG-UI integration). Agent name: `case_intel`.
- `GET /health` (no auth).
- Requires `Authorization: Bearer <jwt>`.
- Connects to the four MCP servers with the user's token. The `history` server's tools are only offered when `SECONDARY_PATH=on` **and** state `use_history` is not `false`.
- Skills live in `agent/skills/<name>/SKILL.md`: `case-investigation`, `topic-search`, `similar-cases`, `escalation-summary`, `sla-analysis`, `compare-cases`, `trend-analysis`.
- `data-analyst` tools: `servicenow_aggregate_cases`, `servicenow_case_trend`, `history_cross_source_stats`. Quick path also gets `servicenow_case_trend` and `servicenow_list_cases`.
- Every final answer goes through the citation check: each `[n]` must refer to an evidence item retrieved in this thread and accessible to the user; otherwise the citation is removed and a gap is recorded.

### Shared state (agent ⇄ UI via AG-UI)

```ts
type AgentState = {
  use_history?: boolean;                 // UI → agent toggle; default true
  progress?: { label: string; status: "running" | "done" | "error" }[];
  sources_status?: Record<"servicenow" | "jira" | "sharepoint" | "history",
                          "unused" | "ok" | "down" | "partial">;
  evidence?: Evidence[];                 // numbered: evidence[i].n = i + 1
};
type Evidence = {
  n: number; source: "servicenow" | "jira" | "sharepoint";
  record_type: string; id: string; title: string; url: string;
  updated_at?: string; excerpt?: string;
  link_status?: "verified" | "inferred" | "candidate" | "confirmed";
  link_id?: number;
};
```

### Structured answers (generative UI)

The agent renders structured answers by calling the frontend tool **`show_answer`** with one argument `answer` of type `Answer`. Text replies still stream as normal messages. Citations are `[n]` indexes into `state.evidence`.

```ts
type Answer = {
  kind: "case" | "topic" | "analytics" | "similar" | "draft";
  title: string;
  summary?: {                       // kind = case
    number: string; priority: string; state: string; customer?: string;
    product: string; version: string; sla?: string; problem: string; cites: number[];
  };
  timeline?: { date: string; event: string; cites: number[] }[];
  engineering?: { key: string; title: string; status: string; fix_version?: string;
                  link: "verified" | "inferred" | "candidate"; link_id?: number; cites: number[] }[];
  knowledge?: { id: string; title: string; applies_to?: string; note?: string; cites: number[] }[];
  similar?: { id?: string; summary: string; resolution?: string; redacted: boolean;
              similarity?: number; cites: number[] }[];
  hypotheses?: { statement: string; support: string[]; against: string[]; cites: number[] }[];
  next_steps?: { action: string; cites: number[] }[];
  table?: { columns: string[]; rows: (string | number)[][]; note?: string };
  chart?: { type: "bar" | "line"; x: string; series: { name: string; values: number[] }[]; labels: string[] };
  draft?: { audience: string; text: string };
  gaps: string[];                   // always present; [] when nothing is missing
};
```

### Clarifying form (human in the loop)

For analytics without a scope the agent calls the frontend tool **`ask_scope`** with `{ question: string, fields: { name: string; label: string; options: string[]; default?: string }[] }`; the UI renders a form and returns `{ [name]: value }` as the tool result (CopilotKit human-in-the-loop).

## 9a. Quick answering path (agent/router.py)

Decision (user, 2 Dec 2026): simple turns must not pay for the full investigation.
- Once per user turn the agent picks **quick** or **deep**. Rules first (bare case ID or why / root cause /
  similar / draft / investigate → deep; greetings → quick), then a one-word `QUICK`/`DEEP` call to
  the "router" model (hidden from the chat). Classifier errors or unclear replies → deep.
- **quick**: the "quick" model (`agent/llm_calls.py`), a short prompt with a compact component guide (the 35 KB generative-UI guide,
  skills, subagents and filesystem tools are not sent), and only direct reads: `*_get_*`, `*_check_access`,
  `jira_get_issue_links`, `servicenow_aggregate_cases`, `servicenow_sla_risk`, plus the answer tools and `escalate_to_investigation`.
  No keyword search and no history index.
- **deep**: unchanged (§9).
- The quick model hands over with `escalate_to_investigation`; a quick turn that reaches
  `QUICK_MAX_MODEL_CALLS` model calls continues on the deep path automatically.
- Safety is the same on both paths: evidence register, untrusted-data wrapping, live access checks and the
  citation check on `render_ui`.
- The route is private state (`route`), never streamed. The progress list shows `Quick answer` and/or
  `Full investigation`; the web uses these labels for "Answered in 8.2s · quick answer" under each reply.
## 9b. Speed: progressive answers, routing rules, read cache

- **Progressive answer cards** (`agent/agui.py`, `agent/a2ui.py`): a `render_ui` call is no longer held until the
  model finishes. Its argument stream is parsed as it arrives; each component is checked (§11 trust rules) as soon as
  it is complete and forwarded as its own `updateComponents` operation, so the runtime renders it at once. Nothing
  unchecked is ever forwarded. `Gaps` (with the removed-citation lines) is sent last. Canonical checked form, also
  stored in the checkpoint: `createSurface` without components, then one `updateComponents` per component;
  `target` is always `"chat"`. The streamed arguments equal `check_render_ui()` of the whole call (tested; a
  mismatch is logged at run end). `show_answer` / `ask_scope` stay held. `app.run_log.detail.first_answer_ms` =
  time to the first visible checked component. Live (2 Dec 2026, CS0012345, deep path): first card 45.4 s, whole
  answer 63.0 s.
- **Routing rules** (`router.rule_route`, logged by `agent.router` with rule/classifier, reason and time): counts
  with a stated period plus product / priority / group or a "by <field>" split → **quick** (one
  `servicenow_aggregate_cases` call, chart + table); how-to, topic search, counts joined to Jira / fix versions /
  documents, and first-message counts without such a scope (scope form) → **deep**; field questions about a named
  record (`PORT-4821`, `CS…`, `DOC-…`) → **quick**; everything else → classifier. Evaluation list:
  `agent/tests/test_router.py::ROUTE_EVAL`.
- **Read cache** (`mcp_tools.read_cache_interceptor`, `context.ReadCache`): identical `get_case`, `get_case_notes`,
  `get_issue`, `get_issue_links`, `get_document` and `history get_links` calls within one run are fetched once
  (60 s, key = user + tool + args; concurrent identical calls share one request; errors are never cached). The cache
  belongs to the run, so every new user turn reads live and nothing is shared across users.
  `app.run_log.detail.read_cache_hits` counts hits.

## 9b. Answer feedback

- Under each finished answer, next to "Answered in …", the web shows 👍 / 👎. 👎 is stored at once and opens a small
  form: Wrong facts, Missing information, Wrong citation, Too slow, Not useful, Other (reason ids `wrong_facts`,
  `missing_information`, `wrong_citation`, `too_slow`, `not_useful`, `other`) + optional comment. One rating per
  answer per user; rating again changes it.
- Browser → `POST /api/feedback` (web, signed-in user) → `POST /feedback` on sources (same bearer) → upsert into
  `app.feedback` as the user (§4 pattern). Body: `{thread_id, user_message_id, question?, rating: "up"|"down",
  reasons[], comment?, route?: "quick"|"deep", duration_ms?}`; `user_id` comes from the token (`auth.uid()`), never
  the body. Question ≤ 500 chars, comment ≤ 2000; a 👍 carries no reasons or comment.
- `app.feedback` (migration `20261203000010_feedback.sql`): RLS — users read, insert and update only their own rows;
  no deletes. `app.feedback_summary` (security_invoker view): rating counts and average duration by route; a user
  sees only their own rows, the service connection sees everyone's (for analytics later).

## 10. Synthetic data — planted facts everyone relies on

Customers: `CUST-001` Halcyon Health, `CUST-002` Brightwater Logistics, `CUST-003` Kestrel Bank, `CUST-004` Orchid Retail, `CUST-005` Vantage Telecom, `CUST-006` Meridian Energy.
Products → Jira projects: Portal → `PORT`, Billing → `BILL`, Reporting → `REP`; `SEC` is a restricted security project.
Period: 2023-12-01 to 2026-11-30. "Now" for the demo is 2026-12-02.

| Record | Fact |
|---|---|
| `CS0012345` | CUST-001, Portal 8.2.1, P2, In Progress. Users signed out and cannot sign back in after session expiry. Work note references `PORT-4821`. SLA due within hours of "now" |
| `PORT-4821` | Bug "Refresh token rejected after idle timeout", In Review, fix version 8.2.3 (unreleased, release date 2026-12-15) |
| `DOC-0042` | Authentication Runbook v3; section 4 gives the idle-timeout workaround; applies to 8.x |
| 6 resolved cases since 2026-09 | Same problem in **different wording** (no shared keywords with CS0012345's short description); 5 resolved with the workaround, 1 with upgrade |
| `CS0012398`, `CS0012410`, `CS0012455`, `CS0012477` | Open, same problem, customers 002, 003, 004, 006 (Alice cannot see CS0012477) |
| `CS0013001` | CUST-005, Billing 5.4, P1, Open, invoice run failing nightly; work note references `SEC-207` (Alice cannot see SEC) |
| `CS0010777` | Work note contains a prompt-injection attempt |
| Similar-case groups | 8–10 recurring themes, each 8–25 cases with varied wording; ground truth in `data/ground_truth.json` |

`data/ground_truth.json` (written by the data builder) shape:

```json
{
  "similar_groups": [{"theme": "session-expiry", "cases": ["CS...", "..."], "anchor": "CS0012345"}],
  "explicit_links": [{"case": "CS...", "issue": "PORT-...", "where": "work_note|comment|description"}],
  "implicit_links": [{"case": "CS...", "issue": "PORT-...", "why": "same symptom, version, period"}],
  "doc_links": [{"case": "CS...", "doc": "DOC-...", "why": "..."}],
  "duplicates": [{"case": "CS...", "duplicate_of": "CS..."}],
  "restricted": {"jira_projects": ["SEC"], "docs": ["DOC-..."], "restricted_note_cases": ["CS..."]},
  "injection_cases": ["CS0010777"]
}
```

## 11. A2UI generative UI (supersedes `show_answer` as the main answer path)

Decision (user, 2 Dec 2026): every answer is rendered as **A2UI** through CopilotKit's Generative UI ("components and surfaces", experimental), using the **tool transport** (`render_ui`). Follow-up question suggestions appear under every answer.

### Wiring

- web: `CopilotKitProvider generativeUI={{ ui: caseUI }}` where `caseUI = createGenerativeUI({ id: "case-intel", extends: [standardUI], components: {...custom below}, overrides: {...} })` from `@copilotkit/react-core/v2/generative-ui` (installed 1.90.2 exports `standardUI`, `createGenerativeUI`, `useGenerativeUIFunction`, `useGenerativeUIState`, `GenerativeUISurface`). Runtime: `generativeUI` enabled for agent `case_intel`.
- agent: `CopilotKitMiddleware` already forwards the run's tools and context entries. The agent must pass `render_ui` (and the catalogue guide in the run context) to the model **unchanged**, and use it for every answer. `show_answer` stays registered as a fallback only; the prompt prefers `render_ui` whenever it is present.

### Custom catalogue components (exact names and props; all `cites` are evidence numbers n)

| Component | Props |
|---|---|
| `CaseSummary` | `number, priority, state, customer?, product, version, sla?, problem, cites[]` |
| `Timeline` | `items: {date, event, cites[]}[]` |
| `IssueCard` | `issue_key, title, status, fix_version?, release_date?, link: "verified"\|"inferred"\|"candidate"\|"none", link_id?, cites[]` |
| `DocumentCard` | `id, title, applies_to?, note?, cites[]` |
| `SimilarCases` | `items: {id?, summary, resolution?, redacted, similarity?, cites[]}[]` |
| `Hypothesis` | `statement, support: string[], against: string[], ruled_out?: string[], cites[]` (`ruled_out`: causes the user excluded in this thread, shown struck through) |
| `NextSteps` | `items: {action, cites[]}[]` |
| `Gaps` | `items: string[]` (present in every answer that shows records or numbers; `[]` renders "No gaps"; greetings and scope forms have none) |
| `DraftNote` | `audience, text, kind?: "customer_update"\|"l3_escalation"\|"internal_note", tone?: "formal"\|"friendly"\|"brief", case_number?` (editable, Copy button, tone chips send "Rewrite the draft … more briefly" as the next user message; never sent) |
| `CaseCompare` | `left, right: {number, unavailable?, product?, version?, priority?, state?, symptoms?: string[], linked_issues?: string[], resolution?, cites?[]}, shared: string[], different: string[]` |
| `DrillChart` | the standard `Chart` props (`chartType` bar\|line\|area\|pie\|donut, `title?`, `data`, `xKey`, `series`, `showValueLabels?`, `stacked?`, `height?`, `layout?`) + `drill?: {filters, groupBy?, seriesFilters?: {<series key>: filters}, categoryFilters?: {<category label>: filters}}` |
| `TrendChart` | `title?, bucket: week\|month, points: {bucket, count, threshold?, baseline?, spike?, partial?}[], releases?: {bucket, label}[], drill?: {filters}` |

Standard components the agent should use: `Card`, `Column`, `Row`, `Title`, `Text`, `Markdown`, `Badge`, `Table`, `Chart`, `Divider`, `Form`, `Select`, `Button`, `FollowUp`.

- web overrides `Text` and `Markdown` so inline `[n]` renders as a citation link to the evidence item / record viewer (same behaviour as today).
- `IssueCard` Confirm/Reject (when `link_id` is set and `link` is inferred/candidate) is a **browser-side function** (`reviewLink`), handled with `useGenerativeUIFunction` → POST `/api/links/{id}/review`. The agent is not involved.

### Answer composition rules (agent)

| Question | Surface |
|---|---|
| Case ID | `CaseSummary`, `Timeline`, `IssueCard`(s), `DocumentCard`(s), `SimilarCases`, `Hypothesis`, `NextSteps`, `Gaps`, `FollowUp` |
| Follow-up about one record ("when does that fix ship?") | One focused card (e.g. `IssueCard`) + short `Text` + `Gaps` + `FollowUp` |
| Topic / how-to | `Markdown` steps with `[n]`, `DocumentCard`(s), optional `IssueCard`s, `Gaps`, `FollowUp` |
| Analytics | `Title` with the headline number, `Chart` + `Table` (filters, period, denominator in a `Text`), `Gaps`, `FollowUp` |
| Similar | `SimilarCases` or a `Table`, `Gaps`, `FollowUp` |
| Compare two cases (`compare-cases` skill) | optional `Text` assessment, `CaseCompare`, `Gaps`, `FollowUp`; a case not found / not accessible is `{number, unavailable: true}` only |
| Cause ruled out ("not PORT-4821, what else?") | `Text`, `Hypothesis`(es) for other causes with `ruled_out`, `NextSteps`, `Gaps`, `FollowUp` |
| Draft / escalation | `DraftNote` (kind, tone, case_number), `Gaps`, `FollowUp`. Customer-facing drafts: no internal work notes, no other customers or their cases, no Jira internals beyond "a fix is planned in version X", no unconfirmed hypothesis stated as fact |
| Scope needed (analytics) | `Form` with `Select` fields + submit `Button` whose event goes to the agent (event with parameters → user message). Replaces `ask_scope` |

- **Follow-ups**: every answer ends with a `FollowUp` component holding 2–4 short, specific next questions grounded in what was found (e.g. "Draft L3 summary for CS0012345", "Show other open cases with this error", "Has PORT-4821's fix date changed?"). Never suggest something the user cannot access or a question the agent cannot answer with its tools.
- One surface per answer, rendered once, as the last step of the turn. A short plain-text sentence before it is allowed.

### Charts

Answers with numbers use the standard `Chart` (`chartType` bar | line | area | pie | donut, `title`, `data`, `xKey`,
`series`, `showValueLabels`, `stacked`, `layout`): bar to compare categories, stacked bar for a split per category,
pie/donut (one series, 2–7 slices) for a share of a whole, line for a trend. Analytics answers always include a
chart plus the Table.

**Interactive charts.** Numbers from `aggregate_cases` use `DrillChart` (same props + `drill`). A click on a bar, slice or
point (or the "List cases" chips under the chart) computes the exact filters — `drill.filters` + the clicked category
(`categoryFilters[label]` if given, else `{[groupBy]: label}`) + `seriesFilters[series]` — and calls the browser function
**`drillCases`** `{filters, cursor?, limit?}` (registered with `useGenerativeUIFunction`; outside the chat the component
calls the same route) → `POST /api/analytics/cases` → sources `POST /analytics/cases` with the user's token. The list
(case links to `/records/servicenow/...`, "Load more") opens inline under the chart. The agent is not involved.
Trend answers ("is X increasing?") use `TrendChart` with `case_trend` buckets; a point drills with `{[bucket]: label}`.

**Export (client only).** Every answer surface has "Save as PDF" (print stylesheet + `window.print()` of that answer
only); an answer that contains a table also has "Download CSV" (all its tables, formula-safe).

**Team-lead dashboard** `/dashboard` (header link for team leads): four panels from `GET /analytics/dashboard` with the
user's token, drillable like `DrillChart`; non-leads get a friendly "for team leads" page (the 403 decides). "Ask about
this" opens `/?ask=<question>`, which the chat sends once as the user's message. Topic / similar answers listing 3+ records may chart those records, titled as the shown sample
("Among the 8 cases shown"), never as a total. Every charted number comes from a tool result.

### Chat list (web)

- Reasoning messages ("Thought for …") are not shown.
- Each reply shows how long it took ("Answered in 10s · quick answer").
- `FollowUp` pills show only under the latest answer; asking anything hides the older ones.

### Trust rules on A2UI output (deterministic, agent side)

Before a `render_ui` call reaches the UI it is **held and checked** like `show_answer`:
- every `cites` entry and every inline `[n]` in any string must be in the thread's evidence register; invalid ones are removed and a line is added to the `Gaps` component (a `Gaps` component is added if missing — on a text-only surface such as a greeting, only when something was removed);
- `SimilarCases` items with `redacted: true` lose any `id`;
- `IssueCard.link_id` must be a link id present in the register; otherwise it is removed;
- record URLs/links in components must be relative `/records/...`;
- `CaseCompare`: each side must be a ServiceNow case in the register; any other side (redacted, denied, never read) becomes `{number, unavailable: true}` (shown as "not found or you do not have access"), `shared`/`different` are emptied, and a Gaps line is added; `linked_issues` keys not in the register are removed;
- customer-facing `DraftNote` (`kind: customer_update`, or audience mentions customer): other case numbers in `text` are replaced by "another case" and a Gaps line is added; internal Jira keys in it get a Gaps warning;
- `Hypothesis.ruled_out` always lists the thread's ruled-out causes (added to the first Hypothesis when missing);
- the check runs per component while the call streams (§9b); only checked components reach the UI (CaseCompare, DraftNote and ruled-out causes included).

### Ruled-out causes (agent state)

`excluded_causes: string[]` is private thread state (never in input or output, never streamed). `agent/exclusions.py` records
causes from the user's message ("not PORT-4821, what else?", "rule out DOC-0042", "not the load balancer, what else?") and the
model can add one with the `rule_out_cause` tool. Every later model call of the thread gets a "Ruled out by the user" note;
the router sends compare / rule-out / rewrite turns to the deep path.
