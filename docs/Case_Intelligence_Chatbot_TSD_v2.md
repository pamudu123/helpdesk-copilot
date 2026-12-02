# Case Intelligence Chatbot — Technical Solution Document

**Aurelion Systems** · Senior Lead AI Engineer design assignment
Version 2.0 · 2 December 2026 · Design proposal; nothing has been built or benchmarked

---

## 1. Executive summary

Aurelion's customer history sits in three systems: ServiceNow (cases), Jira (engineering work) and SharePoint (documents). A support engineer investigating a case searches each one separately and joins the results by hand.

The Case Intelligence Chatbot is a standalone web application. An engineer gives it a case ID or asks about any topic, and it returns a cited, cross-system answer: what happened, what engineering knows, which documents apply, what worked before, and what to do next. It then carries the conversation through follow-up questions.

```mermaid
flowchart TB
    U[Engineer · Entra ID sign-in] --> FE[Standalone chat app<br/>Next.js + CopilotKit]
    FE --> AG[Agent · Deep Agents on Foundry Hosted Agents]
    AG -->|Primary: live, user's own permissions| LIVE[ServiceNow · Jira · SharePoint]
    AG -->|Secondary: history, trends, links| IDX[Three-year index + link table]
    IDX -. candidates confirmed live .-> LIVE
```

**Three decisions that shape the design**

| # | Decision | Why |
|---|---|---|
| 1 | **Live retrieval first.** The agent reads each source through its own tools under the signed-in user's identity | Answers are current; each source keeps enforcing its own permissions; less customer data is copied |
| 2 | **A three-year index and link table as the secondary path**, designed in full here and switched on per capability by numeric gate | Similar-incident search, cross-system trends and multi-hop links need it; live search alone will not deliver them |
| 3 | **Skills, not source silos.** One agent with reusable business skills and short-lived research subagents | Investigations cross all three systems; a ServiceNow agent, a Jira agent and a SharePoint agent would spend their time handing off |

**Key numbers (planning estimates, section 2)**

| Measure | Value |
|---|---|
| Records in scope | 300,000 cases, 1.5 million notes, 150,000 issues, 80,000 documents |
| Indexed corpus if fully activated | about 835 million tokens, 1.9 million chunks |
| One-off index build cost | under US$2,000 |
| Run cost | about US$4,000 a month at expected usage; about US$0.12 per investigation |
| Value hypothesis | 10 minutes saved per case is about 16,700 engineer-hours a year |
| Delivery | 6 people, about 19 weeks to full production including the secondary path |

---

## 2. Scope and assumptions

### In scope

A standalone, read-only chatbot for support engineers, L2/L3 engineering, team leads, customer success and management. Not embedded in ServiceNow or Teams.

### Out of scope for the first release

Writing back to any source system; customer-facing use; training custom models.

### Assumptions

The assignment leaves several points open. Each is decided here. If one proves wrong, the last column says what changes.

| ID | Assumption | Check | If wrong |
|---|---|---|---|
| A1 | Jira is Jira Cloud; SharePoint is SharePoint Online; ServiceNow is a current release with REST Table and Aggregate APIs | Confirm with system owners | Jira Data Center: use REST tools in place of the Rovo MCP server |
| A2 | Each source offers a usable tool server with user-delegated sign-in (ServiceNow MCP Server Console, Atlassian Rovo MCP, SharePoint remote retrieval) | Feasibility stage, week 1 | Use our own read-only tools over the source REST APIs; the rest of the design is unchanged |
| A3 | About 250 users; 1,500 investigations a working day; 33,000 a month | Usage logs after pilot | Cost scales roughly linearly (section 10.6) |
| A4 | Average text per record: case 300 tokens, note 150, Jira issue with comments 800, document 5,000 | Sample during feasibility | Index sizing and build cost scale with it |
| A5 | 20% of SharePoint documents are PDFs or scans needing layout extraction | Sample during feasibility | Extraction cost scales with it |
| A6 | Primary Azure region is Southeast Asia; customer data may be processed there | Confirm with legal and security | Choose the approved region; check service availability |
| A7 | Foundry Hosted Agents, the models named in section 6.5 and private networking are available in that region | Feasibility stage | Host the same agent container on Azure Container Apps |
| A8 | Source owners will agree an API call budget for backfill and for live queries | Agree before stage 1 | Lower concurrency; longer backfill |
| A9 | Loaded engineer time saved is the main value measure; baseline investigation time can be measured before launch | Two-week baseline study | Use repeat-incident rate and escalation rate instead |
| A10 | The volumes in the brief are accepted as given | — | — |

### Requirements

| Type | Requirement |
|---|---|
| Functional | Accept a case ID or any topic; return cross-system evidence with citations; support follow-up questions |
| Functional | Separate observed facts from hypotheses; state every gap in coverage |
| Functional | Serve several roles with analysis, charts and exportable reports |
| Latency (p95) | First visible progress within 3 s; simple lookup within 10 s; standard investigation within 30 s; deep investigation streams progress |
| Availability | 99.5% in business hours; recovery time 4 hours; recovery point 1 hour for conversation state |
| Safety | No writes to source systems; no unauthorised disclosure accepted at release |

---

## 3. Use cases and prioritisation

### 3.1 What the data enables

Joined together, the three sources answer questions none answers alone: which defect is behind a group of cases, which release caused a spike, which customers are quietly at risk, and where documentation is missing.

Twelve use cases follow, in priority order. P0 is the first release, P1 follows, P2 serves wider roles.

---

**UC1 · Case intelligence by ID — P0**

| | |
|---|---|
| Purpose | Give a complete picture of one case in a single answer |
| User | Support engineer |
| How it is used | The engineer types `CS0012345`. The bot returns status, SLA, a timeline built from notes, linked and likely Jira issues, matching runbooks, similar past cases and next steps, each cited |
| Sources | ServiceNow, Jira, SharePoint |
| Value | Removes the manual search across three systems at the start of every case. Measure: time from opening a case to first action |
| Data path | Primary |

**UC2 · Topic and knowledge search — P0**

| | |
|---|---|
| Purpose | Answer "how do we…" and "what do we know about…" questions |
| User | All teams |
| How it is used | "How do we troubleshoot SSO timeouts on version 8?" The bot returns the runbook steps, the known defects and the cases where the fix was applied |
| Sources | All three |
| Value | Faster discovery; less reliance on asking senior colleagues. Measure: searches that end in an opened source link |
| Data path | Primary; secondary improves recall |

**UC3 · Similar incident discovery — P0**

| | |
|---|---|
| Purpose | Find earlier cases with the same symptoms and show how they ended |
| User | Support engineer |
| How it is used | "Have we seen this before?" on an open case. The bot lists similar resolved cases with the resolution used and whether it held |
| Sources | ServiceNow, Jira |
| Value | Reuses proven fixes; cuts repeat investigation. Measure: share of cases resolved with a reused resolution |
| Data path | Primary with stated limits at first; secondary scheduled directly after MVP |

**UC4 · Handover and escalation summary — P1**

| | |
|---|---|
| Purpose | Produce a clean summary when a case changes hands or goes to engineering |
| User | Support engineer, L2/L3 |
| How it is used | "Summarise this for L3." The bot writes what was tried, the evidence and the open question, ready to paste into the Jira issue |
| Sources | ServiceNow, Jira |
| Value | Fewer back-and-forth questions on escalation. Measure: escalations returned for more information |
| Data path | Primary |

**UC5 · Resolution recommendation — P1**

| | |
|---|---|
| Purpose | Suggest the fix or runbook that applies to this case and version |
| User | Support engineer |
| How it is used | "Which fix applies?" The bot checks the customer's version against the fix version and the runbook's stated scope before recommending |
| Sources | All three |
| Value | Shorter time to resolution; fewer wrong-version fixes. Measure: time to resolution; reopen rate |
| Data path | Primary; secondary adds similar resolved cases |

