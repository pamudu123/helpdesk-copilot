# MVP build plan — Case Intelligence Chatbot

A working demonstration of the design in [Case_Intelligence_Chatbot_TSD_v2.md](Case_Intelligence_Chatbot_TSD_v2.md). It proves the ideas the panel will question; it is not the production system.

**Decisions taken**

| Decision | Choice |
|---|---|
| Hosting and data | Vercel + Supabase |
| Agent | **Deep Agents** (Python, on LangGraph) |
| Frontend | **Next.js + CopilotKit** |
| Agent-to-UI protocol | **AG-UI** |
| Sources | Mock MCP servers on synthetic data; no real vendor connection |

## 1. What the MVP is for

| Goal | How the MVP shows it |
|---|---|
| The chatbot experience is real | Type a case ID, get the cited cross-system answer, ask follow-ups |
| MCP-first works | The agent reaches all three "systems" only through MCP tools |
| Permissions are enforced by the source, not the model | Two demo users get different answers to the same question |
| The secondary path adds measurable value | Similar-case recall measured with and without the index |
| The TSD's agent stack works together | Deep Agents, AG-UI and CopilotKit run end to end, including an interrupt and resume |

The last row is new. The TSD lists the CopilotKit–AG-UI–Deep Agents connection as an open risk; building the MVP on the same three parts tests it directly.

## 2. Stack mapping

| TSD (production) | MVP | Same as TSD? |
|---|---|---|
| Next.js + CopilotKit | Next.js + CopilotKit on Vercel | Yes |
| AG-UI over Foundry Invocations | AG-UI over plain HTTP streaming, CopilotKit runtime to a FastAPI endpoint | Protocol yes; transport differs |
| Deep Agents + LangGraph | Deep Agents + LangGraph (Python) | Yes |
| Foundry Hosted Agents | Python service on Vercel | No — hosting differs |
| Foundry models | A model provider key, or Vercel AI Gateway | No |
| Foundry Toolbox | MCP client in the agent (LangChain MCP adapters) with an allow-list | No gateway product |
| ServiceNow MCP, Rovo MCP, SharePoint retrieval | Three mock MCP servers (FastMCP) backed by Supabase | Protocol yes; servers are ours |
| Entra ID | Supabase Auth, three demo users | Simulated |
| Source ACLs | Supabase row-level security | Simulated |
| PostgreSQL checkpoints and memory | LangGraph Postgres checkpointer and store on Supabase Postgres | Yes |
| Azure AI Search | Supabase Postgres: pgvector + full-text search | Different product, same hybrid idea |
| PostgreSQL facts + link table | Supabase Postgres, schema from TSD §7.7 | Yes |
| Blob Storage | Supabase Storage | Simulated |
| Container Apps Jobs | Local scripts, run once | Not built |
| Azure Monitor | Vercel logs + a `runs` table | Minimal |

With this stack the only real departures from the TSD are the hosting platform and the search product.

### Shape of the system

```mermaid
flowchart LR
    U[Demo user<br/>Supabase Auth] --> W[web · Next.js + CopilotKit<br/>Vercel]
    W -->|AG-UI stream<br/>user token forwarded| A[agent · FastAPI + Deep Agents<br/>Vercel Python]
    A -->|MCP · user token| S[sources · FastMCP servers<br/>servicenow · jira · sharepoint · history]
    S -->|queries as the user<br/>row-level security| DB[(Supabase Postgres<br/>source tables · index · links)]
    A -->|checkpoints · memory| DB
```

Three deployable parts: `web`, `agent`, `sources`. Keeping `sources` separate from `agent` keeps the boundary honest: the agent can only reach data through MCP.

### Hosting note

The Python agent runs as a Vercel function. If function limits get in the way (package size, run duration for deep investigations, cold starts with a database connection), move `agent` and `sources` unchanged to a container host and keep `web` on Vercel. Nothing else in the plan changes.

## 3. Mock MCP servers

| Server | Tools (all read-only) |
|---|---|
| `servicenow` | `get_case`, `get_case_notes`, `search_cases`, `aggregate_cases`, `check_access` |
| `jira` | `get_issue`, `search_issues`, `get_issue_links`, `check_access` |
| `sharepoint` | `search_documents`, `get_document`, `check_access` |
| `history` (secondary path) | `find_similar_cases`, `get_links`, `cross_source_stats` |

