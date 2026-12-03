# Case Intelligence Chatbot — MVP

A working demonstration of the design in [docs/Case_Intelligence_Chatbot_TSD_v2.md](docs/Case_Intelligence_Chatbot_TSD_v2.md): a standalone chatbot that investigates support cases across mock ServiceNow, Jira and SharePoint, reached only through MCP servers.

Stack: Next.js + CopilotKit → AG-UI → Deep Agents (LangGraph) → MCP servers → Postgres with row-level security and pgvector. Models: OpenAI `gpt-6-luna` for every LLM call (supervisor at high reasoning effort), `text-embedding-3-small` (embeddings). Every LLM call with its model and reasoning effort is listed in [agent/llm_calls.py](agent/llm_calls.py) and at `GET /llm-calls` on the agent. Shared contracts: [CONTRACTS.md](CONTRACTS.md).

Live demo: https://helpdesk-copilot-three.vercel.app (dev sign-in with demo users).

## Features

All screenshots use the synthetic demo data in `data/` and the demo users `alice@`, `bob@` and `carol@aurelion.example`. Each user sees different customers and restricted records; row-level security in Postgres enforces this.

### Case investigation with cited answer cards

Type a case number and the agent reads the case, its journal, linked Jira issues, SharePoint runbooks and similar past cases, then answers in cards: case summary, timeline, engineering status, knowledge, similar cases. Every claim carries a citation (`[1]`, `[2]`, …) to a record in the Evidence list, and the side panel shows which sources were used and each step of the run.

![Investigation of CS0012345: case summary, timeline, engineering and knowledge cards with citations](docs/images/readme/investigation.png)

The same answer separates a **hypothesis** (with supporting and contrary evidence) from facts, lists next steps, and states its **gaps**: what it could not check or confirm. Suggested follow-ups appear as chips.

![Likely cause, next steps and gaps for CS0012345](docs/images/readme/investigation-hypothesis.png)

### Quick path for simple questions

Follow-ups, lookups of named records and exact counts skip the full investigation: a short prompt at medium reasoning effort answers in seconds. Each reply shows how long it took and which path it took.

![Quick answer: who is assigned to CS0012398, answered in 9.7 s](docs/images/readme/quick-path.png)

### Answer skills: drafts, case comparison, ruling out a cause

| Draft a customer update | Compare two cases |
|---|---|
| ![Customer update draft for CS0012345 with tone chips and copy button](docs/images/readme/draft.png) | ![Side-by-side comparison of CS0012345 and CS0012398: shared and different facts](docs/images/readme/compare.png) |
| Drafts are copy-only: nothing is sent or written to any system. Tone chips rewrite it shorter, more formal or friendlier. | Shared and different facts, each cited, and an assessment of whether they are the same underlying issue. |

**Rule out a hypothesis.** Asking to rule out a database problem marks it as ruled out and re-weighs the remaining hypotheses.

![Hypotheses with "Database problem" ruled out](docs/images/readme/rule-out.png)

### Analytics with charts and drill-down

Aggregate questions ask for scope when it is unclear, then answer with a chart and a table computed by the source system (not by the model), with CSV and PDF export.

| Scope check | Chart answer |
|---|---|
| ![Clarifying form asking which product to include](docs/images/readme/scope-form.png) | ![Bar chart of cases and SLA breaches by product, with a table](docs/images/readme/analytics-chart.png) |

### Team lead dashboard

Carol (team lead) gets a dashboard for her groups: SLA breaches by group, backlog age, top recurring issues and cases by priority. Click a bar or a "List cases" chip to drill down to the cases behind a number. "Ask about this" hands the chart to the chat.

![Team lead dashboard with the Portal Support breached cases drilled down](docs/images/readme/dashboard.png)

### My queue and SLA risk

Each engineer sees open cases for themselves and their groups, ranked by SLA risk, with the reason for each flag (breached, no recent update, waiting on a Jira fix), plus the Jira issues they watch.

![My queue for Alice: priority donut, SLA time left, risk-ranked cases](docs/images/readme/my-queue.png)

### Answer feedback

Thumbs up or down under every answer. Thumbs down asks what was wrong. Feedback is stored per user under row-level security.

![Thumbs-down feedback form under a quick answer](docs/images/readme/feedback.png)

### Record viewer and per-user access

Citations open the source record as the signed-in user can see it. The three demo users have different customers and restricted records. For example, Alice cannot see the restricted Jira `SEC` project that Bob can.

| Record viewer | Dev sign-in |
|---|---|
| ![ServiceNow record viewer for CS0012345: fields, description, journal](docs/images/readme/record-viewer.png) | ![Dev sign-in with Alice, Bob and Carol](docs/images/readme/login.png) |

## Parts

| Directory | What it is | Tests |
|---|---|---|
| `sources/` | Four mock MCP servers (servicenow, jira, sharepoint, history) + record/link/admin endpoints, port 8100 | `cd sources && uv run pytest -q` |
| `agent/` | Deep Agents agent over AG-UI, skills, subagents, evidence register, citation check, port 8000 | `uv run --project agent pytest agent/tests -q` |
| `web/` | Next.js + CopilotKit UI, dev login, answer cards, record viewer, demo controls, port 3000 | `npm --prefix web test` |
| `data/` | Deterministic synthetic data + `ground_truth.json` | `uv run --project data pytest data/tests -q` |
| `indexer/` | Masking, chunking, embeddings, link pipeline, gate evaluation | `cd indexer && uv run pytest -q` |
| `devdb/` | Embedded local Postgres 16 + pgvector (stand-in for Supabase) | — |
| `supabase/` | Migrations: schema, RLS, intel search functions | — |

## Run locally

Requires `uv`, Node 22, and an OpenAI key in the git-ignored repo-root `.env` (copy `.env.example`).

```powershell
uv run --project devdb python devdb/devdb.py start
```
```powershell
uv run --project data python -m data.seed
```
```powershell
cd indexer; uv run python -m indexer.index; uv run python -m indexer.link; cd ..
```
```powershell
uv run --project sources python -m sources.main
```
```powershell
uv run --project agent python -m agent.main
```
```powershell
npm --prefix web install; npm --prefix web run dev
```

Open http://localhost:3000, sign in as Alice (support engineer), Bob (L3 engineer) or Carol (team lead), and try `CS0012345`, `CS0013001`, or "What breached SLA last quarter?". Demo controls in the side panel take a source down.

Simple turns (follow-ups about records already found, lookups of named records, exact counts with a clear scope, greetings) take the **quick path** (short prompt, medium reasoning effort): typically 3–10 s instead of about a minute. Case IDs and "why / similar / draft" questions keep the full investigation. Each reply shows its time and path; set `QUICK_PATH=off` in `.env` to always use the full investigation. See CONTRACTS.md §9a.

Gate results: `indexer/reports/gates.md`.

## Not covered by the MVP

Real vendor MCP servers and delegated OAuth, Foundry hosting, Entra ID, private networking, three-year backfill and incremental sync, and the P2 use cases. See [docs/MVP_PLAN.md](docs/MVP_PLAN.md).