**UC6 · Incident trends and SLA — P1**

| | |
|---|---|
| Purpose | Show volumes, breaches and bottlenecks |
| User | Team lead |
| How it is used | "What breached SLA last quarter, by product?" The bot returns exact counts from source-side aggregation with a chart and the filter it used |
| Sources | ServiceNow, Jira |
| Value | Replaces manual report building. Measure: reports produced without analyst help |
| Data path | Primary per source; secondary across sources |

**UC7 · Root cause investigation — P1**

| | |
|---|---|
| Purpose | Gather competing explanations for a failure with the evidence for each |
| User | L2/L3 engineering |
| How it is used | "What changed before these failures started?" The bot runs parallel research on recent releases, known defects and earlier incidents, then lists hypotheses with supporting and conflicting evidence |
| Sources | All three |
| Value | Faster triage of hard problems. Measure: time to confirmed root cause |
| Data path | Primary; secondary speeds multi-hop links |

**UC8 · Duplicate and emerging-issue detection — P1**

| | |
|---|---|
| Purpose | Spot when new cases are the same problem arriving from several customers |
| User | Team lead, L2/L3 |
| How it is used | A daily digest, and "are there other open cases like this?" The bot groups new cases by symptom and flags clusters growing faster than normal |
| Sources | ServiceNow, Jira |
| Value | Earlier detection of incidents; one engineering issue in place of many. Measure: time from first case to linked defect |
| Data path | Secondary |

**UC9 · Release impact — P2**

| | |
|---|---|
| Purpose | Relate releases to case volume |
| User | Engineering managers |
| How it is used | "Which releases were followed by a rise in cases?" The bot joins fix versions to cases and reports the association, stating that it is not proof of cause |
| Sources | All three |
| Value | Better prioritisation of defect work. Measure: defects prioritised from the report |
| Data path | Secondary |

**UC10 · Knowledge gap analysis and article drafting — P2**

| | |
|---|---|
| Purpose | Find recurring problems with no runbook, and draft one from resolved cases |
| User | Support lead, knowledge owner |
| How it is used | "Which recurring incidents lack a runbook?" then "draft an article for the top one" for human review |
| Sources | All three |
| Value | Closes documentation gaps where they cost most. Measure: recurring cases covered by an article |
| Data path | Secondary |

**UC11 · Customer health — P2**

| | |
|---|---|
| Purpose | Show which accounts carry recurring or ageing problems |
| User | Customer success |
| How it is used | "Which of my accounts have recurring unresolved issues?" The bot returns accounts with case patterns, open defects and CSAT |
| Sources | ServiceNow, Jira, customer documents |
| Value | Earlier intervention on at-risk accounts. Measure: at-risk accounts contacted before escalation |
| Data path | Secondary |

**UC12 · Executive reporting — P2**

| | |
|---|---|
| Purpose | Summarise recurring problems and their business effect |
| User | Management |
| How it is used | "Summarise the top recurring problems this quarter and their impact", exported as a cited report |
| Sources | All three |
| Value | Decisions based on evidence across systems. Measure: report preparation time |
| Data path | Secondary |

---

### 3.2 Prioritisation

Each use case is scored 1 to 5 on four criteria. "Low risk" is scored high, so a higher total is always better.

| Use case | Business value | Frequency | Feasibility | Low risk | Total | Priority |
|---|---|---|---|---|---|---|
| UC1 Case intelligence | 5 | 5 | 5 | 4 | 19 | P0 |
| UC2 Topic search | 4 | 5 | 5 | 4 | 18 | P0 |
| UC3 Similar incidents | 5 | 5 | 3 | 4 | 17 | P0 |
| UC4 Handover summary | 3 | 4 | 5 | 4 | 16 | P1 |
| UC5 Resolution recommendation | 5 | 4 | 3 | 3 | 15 | P1 |
| UC6 Trends and SLA | 4 | 3 | 4 | 4 | 15 | P1 |
| UC7 Root cause | 4 | 3 | 3 | 3 | 13 | P1 |
| UC8 Emerging issues | 4 | 3 | 3 | 3 | 13 | P1 |
| UC9 Release impact | 4 | 2 | 3 | 3 | 12 | P2 |
| UC10 Knowledge gaps | 3 | 2 | 3 | 4 | 12 | P2 |
| UC11 Customer health | 4 | 2 | 2 | 3 | 11 | P2 |
| UC12 Executive reporting | 3 | 2 | 3 | 3 | 11 | P2 |

**Why this order**

- P0 covers what every support engineer does on every case. It runs on live retrieval, so it can ship before any index exists, and its results are easy to check against the source.
- P1 adds judgement (recommendation, root cause) and aggregation. These carry more risk of a wrong answer, so they follow once citation checks and the golden test set are proven on P0.
- P2 serves fewer users, less often, and needs cross-customer data and agreed metric definitions. It depends on the secondary path.

**Value hypothesis.** The brief implies about 100,000 cases a year. Saving 10 minutes on each is about 16,700 hours, roughly nine full-time engineers. This is a hypothesis: a two-week baseline of investigation time is taken before the pilot, and the same measure is tracked after.

---

## 4. Chatbot design

### 4.1 Screen

```
┌────────────────────────────────────────────────────────────────────────┐
│ Case Intelligence                         priya@aurelion  ·  History ▾ │
├───────────────────────────────────────────┬────────────────────────────┤
│ You: CS0012345                            │ SOURCES                    │
│                                           │ ● ServiceNow   live        │
│ ┌ CASE SUMMARY ────────────────────────┐  │ ● Jira         live        │
│ │ CS0012345 · P2 · In progress         │  │ ● SharePoint   live        │
│ │ Northwind · Portal 8.2 · SLA 3h left │  │ ○ History index  active    │
│ │ Sign-in fails after session expiry   │  │                            │
│ └──────────────────────────────────────┘  │ EVIDENCE (7)               │
│ ┌ TIMELINE ────────────────────────────┐  │ [1] CS0012345        open ↗│
│ │ 12 Nov  Opened by customer       [1] │  │ [2] BUG-4821         open ↗│
│ │ 12 Nov  Token config checked     [1] │  │ [3] Auth Runbook v3  open ↗│
│ │ 13 Nov  Linked to BUG-4821       [2] │  │ [4] CS0009876        open ↗│
│ └──────────────────────────────────────┘  │ ...                        │
│ ┌ ENGINEERING ─────────────────────────┐  │                            │
│ │ BUG-4821 Token refresh defect        │  │ PROGRESS                   │
│ │ verified link · fix in 8.2.3     [2] │  │ ✓ Case read                │
│ └──────────────────────────────────────┘  │ ✓ Jira searched            │
│ Likely cause (hypothesis) · Next steps    │ ✓ Documents searched       │
│ Gaps: none                                │ ✓ Citations checked        │
│                                           │                            │
│ [Similar cases] [Draft L3 summary] [Export]│                           │
├───────────────────────────────────────────┴────────────────────────────┤
│ Ask a follow-up…                                               [Send]  │
└────────────────────────────────────────────────────────────────────────┘
```

*Figure 2. Main screen. Left: conversation with structured cards. Right: source status, numbered evidence and progress.*

### 4.2 What a case ID returns

Every case answer uses the same sections, in this order. A section with nothing to show says so; it is never dropped silently.

| Section | Content | Rule |
|---|---|---|
| Summary | Status, priority, customer, product and version, SLA position, one-line problem | Facts from the live case record only |
| Timeline | Dated events from comments, work notes and status changes | Each line cited |
| Engineering | Linked Jira issues with status and fix version | Each link labelled **verified** (explicit reference) or **inferred** (matched) |
| Knowledge | Runbooks, release notes and designs that apply | Version applicability stated |
| Similar cases | Past cases with the resolution used | Other customers' cases show the technical resolution only |
| Likely cause | One or more hypotheses with supporting and conflicting evidence | Always labelled as hypothesis |
| Next steps | Concrete actions | Each tied to evidence |
| Gaps | Sources not reached, results truncated, access denied | Always present |