- Search in the three source servers is **keyword only**, on purpose, so the index has a real weakness to beat.
- Every call carries the signed-in user's token. The server queries Supabase as that user, so row-level security decides what comes back.
- A `fail` switch per server takes a source down for the demo.
- Results use the TSD evidence shape: source, record type, ID, URL, updated time, excerpt, truncated flag.

Because the agent speaks MCP either way, replacing a mock with a real vendor server later is configuration plus sign-in work.

## 4. Synthetic data

| Set | Size | Planted properties |
|---|---|---|
| Cases | about 500 | 6 customers, 3 products, several versions; 8–10 recurring problem themes in varied wording |
| Notes and comments | about 2,500 | Some mention Jira keys; some restricted work notes; some personal data |
| Jira issues | about 200 | Linked defects with fix versions; one restricted project |
| Documents | about 100 | Runbooks, release notes, designs as text; some restricted |
| Ground truth | — | Known similar-case groups, known links (explicit and unstated), known counts |

Also planted: duplicates, inconsistent category names, one work note containing an injected instruction, and a case that references a restricted Jira issue. Generated once by a script and fixed with a seed.

## 5. How the TSD features map onto the three frameworks

| Feature | Provided by |
|---|---|
| Skills loaded on demand | Deep Agents skills (`SKILL.md` folders) |
| Planning and progress steps | Deep Agents planning tool, shown in the UI through AG-UI state |
| Research subagents | Deep Agents subagents: researcher, data analyst |
| Large tool results kept out of the prompt | Deep Agents virtual file system |
| Conversation state and follow-ups | LangGraph checkpointer on Supabase |
| Clarifying form, stop, resume | LangGraph interrupt, rendered by CopilotKit |
| Cards, timeline, chart | CopilotKit rendering of tool results and agent state |
| Evidence register and citation check | Our code: agent state plus a final check step |

## 6. How far the MVP goes

| TSD feature | MVP | Level |
|---|---|---|
| Case investigation by ID with fixed answer template | Yes | Full |
| Citations that open the record | Yes, to a simple record viewer | Full |
| Follow-ups with conversation state | Yes | Full |
| Topic and knowledge search | Yes | Full |
| Facts vs hypotheses; gaps section | Yes | Full |
| Similar incident discovery | Both paths, switchable | Full |
| Handover / escalation summary | Yes | Full |
| Citation validation on every answer | Yes | Full |
| Cross-customer rule | Yes | Full |
| Skills | Five skills, native mechanism | Full |
| Supervisor with research subagents | Researcher and data analyst; no reviewer | Partial |
| Human in the loop | One clarifying form with interrupt and resume | Partial |
| Trends and SLA with exact counts and a chart | One or two question types | Partial |
| Cross-system linking | Explicit references + semantic match; link table; confirm/reject | Partial |
| Golden-set evaluation and gate measurement | About 30 scenarios; recall, link recall, latency | Partial |
| Prompt injection resistance | One planted test | Partial |
| Permission enforcement by source | Row-level security, two users | Simulated |
| Source-down handling | Fail switch | Simulated |
| Real vendor MCP servers and delegated OAuth | — | Out |
| Three-year backfill, incremental sync, reconciliation | One-off seed and index script | Out |
| Foundry hosting, Toolbox, Entra ID, private networking | — | Out |
| Root cause, release impact, customer health, reporting, knowledge gaps | — | Out |
| Background evaluation, dashboards, cost controls | Run log only | Out |
| Extraction for scans and complex PDFs | Text documents only | Out |

## 7. Build phases

Effort is my estimate for one person working with an AI coding assistant.

