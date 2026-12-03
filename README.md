# Case Intelligence Chatbot — MVP

A working demonstration of the design in [docs/Case_Intelligence_Chatbot_TSD_v2.md](docs/Case_Intelligence_Chatbot_TSD_v2.md): a standalone chatbot that investigates support cases across mock ServiceNow, Jira and SharePoint, reached only through MCP servers.

Stack: Next.js + CopilotKit → AG-UI → Deep Agents (LangGraph) → MCP servers → Postgres with row-level security and pgvector. Models: OpenAI `gpt-6-luna` for every LLM call (supervisor at high reasoning effort), `text-embedding-3-small` (embeddings). Every LLM call with its model and reasoning effort is listed in [agent/llm_calls.py](agent/llm_calls.py) and at `GET /llm-calls` on the agent. Shared contracts: [CONTRACTS.md](CONTRACTS.md).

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