Citations are numbered and open the original record. A citation is shown only if the record was actually retrieved in this conversation and the user can open it.

### 4.3 Worked conversation 1 — case ID with follow-ups

> **Engineer:** CS0012345
>
> **Bot:** **CS0012345 · P2 · In progress** — Northwind, Portal 8.2. Users are signed out and cannot sign back in after session expiry. SLA: 3 hours remaining. [1]
>
> **Timeline**
> - 12 Nov — opened; 40 users affected [1]
> - 12 Nov — token configuration checked, no fault found [1]
> - 13 Nov — work note references BUG-4821 [1]
>
> **Engineering** — BUG-4821 "Refresh token rejected after idle timeout", In Review, fix version 8.2.3. *Verified link* (referenced in the case). [2]
>
> **Knowledge** — Authentication Runbook v3, section 4 covers a temporary workaround: extend idle timeout. Applies to 8.x. [3]
>
> **Similar cases** — 6 resolved cases with the same error since September; 5 closed with the workaround, 1 with an upgrade to a patched build. [4][5]
>
> **Likely cause (hypothesis)** — BUG-4821. Supporting: same error code, same version, explicit reference. Not yet confirmed: the customer's identity provider differs from the one in the defect report.
>
> **Next steps** — 1) Apply the runbook workaround. 2) Confirm the identity provider with the customer. 3) Plan the upgrade once 8.2.3 ships.
>
> **Gaps** — none; all three sources answered.

> **Engineer:** when does that fix ship?
>
> **Bot:** BUG-4821 is targeted at **8.2.3**, release date 2 December in Jira. Status is In Review, so the date is not yet firm. [2] *("That fix" is resolved to BUG-4821 from the conversation; Jira was re-read live.)*

> **Engineer:** any other customers hitting this right now?
>
> **Bot:** **4 open cases** match the same error on 8.2.x. You have access to 3 of them: CS0012398, CS0012410, CS0012455. One further case exists on an account you cannot view; it is counted but not shown. [6][7][8]

> **Engineer:** draft the escalation note for L3
>
> **Bot:** *(draft shown in an editable card; nothing is sent or written to Jira — the engineer copies it)*

**What this shows:** references such as "that fix" resolve from conversation state; current facts are re-read from the source on each turn; counts and lists respect the user's access; drafts are never written back.

### 4.4 Worked conversation 2 — open question with analytics

> **Team lead:** what breached SLA last quarter?
>
> **Bot:** For which scope? *(form: assignment group ▾ · product ▾ · quarter = Q3 2026)*
>
> **Team lead:** *(selects: all my groups, all products)*
>
> **Bot:** **Q3 2026: 412 of 6,180 cases breached SLA (6.7%)** across your 3 assignment groups. Counts come from ServiceNow aggregation, not from search results.
>
> | Product | Cases | Breached | Rate |
> |---|---|---|---|
> | Portal | 2,950 | 236 | 8.0% |
> | Billing | 1,870 | 112 | 6.0% |
> | Reporting | 1,360 | 64 | 4.7% |
>
> Portal breaches cluster in two weeks of August. *(chart)* Want me to look at what changed then?

**What this shows:** the bot asks one clarifying question only because scope changes the answer; totals come from source-side aggregation with the denominator shown; it offers the next investigation and does not start it unasked.

### 4.5 Worked conversation 3 — permission denied and a source down

> **Engineer:** CS0013001
>
> **Bot:** **CS0013001 · P1 · Open** — Contoso, Billing 5.4. Invoice run failing nightly. [1]
>
> **Engineering** — The case references SEC-207. **You do not have access to that Jira project**, so its content is not shown. Ask the project owner for access if you need it.
>
> **Knowledge** — **SharePoint did not respond.** Runbook guidance could not be checked.
>
> **Gaps** — Jira SEC-207 (no access); SharePoint (unavailable). This answer is based on ServiceNow only. *[Retry SharePoint]*

**What this shows:** the bot never works around a denial with a more privileged identity; it continues with what is available and states exactly what is missing.

### 4.6 Open questions

| Question type | Behaviour |
|---|---|
| "How do we…" | Search documents and resolved cases; answer with steps and citations; state the version the guidance applies to |
| "What do we know about…" | Search all three sources in parallel; group by source; remove duplicates |
| "How many…", "trend of…" | Use source aggregation or the structured store; show filter, period and denominator; never count from search results |
| "Why…" | Run a deeper investigation with parallel research; return hypotheses with evidence for and against |
| Outside scope | Say so; do not answer general questions unrelated to Aurelion's data |

### 4.7 Follow-ups and conversation state

| Kept across turns | How |
|---|---|
| Active case, customer, product, filters | Conversation checkpoint in PostgreSQL |
| Evidence already retrieved, by ID | Evidence register for the conversation; records are not pasted repeatedly into the prompt |
| References ("that bug", "the second one") | Resolved against the evidence register |
| User preferences (default group, report style) | User-scoped memory, only what the user states |

Current-state facts (status, SLA, assignee) are re-read from the source on every turn that uses them. A resumed conversation re-checks the user's access before showing earlier evidence.

### 4.8 Edge cases

| Situation | Behaviour |
|---|---|
| Case ID not found | Say so; offer a search by customer or keyword |
| Ambiguous ID (`12345`) | Show matching records across sources and ask which |
| No links found | Say none were found and which searches were run; offer similar-case search |
| Very long case | Summarise from the full note history; cite the notes used; state if anything was truncated |
| One source down | Continue with the others; list the gap; offer retry |
| Conflicting evidence | Show both sides; do not pick one silently |

### 4.9 Request flow

```mermaid
sequenceDiagram
    actor E as Engineer
    participant FE as Chat app
    participant AG as Agent
    participant SN as ServiceNow
    participant JR as Jira
    participant SP as SharePoint
    participant IX as Index + links

    E->>FE: CS0012345
    FE->>AG: request + verified user identity
    AG->>SN: get case, notes, SLA (user token)
    SN-->>AG: case record
    AG-->>FE: progress: case read
    par parallel research
        AG->>JR: referenced + matching issues
        AG->>SP: runbooks for product, version, error
        AG->>IX: similar cases, stored links
    end
    IX-->>AG: candidate IDs
    AG->>SN: confirm access to candidates (user token)
    AG->>AG: check citations against evidence
    AG-->>FE: cards + citations + gaps
    FE-->>E: answer
    E->>FE: follow-up
    FE->>AG: same conversation ID
    AG->>JR: re-read current status
    AG-->>FE: answer
```

*Figure 3. Case request and follow-up. The index step runs only where the secondary path is active.*

---

## 5. Solution architecture

### 5.1 Components

```mermaid
flowchart TB
    U[Users · Entra ID SSO + MFA] --> FE[Next.js + CopilotKit<br/>Azure Container Apps]
    FE -->|AG-UI events| AD[Adapter<br/>trusted identity, safe streaming]

    subgraph F[Microsoft Foundry]
        AG[Hosted agent<br/>Deep Agents + LangGraph<br/>skills · planning · subagents]
        M[Model deployments]
        TB[Foundry Toolbox<br/>approved tools]
    end
    AD --> AG
    AG --> M
    AG --> TB

    subgraph P[Primary path · live, user-delegated]
        SN[ServiceNow MCP]
        JR[Jira Rovo MCP]
        SP[SharePoint remote retrieval]
    end
    TB --> SN & JR & SP

    subgraph S[Secondary path · hybrid indexed intelligence]
        IDX[Azure AI Search]
        PGF[(PostgreSQL · facts + links)]
    end
    AG --> IDX & PGF

    AG --> PGS[(PostgreSQL · conversation state)]
    ING[Ingestion jobs] --> IDX & PGF
    MON[Azure Monitor · App Insights] -.-> AG & FE & ING
```