| Phase | Build | Done when | Effort |
|---|---|---|---|
| 0. Spike | Minimal Deep Agent behind an AG-UI endpoint; CopilotKit chat streaming from it; checkpoint saved to Supabase; deployed to Vercel | A hello-world message streams in the deployed app and survives a page reload | 1.5 days |
| 1. Setup and data | Supabase schema, row-level security, sign-in with three demo users, synthetic data generator, ground truth | A restricted row is invisible to the wrong user in SQL | 2 days |
| 2. Mock MCP servers | Four FastMCP servers, keyword search, user token pass-through, fail switch | Tools callable from an MCP inspector; results differ by user | 1.5 days |
| 3. Agent | Deep Agent with MCP tools, token forwarding, skills for case investigation and topic search, evidence register, citation check | Case ID returns a correct cited answer; a follow-up works | 2.5 days |
| 4. Experience | Summary card, timeline, engineering and knowledge cards, sources panel, progress from plan state, record viewer | The three worked conversations from the TSD run on screen | 2 days |
| 5. Secondary path | Chunk and embed script, hybrid search, link pipeline, link table, `history` server, on/off switch | Similar cases found that keyword search missed; links labelled verified or inferred | 2 days |
| 6. Analytics and interaction | Aggregation tools, data-analyst subagent, scope form with interrupt and resume, chart | SLA question returns counts matching ground truth after the form is answered | 1.5 days |
| 7. Evaluation | Golden set, runner, gate report, security tests | A results table for the TSD and deck | 1 day |
| 8. Demo polish | Scripted demo path, seed reset, recording | Demo runs end to end twice without intervention | 0.5 day |

About 14.5 working days. Phases 0–4 (about 9.5 days) give a convincing demo; phases 5–7 turn it into evidence for the design.

**Phase 0 comes first for a reason.** It is the riskiest connection in the plan. I have not checked the current CopilotKit, AG-UI and Deep Agents package versions against each other, so the first task is to follow their current quickstart and confirm streaming, state and interrupts work on Vercel. If the spike fails on Vercel's Python runtime, the hosting note in section 2 applies.

**If time is short, cut in this order:** phase 6, then the link pipeline in phase 5 (keep similar-case search), then the data-analyst subagent.

## 8. Repository layout

```
web/                  Next.js + CopilotKit
  app/                chat page, record viewer, CopilotKit runtime route
  components/         cards, timeline, sources panel, chart, form
agent/                FastAPI + Deep Agents
  main.py             AG-UI endpoint
  agent.py            agent, subagents, MCP client, checkpointer
  evidence.py         evidence register, citation check
  skills/             case-investigation/, topic-search/, similar-cases/,
                      escalation-summary/, sla-analysis/
sources/              FastMCP servers: servicenow, jira, sharepoint, history
supabase/             migrations, row-level security policies
scripts/              generate-data, seed, index, link, evaluate
evaluation/           golden set, ground truth, reports
docs/                 TSD, plans
```

## 9. What you need before starting

| Item | Detail |
|---|---|
| Vercel account | Free tier to start; function time limits to be checked in phase 0 |
| Supabase project | Free tier is enough for this data size; pgvector enabled |
| Model access | A provider key or Vercel AI Gateway key: one capable model, one cheaper model, one embedding model |
| Local tools | Node.js, Python 3.11 or later, Git |

Keys go in local environment files, never in chat or in Git. I have not priced the running cost; it should be small at a few hundred test runs.

## 10. Risks

| Risk | Handling |
|---|---|
| CopilotKit, AG-UI and Deep Agents versions do not fit together as expected | Phase 0 spike before any other work; pin working versions |
| Vercel Python function limits | Move `agent` and `sources` to a container host; `web` stays on Vercel |
| Two languages to maintain | Clear split: Python for agent and sources, TypeScript for the UI only |
| Synthetic data flatters results | Plant realistic mess; keep ground truth away from the agent; report results as indicative |
| Mock servers hide real vendor limits | Say so in the demo; the TSD dependency register covers it |
| Agent behaviour varies between runs | Fixed answer template, citation check, scripted demo path |
| Scope creep | Hold to the "how far" table |

## 11. What the MVP feeds back into the TSD

- Measured gate results in place of proposed thresholds (TSD §5.3).
- Screenshots replacing the text wireframe (§4.1).
- Evidence on the AG-UI interrupt and resume risk (§12.1).
- Measured latency, tool calls and token use per investigation for the cost model (§10.6).
- One slide: "what the prototype showed, and what it did not".
