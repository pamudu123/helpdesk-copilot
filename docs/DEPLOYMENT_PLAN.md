# Deployment plan — Supabase + Vercel

Status: 3 Dec 2026. Follows the hosting choice in [MVP_PLAN.md](MVP_PLAN.md) §2 (Vercel + Supabase, with a container fallback for the Python services).

## 1. Target shape

**One Vercel project, `helpdesk-copilot`, using [Vercel Services](https://vercel.com/docs/services) (Beta)**, defined in the repo-root [`vercel.json`](../vercel.json). The three parts build separately and always deploy together.

| Service | Root | Entry | Reachable from |
|---|---|---|---|
| `web` (Next.js 16 + CopilotKit) | `web/` | framework detected | the internet (only public service) |
| `agent` (FastAPI + Deep Agents, AG-UI) | `agent/` | `vercel_app:app`, `maxDuration` 300 s | `web`, through a binding |
| `sources` (4 MCP servers + REST, Starlette) | `sources/` | `vercel_app:app`, `maxDuration` 60 s | `web` and `agent`, through bindings |
| Database | Supabase project `helpdesk-copilot` (ref `jebxpgucdujvwxwzkpnw`, Tokyo) | | the services, through the transaction pooler |

Bindings set `AGENT_URL` and `SOURCES_URL` per deployment, so nobody copies URLs between services and every preview has its own matching web + agent + sources. `agent` and `sources` have no public route at all. All functions run in **`hnd1` (Tokyo)**, next to the database.

```
browser ──> web ──(binding AGENT_URL, user JWT)──> agent ──(binding SOURCES_URL, user JWT)──> sources
             └───(binding SOURCES_URL: records, links, admin)─────────────────────────────────┘
                                         │                                                   │
                                         └─ checkpoints, run_log (agent_svc)   RLS as user ──┤ (sources_svc)
                                                                                             v
                                                              Supabase Postgres via Supavisor :6543
```

Not deployed: `data` and `indexer` (run once from a laptop), `devdb` (local only). `supabase/local/` is never applied to Supabase.

**Fallback:** if Vercel's Python runtime gets in the way (bundle size, cold starts, run length), run `agent` and `sources` unchanged on a container host (Render is connected), keep `web` on Vercel, and set `AGENT_URL` / `SOURCES_URL` as plain environment variables instead of bindings.

## 2. Deployment findings and what was done

| # | Finding | Status |
|---|---|---|
| F1 | Vercel functions are IPv4-only; Supabase direct connections are IPv6-only | Use the Supavisor pooler URL |
| F2 | Transaction-mode pooler (`:6543`) does not support prepared statements; `sources` used psycopg's default, the checkpointer used `prepare_threshold=0` | **Done:** `DB_POOLER=transaction` turns them off in both services (`sources/src/sources/db.py`, `agent/persistence.py`) |
| F3 | RLS pattern (`SET LOCAL ROLE` + `set_config(..., true)`) is transaction-scoped | Works with the transaction pooler unchanged |
| F4 | Agent cold start runs `create schema` + `saver.setup()` | Kept for now (idempotent, a few queries). Revisit if cold starts are slow |
| F5 | Demo switches ("take a source down") and the Jira demo-edit originals live in process memory | Open. Per instance on Vercel, so they can flicker. Move to a table, or accept as demo-only |
| F6 | No module-level ASGI `app`; `agent` imports itself as package `agent.*` | **Done:** `agent/vercel_app.py` registers its directory as package `agent`; `sources/vercel_app.py` adds `src/` to the path |
| F7 | Services connect as `postgres` | **Proposed:** `supabase/proposed/20261203000100_service_roles.sql` creates `sources_svc` (can only switch to `authenticated`, plus the Jira demo edit) and `agent_svc` (owns `langgraph`, inserts `app.run_log`, defaults `search_path` to `langgraph`). Dry-run on Supabase passed (rolled back) |
| F8 | Dev login with 3 fixed-UUID demo users, HS256 JWT signed with `JWT_SECRET` | Kept for the first deploy; Supabase Auth later |
| F9 | `master` is pushed to GitHub as `main` | Vercel production branch = `main` |
| F10 | Transaction mode cannot carry a per-connection `search_path` (the checkpointer used startup `options`) | **Done:** with `DB_POOLER=transaction` the agent sends no `options`; `agent_svc`'s role default supplies the schema |

## 3. Environment variables (Vercel project, Production and Preview)

Secret values are entered by you (dashboard or `vercel env add`), never pasted into chat or committed.

| Variable | Used by | Value |
|---|---|---|
| `AGENT_URL`, `SOURCES_URL` | web, agent | **Set by bindings.** Do not add them |
| `JWT_SECRET` | web, agent, sources | secret, ≥ 32 random characters |
| `ADMIN_TOKEN` | web, sources | secret |
| `DATABASE_URL` | agent, sources | Transaction pooler URI (`:6543`). Until F7 is applied, `postgres`; after it, use per-service roles (see §5) |
| `DB_POOLER` | agent, sources | `transaction` |
| `OPENAI_API_KEY` | agent, sources | secret (`sources` embeds queries for hybrid search) |
| `MODEL`, `REASONING_EFFORT_<CALL>` | agent | `openai:gpt-6-luna`; supervisor `high`, router `low`, others `medium` (see `agent/llm_calls.py`) |
| `EMBED_MODEL` | sources | `text-embedding-3-small` |
| `QUICK_PATH`, `QUICK_MAX_MODEL_CALLS`, `SECONDARY_PATH` | agent | `on`, `4`, `on` |
| `COPILOTKIT_TELEMETRY_DISABLED` | web | `true` |

One project means one set of variables, visible to all three services. With F7 applied, `agent` and `sources` need different `DATABASE_URL` users; until Services supports per-service variables in the dashboard, use `AGENT_DATABASE_URL` / `SOURCES_DATABASE_URL` (small follow-up change) or keep the shared `postgres` URL for the first deploy.

## 4. Environments

| Environment | Where | Database |
|---|---|---|
| Local | `.claude/launch.json` (sources 8100, agent 8000, web 3000) | `devdb` |
| Preview | every non-`main` branch, all three services together | Supabase `helpdesk-copilot` |
| Production | `main` | Supabase `helpdesk-copilot` for now; a separate prod project later |

Migrations on Supabase were applied on 3 Dec 2026 through the Supabase connector (`core_schema`, `intel_functions`, `openai_embeddings`). Their recorded versions are not the file timestamps, so before using `supabase db push`, align the history with `supabase migration repair`. `master` has since gained `20261203000010_feedback.sql` and `20261203000020_watches.sql`; apply them before deploying.

## 5. Order of work

### Track A — Supabase
1. ✅ Project `helpdesk-copilot` created (Tokyo).
2. ✅ First three migrations applied; RLS on all 18 tables, pgvector 0.8.2, `anon` has no access to our schemas.
3. ⬜ Apply `feedback` and `watches` migrations.
4. ⬜ Seed and index from the laptop with the **session** pooler URL (`:5432`) as `postgres`: `data.seed`, `indexer.index`, `indexer.link`, `data.verify`.
5. ⬜ RLS check as Alice / Bob / Carol.
6. ⬜ Dashboard: turn off Auth sign-ups; keep Data API exposed schemas to `public`.

### Track B — code (branch `claude/deploy-vercel`)
1. ✅ `vercel.json` with three services, bindings, `hnd1`, durations.
2. ✅ Entry points `agent/vercel_app.py`, `sources/vercel_app.py`.
3. ✅ `DB_POOLER=transaction` in both pools.
4. ✅ Proposed SQL for service roles.
5. ⬜ Merge into `main` (after the in-progress analytics merge on `master` lands).

### Track C — Vercel
1. Import `pamudu123/helpdesk-copilot` **once**, root directory = repo root (Vercel reads `vercel.json` and shows the three services). Do not import the folders as separate projects.
2. Add the variables in §3 for Production and Preview.
3. Deployment protection: Vercel Authentication on the project if the demo should be private. Bindings skip it, so `web` → `agent`/`sources` keeps working.
4. Check `/api/health` on the deployed web (it reports agent and sources).
5. Smoke test as Alice, Bob and Carol: `CS0012345`, `CS0013001`, "What breached SLA last quarter?", a follow-up after page reload (checkpoint persisted), the demo control.
6. Measure: agent cold start, full-investigation time vs. 300 s, pooler connections in Supabase. If any is bad, apply the fallback in §1.

### Track D — least-privilege roles (after the first deploy works)
1. Apply `supabase/proposed/20261203000100_service_roles.sql` (lead accepts it into `migrations/`).
2. Set each role's password yourself in the Supabase SQL editor.
3. Point each service at its own role (see §3 note) and redeploy.

## 6. Risks to watch in the first deploy

- Services is Beta: config validation or binding behaviour may change.
- Python bundle size for `agent` (LangChain, LangGraph, Deep Agents).
- FastAPI lifespan on Vercel: if it does not run, `/health` shows `"checkpointer": null` and conversations will not survive a reload.
- AG-UI streaming through `web`'s CopilotKit route without buffering.

## 7. Rollback and operations

- Vercel: one instant rollback restores all three services together.
- Supabase: back up before applying migrations to a database you care about; migrations are forward-only.
- Logs: Vercel runtime logs per service, plus `app.run_log` for per-turn timing, tool calls and status.
- Cost watch: model tokens (largest), function time for long agent runs, Supabase free tier (pauses after about a week idle).

## 8. Open decisions

1. Vercel Hobby or Pro (Hobby: 300 s per request, non-commercial; Pro: up to 800 s).
2. Demo switches (F5): DB-backed, or per-instance.
3. Who can open the deployed demo: Vercel Authentication, or public with dev login only.
4. Model credentials: direct OpenAI key, or Vercel AI Gateway.