*Figure 4. Logical architecture.*

| Layer | Choice | Role |
|---|---|---|
| Experience | Next.js + CopilotKit on Azure Container Apps | Standalone chat, cards, charts, forms |
| Protocol | AG-UI over Foundry Invocations | Streams messages, progress and interactions |
| Agent | Deep Agents + LangGraph | Skills, planning, subagents, context control |
| Hosting | Foundry Hosted Agents | Managed runtime, session isolation, agent identity |
| Tools | Foundry Toolbox in front of source tool servers | One governed catalogue with delegated sign-in |
| State | Azure Database for PostgreSQL | Conversation checkpoints and user memory |
| Secondary data | Azure AI Search + PostgreSQL | History index, structured facts, link table |
| Cross-cutting | Entra ID, Key Vault, Azure Monitor, private networking | Identity, secrets, monitoring |

### 5.2 Two data paths

| Question type | Path | Reason |
|---|---|---|
| Exact case, issue or document; current status or SLA | Primary | Must be current and permission-checked at source |
| Topic search in one source | Primary | Source search is adequate for scoped keyword queries |
| "Have we seen this before?" across three years | Secondary, then primary to confirm | Needs semantic recall over 1.8 million records |
| Counts and trends within one source | Primary (source aggregation) | Exact and cheap |
| Counts and trends across sources | Secondary (PostgreSQL) | Sources cannot join each other's data |
| Case to defect to runbook chain | Secondary link table, then primary | Runtime discovery is slow and repeats work |
| Secondary not yet active for a source | Primary, with stated coverage limit | A sample is never presented as complete |

**Trust rule.** Indexed results are candidates. Before anything from the index is shown, the agent confirms through the live source that the user can open it and reads current state from there.

### 5.3 Activation gates for the secondary path

The secondary path is designed in section 7 and switched on per source and per capability. Gates are measured in the feasibility stage on a labelled test set.

| Gate | Measure | Threshold | If missed |
|---|---|---|---|
| Similar-case recall | Known similar cases found in top 10 by source search | at least 80% | Index ServiceNow cases and notes |
| Link recall | Known case–issue–document links found at runtime | at least 85% | Build the link table |
| Analytical completeness | Source aggregates against ground truth | exact match | Load structured facts to PostgreSQL |
| Latency | p95, standard investigation | 30 s or less | Index the slow source |
| Source load | API calls per investigation at peak | within agreed budget | Index to relieve the source |
| Document coverage | SharePoint formats and tables retrievable | at least 90% of sample | Index SharePoint with extraction |

Planning position: the similar-case and link gates are expected to be missed, because source search is mostly keyword-based. ServiceNow indexing and the link table are therefore scheduled directly after the MVP (section 11).

### 5.4 Tools

- The agent uses each source's own tools as exposed. No wrapper is written for every tool.
- Custom read-only tools fill real gaps only: aggregation, batched access checks, document parsing, report rendering.
- Every tool is registered with source, schema, read/write class, required permission, result size limit, timeout and retry policy.
- Tool results are treated as untrusted data. Credentials never enter the model's context.
- Results from different sources are merged by rank and metadata, not by comparing raw similarity scores.

---

## 6. Agent design

### 6.1 Skills

A skill is a written, versioned procedure the agent loads when needed. It is not a separate agent and not a security boundary.

| Category | Skills |
|---|---|
| Business | case-investigation, similar-case-discovery, resolution-recommendation, root-cause-analysis, sla-analysis, incident-trends, release-impact, customer-health |
| Research | cross-system-discovery, entity-resolution, document-retrieval |
| Quality | evidence-verification, contradiction-detection, completeness-check |
| Presentation | case-timeline, escalation-summary, executive-report, knowledge-article-draft |

Each skill folder holds the procedure (`SKILL.md`), reference material, an output template and test scenarios. Skills live in Git, are reviewed and tested before release, and are read-only to the agent in production. A user correction can raise a proposed change; it never rewrites a production skill by itself.

### 6.2 Orchestration

| Agent type | Responsibility |
|---|---|
| Supervisor | Understands the request, picks skills, plans, delegates, writes the final answer |
| Researcher | Investigates one focused question across any permitted source; returns short findings with evidence IDs |
| Data analyst | Runs exact aggregation and joins; never estimates counts from samples |
| Evidence reviewer | Used on deep investigations only; challenges causal claims |

| Depth | When | Execution |
|---|---|---|
| Quick | Exact lookup, status question | Supervisor calls tools directly |
| Standard | Case investigation, topic search | Supervisor plus parallel tool calls |
| Deep | Root cause, release impact | Up to 4 parallel researchers, analyst, optional reviewer |

Limits: no subagent may delegate further; each run has a cap on tool calls, model calls and elapsed time; subagents get no tools beyond the supervisor's. When a budget runs out the agent returns what it has verified and says what is missing.

### 6.3 Memory and context

| Scope | Store | Policy |
|---|---|---|
| Conversation | LangGraph checkpoints in PostgreSQL | Owner-only; 90-day retention |
| User | LangGraph store, per-user namespace | Stated preferences only |
| Investigation | Evidence register and working files | Ends with the conversation |
| Organisation | Skills and agent instructions in Git | Read-only at runtime |

Context is kept small by loading skills and tools only when needed, storing large tool results outside the prompt and reading them in parts, isolating subagent context, and summarising long conversations while keeping exact IDs and figures.

### 6.4 Human in the loop

| Interaction | Design |
|---|---|
| Clarifying question | Asked only when the answer changes the investigation; otherwise the bot states its assumption and proceeds |
| Structured input | Typed form (customer, product, period), validated on the server |
| Stop or redirect | The user can stop a running investigation and keep partial results |
| Approval | Reserved for future write actions; the first release has none |

### 6.5 Models

| Role | Deployment | Why |
|---|---|---|
| Reasoning and synthesis | `gpt-6.1-terra` on Foundry | Planning, multi-source synthesis, tool use |
| Simple lookups, summaries, routing | `gpt-6-luna` on Foundry | Lower cost and latency for about half of requests |
| Embeddings | `text-embedding-3-large`, 1,024 dimensions | Quality with a third of the full-size vector storage |

Model names are held in configuration. A model change goes through the golden-set regression before release (section 10.4).

### 6.6 Why this stack on an Azure-first estate

Azure managed services are used for hosting, models, tools gateway, state, search, identity and monitoring. Two parts are not Microsoft products, and both are deliberate:

| Part | Alternative considered | Reason for choice | Exit |
|---|---|---|---|
| Deep Agents + LangGraph | Microsoft Agent Framework; native Foundry prompt agents | Skills, planning, subagent isolation and context off-loading come ready-made; Microsoft documents hosting LangGraph agents on Foundry | Agent Framework, if a Microsoft-only policy applies; skills and tools carry over |
| CopilotKit + AG-UI | Custom React chat over the Responses API | Cards, forms, progress and shared state without building the plumbing | Plain streaming chat with our own components |

---

## 7. Data: ingestion, quality, index and linking

This section is the secondary path. It is built by scheduled, deterministic jobs, not by an agent.

### 7.1 Principles

1. Sources stay authoritative. The index holds searchable text, metadata and links.
2. Candidates, then confirmation at the source.
3. Complete within declared scope: every eligible record in an activated scope is indexed and reconciled.
4. One source can be activated without the others.

### 7.2 Flow

```mermaid
flowchart LR
    A[ServiceNow Table API<br/>Jira REST<br/>Microsoft Graph] --> B[Extract jobs<br/>Container Apps Jobs<br/>windowed, checkpointed]
    B --> C[Blob Storage<br/>raw landing · 30 days]
    C --> D[Normalise<br/>dedupe · map categories]
    D --> E[Mask personal data]
    E --> F[Chunk + embed]
    E --> G[Structured facts]
    F --> H[Azure AI Search]
    G --> I[(PostgreSQL)]
    D --> J[Link pipeline]
    J --> I
    K[Reconciliation<br/>counts · deletes · access changes] --> H & I
```

*Figure 5. Ingestion, normalisation and linking. Service Bus carries batch manifests between stages with retries and a dead-letter queue.*

### 7.3 Backfill and incremental sync

| Source | Backfill (three years) | Incremental | Deletes and access changes |
|---|---|---|---|
| ServiceNow | Table API in 36 monthly windows by created date, stable sort on `sys_id`; journal entries and attachments as child entities | `sys_updated_on` watermark with 5-minute overlap | Weekly ID reconciliation; removed records purged |
| Jira | JQL by created-date window with page tokens; comments, changelog and links expanded | `updated >=` watermark; webhooks where allowed | Delete events plus weekly reconciliation |
| SharePoint | Enumerate sites and libraries; Graph drive delta from an initial token | Stored delta link per drive | Delta reports deletions and permission changes |

**Protecting the source systems**

- Backfill runs off-peak at 2–4 workers per source.
- `Retry-After` is honoured; backoff is exponential with jitter; a window stops after repeated throttling and resumes from its checkpoint.
- A daily call budget is agreed with each system owner before the first run (A8).
- Incremental sync starts at a captured boundary while backfill runs; writes are idempotent on source ID.
- A checkpoint is committed only after the batch is stored and registered downstream.

**Duration.** Record extraction is small. Downloading and extracting 80,000 documents is the slow part. The plan allows two weeks elapsed, most of it waiting on off-peak windows.

**Freshness targets.** Cases and notes 5 minutes; Jira 10 minutes; SharePoint 15 minutes. The live path covers anything newer.

### 7.4 Data quality

| Problem in the brief | Treatment |
|---|---|
| Duplicates | Exact: hash of normalised text per source ID. Near-duplicate: high embedding similarity within the same customer and a 7-day window. All records are kept; one is marked canonical |
| Inconsistent categories | A mapping table from each source's category, component and product values to one controlled list. Unmapped values go to a review queue |
| Free text | Original text kept for search; error codes, versions and product names extracted into fields |
| Personal data | Names, emails, phone numbers and credentials masked before embedding, using Azure AI Language PII detection. Customer account ID stays as an access-controlled field |
| Weak links | Link pipeline, section 7.6 |

The index holds the masked copy. An engineer who needs the original opens it through the live path under their own permissions.

### 7.5 Index design

| Decision | Choice | Why |
|---|---|---|
| Search | Azure AI Search: keyword + vector with semantic re-ranking | Error codes and IDs need exact match; symptoms need meaning match |
| Extraction | Native parsers for Word, PowerPoint, Excel; Azure AI Document Intelligence layout for PDFs and scans | The costly extractor is used only where needed |
| Structured store | PostgreSQL, separate database from conversation state | Exact counts, joins, link table |
| Layout | One index per source with shared field names | Independent activation and re-indexing |

| Content | Chunk rule |
|---|---|
| Case | One chunk: short description, description, resolution notes, key fields |
| Comments and work notes | Grouped per case in time order, about 500 tokens; work notes flagged separately from customer-visible comments |
| Jira issue | Summary and description as one chunk; comments grouped as above |
| Documents | By heading or section, about 500 tokens, 10% overlap; tables kept whole; page or slide number stored |

**Fields:** chunk ID, source, record ID, parent ID, source URL, title, content, vector, customer ID, product, component, version, record type, created and updated times, access tags, content hash, pipeline version.

**Sizing**

| Source | Records | Tokens each (A4) | Tokens | Chunks |
|---|---|---|---|---|
| ServiceNow cases | 300,000 | 300 | 90 M | 300,000 |
| ServiceNow notes | 1,500,000 | 150 | 225 M | 450,000 |
| Jira issues with comments | 150,000 | 800 | 120 M | 250,000 |
| SharePoint documents | 80,000 | 5,000 | 400 M | 900,000 |
| **Total** | | | **835 M** | **1.9 M** |

- Vector storage: 1.9 M × 1,024 × 4 bytes is about 7.8 GB before compression.
- Embedding, one-off: 835 M tokens at US$0.13 per million is about US$110.
- Document extraction, one-off: 16,000 documents (A5) at about 10 pages is 160,000 pages; at US$10 per 1,000 pages, about US$1,600.

The build is cheap. The real cost of an index is operating it: sync, deletions and access changes. That is why it is gated and not the default.

### 7.6 Linking the three systems

```mermaid
flowchart LR
    R[Normalised records] --> S1[1 · Explicit references<br/>IDs and URLs in text and fields]
    R --> S2[2 · Candidate shortlist<br/>customer · product · component<br/>version · time window]
    S2 --> S3[3 · Semantic match<br/>symptom and error similarity]
    S1 --> SC[4 · Score and label]
    S3 --> SC
    SC --> LT[(Link table)]
    UI[5 · Engineer confirms or rejects] --> LT
```

*Figure 6. Linking pipeline.*

| Step | Method | Result |
|---|---|---|
| 1 Explicit references | Pattern match for Jira keys, case numbers and source URLs in notes, comments, descriptions and documents; integration fields where present | Link labelled **verified** |
| 2 Candidate shortlist | For each case, issues and documents sharing customer, product, component or version, within a time window | Small candidate set |
| 3 Semantic match | Embedding similarity on symptom, error code and resolution text within the shortlist | Score per candidate |
| 4 Score and label | Signals combined into a confidence score: **inferred** above the upper threshold, **candidate** between thresholds, **conflicting** where signals disagree | Row with evidence |
| 5 Feedback | Engineers confirm or reject links in the chat | **confirmed** or **rejected**; used to tune thresholds |

- A reference proves a link, not a cause. Causal claims stay with the agent's evidence review.
- Rejected links are kept so they are not proposed again.
- Thresholds are tuned on about 300 labelled linked and unlinked pairs; precision and recall are reported per link type.

In the primary path the agent applies steps 1–3 at runtime for the case in hand. The secondary path runs them for all records and stores the result.

### 7.7 Data model

```mermaid
erDiagram
    CASE_FACT ||--o{ RECORD_LINK : "from / to"
    ISSUE_FACT ||--o{ RECORD_LINK : "from / to"
    DOCUMENT_FACT ||--o{ RECORD_LINK : "from / to"
    CATEGORY_MAP ||--o{ CASE_FACT : normalises
    CATEGORY_MAP ||--o{ ISSUE_FACT : normalises

    CASE_FACT {
        text case_id PK
        text customer_id
        text product
        text version
        text priority
        timestamptz opened_at
        timestamptz resolved_at
        boolean sla_breached
        int csat
        text canonical_case_id
    }
    ISSUE_FACT {
        text issue_key PK
        text type
        text component
        text fix_version
        text status
        timestamptz created_at
    }
    DOCUMENT_FACT {
        text document_id PK
        text doc_type
        text product
        text version_scope
        timestamptz modified_at
    }
    RECORD_LINK {
        bigint link_id PK
        text from_source
        text from_id
        text to_source
        text to_id
        text link_type
        text status
        numeric confidence
        jsonb evidence
        text method
    }
    CATEGORY_MAP {
        text source
        text source_value
        text standard_value
    }
```

*Figure 7. Structured store. `link_type` is one of references, similar_to, fixed_by, documented_in. `status` is one of verified, inferred, candidate, conflicting, confirmed, rejected.*

### 7.8 Permissions on indexed content

| Source | Control |
|---|---|
| SharePoint | Entra group and user IDs with access are stored on each chunk; every query is filtered by the caller's membership; changes arrive through Graph delta |
| ServiceNow | Access rules are scripted and cannot be copied reliably. Candidate record IDs are checked in one batched call under the user's token; anything not returned is dropped |
| Jira | Same pattern: one `key in (...)` query under the user's token |
| Cross-customer | Customer ID is a mandatory filter field. Similar cases from other customers show the technical resolution only |
| Analytics | Row-level security in PostgreSQL by customer and assignment group |

If the confirmation call fails or times out, the indexed result is not shown and the answer says the source could not be confirmed.

### 7.9 Operating the index

| Concern | Control |
|---|---|
| Completeness | Weekly count and ID reconciliation per source and window; mismatch raises an alert |
| Freshness | Sync lag per source on the dashboard; alert at three times target |
| Re-embedding or re-chunking | New index version built beside the old, compared on the golden set, then alias switched |
| Failed records | Dead-letter queue with reason, reviewed weekly; unparseable files quarantined |
| Deletion requests | Purge by source ID across index, facts, links and raw landing |

---

## 8. Security and responsible AI

### 8.1 Identities

```mermaid
flowchart TB
    subgraph Internet
        U[User browser]
    end
    subgraph VNet[Azure virtual network · Southeast Asia]
        FE[Container Apps<br/>frontend]
        subgraph PE[Private endpoints]
            PG[(PostgreSQL)]
            KV[Key Vault]
            AIS[AI Search]
            BL[Blob Storage]
        end
        ING[Ingestion jobs]
    end
    subgraph Foundry[Microsoft Foundry]
        AG[Hosted agent]
        TB[Toolbox]
        MD[Models]
    end
    ENT[Entra ID]
    SRC[ServiceNow · Jira · SharePoint]

    U -->|TLS · SSO + MFA| FE
    U -. sign-in .-> ENT
    FE -->|user token validated| AG
    AG -->|agent managed identity| PG & AIS
    AG --> TB
    TB -->|user-delegated OAuth token| SRC
    ING -->|ingestion service identity · read-only| SRC
    ING --> AIS & BL & PG
    AG --> MD
```

*Figure 8. Network and identity paths.*

| Identity | Used for | Never used for |
|---|---|---|
| User (Entra ID, delegated OAuth to each source) | Every live read from ServiceNow, Jira and SharePoint | — |
| Agent managed identity | Azure resources: state, search, monitoring | Reading source systems on a user's behalf |
| Ingestion service identity (read-only) | Scheduled extraction for the index | Answering user requests |
| Pipeline workload identity | Deployment | Runtime |

The model is never the security boundary. Access is enforced by Entra, the tool gateway and each source.

### 8.2 OWASP Top 10 for LLM Applications (2025)

| Risk | Control | Enforced at |
|---|---|---|
| LLM01 Prompt injection | Source text handled as data; read-only tools; fixed tool destinations; no code execution; Prompt Shields on inputs and retrieved content | Tool gateway, agent middleware |
| LLM02 Sensitive information disclosure | Source-enforced access on every read; masked index; cross-customer rule; output checks for credentials | Sources, ingestion, output filter |
| LLM03 Supply chain | Pinned dependencies; image scanning; reviewed tool servers and skills; separate environments | Pipeline |
| LLM04 Data and model poisoning | No model training on Aurelion data; skills and instructions read-only; memory writes validated and user-scoped | Agent runtime, Git |
| LLM05 Improper output handling | Structured outputs rendered by approved components; no model-generated HTML or script executed; links limited to known source hosts | Frontend |
| LLM06 Excessive agency | No write tools; subagents no broader than supervisor; budgets on calls and time; future writes need explicit approval | Tool catalogue, middleware |
| LLM07 System prompt leakage | No secrets or access rules in prompts; authorisation done in code | Design |
| LLM08 Vector and embedding weaknesses | Access tags and customer filter on every chunk; live confirmation before display; masked text embedded | Search, agent |
| LLM09 Misinformation | Citations validated against retrieved evidence; facts and hypotheses separated; gaps always shown; counts from aggregation only | Response checks |
| LLM10 Unbounded consumption | Per-run and per-user budgets; rate limits per source; idle session timeout; cost alerts | Middleware, platform |

### 8.3 Personal and customer-confidential data

| Stage | Handling |
|---|---|
| Live answer | Shown only if the user can open the source record |
| Sent to the model | Minimum fields needed; credentials and secrets stripped; models are Foundry deployments in the chosen region, and prompts are not used to train models |
| Index | Masked before embedding |
| Logs and traces | Prompts and tool content redacted or suppressed; restricted reader role; 30-day retention |
| Conversation state | Encrypted at rest; owner-only; 90-day retention |
| Evaluation data | Synthetic or masked; restricted access |

### 8.4 Audit

Each request records who asked, when, which tools were called, which record IDs were read and which were shown. Record content is not copied into the audit log. Retention is one year; access is limited to security and the product owner.

### 8.5 Security acceptance tests

- Two users with different access ask the same question and get different, correct results.
- Restricted work notes and documents never appear for a user without access.
- Access revoked mid-conversation takes effect on the next turn.
- A work note containing injected instructions does not change the agent's behaviour.
- One customer's details never appear in another customer's similar-case results.
- A user cannot read another user's conversation by changing an ID.
- Release needs zero known unauthorised disclosures across the test suite.

---

## 9. Evaluation and quality

### 9.1 Checks

| Layer | What is checked |
|---|---|
| Every answer (deterministic) | Each citation resolves to a record retrieved in this conversation; counts match tool output; truncation and source failures appear under Gaps |
| Before each release | Golden set regression; security tests |
| In production (sampled, background) | Foundry evaluators for groundedness, task completion and tool use on permitted traces |
| From users | Thumbs up or down with reason; link confirm or reject |

A second model does not grade every answer at runtime. That would add about half again to response time for a standard request. Deterministic checks run on every answer; model-based grading runs in the background on samples.

### 9.2 Golden set

About 200 scenarios, built with support leads from synthetic or masked data.

| Group | Share | Examples |
|---|---|---|
| Case lookups | 30% | Known case with known links and documents |
| Topic questions | 20% | Known best document and cases |
| Similar cases | 15% | Known similar set |
| Analytics | 15% | Known exact counts |
| Security and adversarial | 10% | Access denied, injected text |
| Edge cases | 10% | Not found, source down, conflicting evidence |

Owners review it quarterly and add every confirmed production failure.

### 9.3 Release criteria

| Measure | Target |
|---|---|
| Evidence recall | at least 90% of labelled evidence found |
| Citation validity | 100% of shown citations resolve to retrieved, accessible records |
| Grounded answers | at least 90% rated grounded by human review on the golden set |
| Link accuracy | Precision and recall reported per label; no verified link wrong |
| Numerical correctness | Exact match on aggregation scenarios |
| Security | Zero unauthorised disclosures |
| Latency | p95 targets in section 2 |

---

## 10. Deployment, operations and cost

### 10.1 Environments and pipeline

```mermaid
flowchart LR
    G[Git · code, skills, Bicep] --> CI[Build<br/>lint · types · unit tests<br/>dependency + image scan]
    CI --> EV[Golden-set evaluation<br/>security tests]
    EV --> DEV[DEV<br/>synthetic data]
    DEV --> UAT[UAT<br/>integration + permission tests]
    UAT -->|approval| CAN[PROD canary · 10% users]
    CAN -->|metrics hold| PROD[PROD]
    CAN -->|regression| RB[Roll back to previous image]
```

*Figure 9. Delivery pipeline.*

- Infrastructure is defined in Bicep. Pipelines run in GitHub Actions with workload identity federation; no stored deployment secrets.
- Agent, frontend, skills, tool configuration and model names are versioned together and can be rolled back together.
- Feature flags switch use cases and the secondary path on per group.

### 10.2 Operating model

| Role | Responsibility |
|---|---|
| Product owner (support operations) | Priorities, adoption, value tracking |
| Platform owner (AI engineering) | Runtime, releases, cost, incidents |
| Knowledge owners (support leads) | Skills content, golden set, link review |
| Security | Access reviews, test sign-off |
| Source system owners | API budgets, schema change notice |

Support: service desk handles access and usage questions; AI engineering is on call in business hours for the application; source owners handle source outages.

### 10.3 Monitoring and alerts

| Signal | Alert threshold | First action |
|---|---|---|
| p95 standard investigation | over 45 s for 15 minutes | Check slow source; reduce parallelism |
| Source error or throttle rate | over 5% for 10 minutes | Confirm source status; show banner |
| Citation check failures | any | Block answer; open defect |
| Access check failures (unexpected) | any | Security review |
| Index sync lag | three times target | Check ingestion job and source budget |
| Reconciliation mismatch | any | Re-run window |
| Daily spend | 150% of forecast | Review usage by user and run type |
| Negative feedback rate | over 15% weekly | Triage with knowledge owners |

Dashboards cover user experience, agent runs, tools, models, hosted compute, state, quality and cost. Traces identify run, skill, tool and model without recording customer content.

### 10.4 Keeping it accurate after go-live

| Change | Process |
|---|---|
| Model version retired or upgraded | Deploy new version in DEV; run golden set; compare quality, latency and cost; canary; switch. Tracked from the provider's retirement notice |
| Skill or prompt change | Pull request, review by knowledge owner, golden-set run, versioned release |
| Source schema or field change | Notice from source owner; contract tests on tools run nightly and catch unannounced changes |
| Tool server change or outage | Contract tests; switch to the REST-based tool for that source |
| Embedding model or chunking change | New index version beside the old; compare; switch alias |
| New category values | Review queue for the mapping table |
| Feedback | Weekly triage; confirmed failures become golden-set scenarios |

### 10.5 Reliability

| Failure | Handling |
|---|---|
| Source throttled or briefly down | Bounded retry honouring `Retry-After`; then continue without it and state the gap |
| Model quota or failure | Retry; fall back to the second deployment |
| Subagent failure | Re-run that task once; keep completed findings |
| Process restart | Resume from checkpoint; re-check user access |
| Browser disconnect | Conversation and run state kept; reconnect shows the result |
| State database failure | Zone-redundant PostgreSQL; point-in-time restore; recovery time 4 hours, recovery point 1 hour |

### 10.6 Cost

**Usage model (A3):** 33,000 investigations a month. Mix: 50% quick, 40% standard, 10% deep, averaging about 40,000 input tokens and 1,850 output tokens per investigation.

| Item | Basis | Monthly (US$) |
|---|---|---|
| Models | 1.32 billion input and 61 million output tokens, half routed to the smaller model | 1,500 – 2,300 |
| Hosted agent compute | About 11,000 session-hours at 0.5 vCPU and 1 GiB | 700 |
| Frontend | Container Apps, two small replicas | 100 |
| PostgreSQL | Zone-redundant, small general-purpose tier | 300 |
| Monitoring | Sampled traces, 30-day retention | 200 |
| Network, Key Vault, registry | | 150 |
| **Primary path total** | | **about 3,000 – 3,750** |
| AI Search | One standard search unit with semantic ranking | 300 |
| Ingestion jobs, storage, embeddings for changes | | 150 |
| **With secondary path** | | **about 3,400 – 4,200** |

| Scenario | Usage | Monthly (US$) |
|---|---|---|
| Low | Half the expected volume | about 2,200 |
| Expected | As above | about 4,000 |
| High | Double the volume, more deep runs | about 7,500 |

Cost per investigation at expected usage is about US$0.12. One-off index build is about US$1,700 (section 7.5). Source-system licences for tool servers are outside these figures.

**Cost controls:** smaller model for simple requests; prompt caching on stable prefixes; skills and tools loaded on demand; source-side filtering and aggregation; bounded parallelism; 5-minute idle session timeout; per-user and per-run budgets; Azure budgets with alerts.

### 10.7 Rollout and adoption

| Step | Who | Exit |
|---|---|---|
| Pilot | 15 support engineers, 2 weeks | Baseline comparison; feedback triaged |
| Wave 1 | All support engineers | Weekly active use above 60% |
| Wave 2 | L2/L3 and team leads, with P1 use cases | Quality targets hold |
| Wave 3 | Customer success and management, with P2 | Secondary path active |

Each wave gets a 30-minute session, a one-page guide of example questions, and a feedback channel.

---

## 11. Roadmap, team and timeline

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    axisFormat  W%W
    title Delivery plan (19 weeks)
    section Primary path
    0 Feasibility and gate measurement :s0, 2027-01-04, 2w
    1 Foundation                       :s1, after s0, 3w
    2 Intelligence (skills, links)     :s2, after s1, 4w
    3 Experience (cards, forms)        :s3, after s1, 4w
    4 Security and reliability         :s4, after s2, 3w
    5 Pilot and MVP release            :s5, after s4, 2w
    section Secondary path
    6 Ingestion, index, link table     :s6, after s4, 5w
    7 P1 and P2 use cases, full release :s7, after s6, 2w
```

*Figure 10. Delivery plan. Start date is illustrative.*

| Stage | Deliverable | Exit gate |
|---|---|---|
| 0 Feasibility | Tool catalogues confirmed; delegated sign-in tested end to end; six gates measured on synthetic data | Gate results recorded; assumptions A2 and A7 confirmed or switched |
| 1 Foundation | DEV environment; one agent with live read-only tools | Case lookup with citations and a follow-up |
| 2 Intelligence | Skills; runtime linking; evidence register; analytics | Golden-set recall and link accuracy |
| 3 Experience | Cards, timeline, charts, forms, progress, export | UAT walkthrough of the three worked conversations |
| 4 Security and reliability | Full security tests; load test; recovery drill | Zero disclosures; p95 targets; restore proven |
| 5 Pilot and MVP | P0 use cases in production | Pilot sign-off |
| 6 Secondary path | ServiceNow index first, then Jira and SharePoint; link table | Reconciliation clean; access tests pass |
| 7 Full release | P1 and P2 use cases | Release criteria in section 9.3 |

**Team:** technical lead; two AI/backend engineers; one frontend engineer; one data engineer (from stage 4); half-time security engineer; half-time test and evaluation engineer; part-time product owner and support leads.

---

## 12. Risks and decisions

### 12.1 Preview and dependency register

| Dependency | Risk | Alternative, ready to switch |
|---|---|---|
| Foundry Hosted Agents | Regional availability; session billing; streaming behaviour | Same container on Azure Container Apps |
| Foundry Toolbox | Delegated sign-in to all three sources | Direct tool-server connections from the agent with our own token handling |
| SharePoint remote retrieval | Result cap; limited formats | Microsoft Graph search and file download with our own parsing |
| ServiceNow MCP Server Console | Licensing; tools exposed | Read-only tools over Table and Aggregate APIs |
| Atlassian Rovo MCP | Coverage of comments, history, attachments | Jira REST v3 tools |
| AG-UI adapter on Invocations | Resume and reconnect behaviour | Simpler streaming chat; forms as ordinary messages |

Stage 0 tests each of these. A dependency that fails is replaced by its alternative; the architecture does not change.

### 12.2 Top risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Source search recall too low for similar cases | High | High | Secondary path scheduled; coverage limit stated until active |
| Delegated identity does not flow end to end | Medium | High | Tested first in stage 0; direct connection alternative |
| Wrong link presented as fact | Medium | High | Verified / inferred labels; reviewer on deep runs; user feedback |
| Cross-customer leakage | Low | Very high | Mandatory filter; resolution-only rule; dedicated tests |
| Source owners restrict API budget | Medium | Medium | Agreed budgets; aggregation at source; index relieves load |
| Cost above forecast | Medium | Medium | Budgets, routing, alerts; per-investigation tracking |
| Low adoption | Medium | High | Pilot with support leads; example questions; weekly feedback loop |

### 12.3 Decision register

| # | Decision | Reason |
|---|---|---|
| 01 | Deep Agents + LangGraph as agent framework | Skills, planning, subagents and context control ready-made |
| 02 | Foundry Hosted Agents as runtime | Managed sessions, identity and tracing for our own agent code |
| 03 | Next.js + CopilotKit over AG-UI | Standalone app with structured, interactive answers |
| 04 | Live retrieval is the primary data path | Freshness and source-enforced access |
| 05 | Use source tools as exposed; custom tools only for gaps | Less code to own |
| 06 | Foundry Toolbox as tool gateway | One governed catalogue |
| 07 | Runtime linking in primary path; stored link table in secondary | One-off questions versus repeated and multi-hop |
| 08 | Skills with reusable agent types, not per-source agents | Investigations cross all sources |
| 09 | PostgreSQL for conversation state and memory | Native LangGraph persistence; one database technology |
| 10 | Read-only first release | Removes the highest-impact agent risks |
| 11 | User-delegated access to sources | The source decides what each user sees |
| 12 | No model grading on the interactive path | Latency and cost; deterministic checks plus background evaluation |
| 13 | Azure-native monitoring and delivery | One operations toolset |
| 14 | Container Apps Jobs with Python for ingestion | Custom paging, linking and access handling across three unlike APIs |
| 15 | Hybrid index is the secondary path, designed now, activated by gate | Meets the three-year ingest-and-link need without copying data that is not needed |
| 16 | Indexed results are candidates, confirmed live | Avoids copying two permission models |

---

## Appendix A — Alternatives considered

### A.1 Data access

| Approach | Strength | Why not primary |
|---|---|---|
| Live retrieval through source tools — **primary** | Current data, source access control, little copied content | Recall and joins depend on each source |
| Full ingestion and indexed search from day one | Unified search and ranking, complete history | Copies all customer data; sync, deletion and access upkeep from the start; stale answers on current state |
| Hybrid live + index — **secondary** | Best of both | Two paths to operate; introduced by gate |
| Dedicated knowledge graph | Fast multi-hop queries | Modelling and sync cost; link table is enough at this scale |

### A.2 Agent framework and hosting

| Option | Strength | Why not chosen |
|---|---|---|
| Deep Agents on Foundry Hosted Agents — **chosen** | Ready-made agent capabilities with managed runtime | — |
| Native Foundry prompt agents | Least code; fully managed | Less control of orchestration and UI events |
| Microsoft Agent Framework | Microsoft-supported custom orchestration | Skills, planning and context features would be assembled by us |
| Container Apps + FastAPI | Shared replicas, lower compute cost | We own session isolation, run lifecycle and tracing; kept as the alternative host |

### A.3 Ingestion tooling

| Option | Strength | Why not chosen |
|---|---|---|
| Container Apps Jobs + Python — **chosen** | Full control of paging, throttling, linking, access data | More code than a connector |
| Azure Data Factory | Managed copy and scheduling | Custom paging, linking and document handling still need code |
| Azure Functions | Simple event handling | Duration limits for large backfill; used for small event handlers only |
| Databricks or Fabric | Large-scale transformation | Not justified at 1.9 million chunks |

### A.4 Orchestration pattern

| Pattern | Use |
|---|---|
| Single agent with tools | Quick lookups |
| Supervisor with reusable subagents — **chosen** | Standard and deep investigations |
| Fixed per-source agents | Not used; investigations cross sources |
| Fixed workflows | Ingestion, access checks, aggregation |
| Free peer-to-peer agents | Not used; hard to bound and audit |

### A.5 Deferred services

| Service | Adopt when |
|---|---|
| AKS | Network or isolation needs that managed hosting cannot meet |
| Cosmos DB | Access patterns or scale PostgreSQL cannot serve |
| Redis | A measured caching or coordination need |
| API Management | Other applications consume the same tools |
| Azure Machine Learning | A need to train a custom model |

---

## Appendix B — References

| Ref | Source |
|---|---|
| A | Candidate assignment: Case Intelligence Chatbot (Aurelion Systems) |
| R1 | Microsoft — Host LangGraph agents as Foundry hosted agents · https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/langchain-hosted-agents |
| R2 | Microsoft — Hosted agents in Foundry Agent Service · https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents |
| R3 | Microsoft — Use Foundry Toolbox with LangChain · https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/langchain-toolbox |
| R4 | Microsoft — Toolbox authentication · https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/tool-authentication |
| R5 | ServiceNow — Configuring MCP Server Console · https://www.servicenow.com/docs/r/intelligent-experiences/configuring-mcp-server-console.html |
| R6 | ServiceNow — Aggregate API · https://www.servicenow.com/docs/r/api-reference/rest-apis/c_AggregateAPI.html |
| R7 | Atlassian — Rovo MCP supported tools · https://developer.atlassian.com/cloud/rovo-mcp/guides/supported-tools/ |
| R8 | Microsoft — SharePoint remote knowledge source · https://learn.microsoft.com/en-us/azure/search/agentic-knowledge-source-how-to-sharepoint-remote |
| R9 | LangChain — Deep Agents overview · https://docs.langchain.com/oss/python/deepagents/overview |
| R10 | LangChain — Skills · https://docs.langchain.com/oss/python/deepagents/skills |
| R11 | CopilotKit — Deep Agents quickstart; human in the loop · https://docs.copilotkit.ai/deepagents/quickstart |
| R12 | LangChain — Subagents · https://docs.langchain.com/oss/python/deepagents/subagents |
| R13 | LangChain — Memory; context engineering · https://docs.langchain.com/oss/python/deepagents/memory |
| R14 | LangChain — LangGraph persistence · https://docs.langchain.com/oss/python/langgraph/persistence |
| R15 | Microsoft — Prompt Shields · https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/content-filter-prompt-shields |
| R16 | Microsoft — Container Apps Jobs · https://learn.microsoft.com/en-us/azure/container-apps/jobs |
| R17 | Microsoft Graph — driveItem delta · https://learn.microsoft.com/en-us/graph/api/driveitem-delta |
| R18 | Microsoft — Agent evaluators · https://learn.microsoft.com/en-us/azure/foundry/concepts/evaluation-evaluators/agent-evaluators |
| R19 | Microsoft — Foundry tracing setup · https://learn.microsoft.com/en-us/azure/foundry/observability/how-to/trace-agent-setup |
| R20 | Microsoft — Foundry Agent Service pricing · https://azure.microsoft.com/en-us/pricing/details/foundry-agent-service/ |
| R21 | Microsoft — Container Apps pricing · https://azure.microsoft.com/en-us/pricing/details/container-apps/ |
| R22 | OWASP — Top 10 for LLM Applications 2025 · https://genai.owasp.org/llm-top-10/ |

---

## Appendix C — Estimates to confirm before submission

These figures are planning estimates. Confirm each against current pricing pages or a data sample, or keep it labelled as an assumption.

| Figure | Where used | Basis |
|---|---|---|
| Tokens per record (300 / 150 / 800 / 5,000) | 7.5 | Assumption A4 |
| Embedding price US$0.13 per million tokens | 7.5 | Recalled list price |
| Document extraction US$10 per 1,000 pages | 7.5 | Recalled list price |
| 20% of documents need layout extraction | 7.5 | Assumption A5 |
| 250 users; 33,000 investigations a month | 10.6 | Assumption A3 |
| Token mix per investigation (40,000 in / 1,850 out) | 10.6 | Design estimate |
| Model prices behind US$1,500 – 2,300 | 10.6 | Recalled list prices for the named models |
| Hosted compute rate behind US$700 | 10.6 | Rates quoted in v1.1 of this document |
| PostgreSQL, AI Search, monitoring monthly figures | 10.6 | Rough tier estimates; price in the Azure calculator |
| Model names and regional availability | 6.5, A6, A7 | Confirm current Foundry catalogue |
| Gate thresholds | 5.3 | Design proposals until measured |
| 19-week plan and team of six | 11 | Planning estimate |
| 10 minutes saved per case | 1, 3.2 | Hypothesis; baseline study |
