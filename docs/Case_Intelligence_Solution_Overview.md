# Case Intelligence Chatbot — Solution Overview

**Aurelion Systems** · v1.1 · 2 Dec 2026

> **MVP:** a working MVP has been built. See the [MVP document](#) *(link to be added)*.

---

## 1. The problem and the answer

| | |
|---|---|
| **Problem** | Customer history lives in three places: **ServiceNow** (support cases), **Jira** (engineering work) and **SharePoint** (documents). To investigate a case, an engineer searches each one separately and pieces the results together by hand. |
| **Solution** | A separate web chat app. The engineer types a case number or a question and gets **one answer that pulls from all three systems**, with a link to every source used. They can then ask follow-up questions. |
| **Users** | Support engineers, L2/L3 engineers, team leads, customer success, management (about 250 people) |
| **Not in the first release** | Changing anything in the source systems · use by customers · training our own AI models |

```mermaid
flowchart LR
    U[Engineer<br/>signs in with company account] --> APP[Chat app]
    APP --> AG[AI assistant]
    AG -->|1 · Live lookup, with the user's own access| SRC[ServiceNow · Jira · SharePoint]
    AG -->|2 · Search over 3 years of history| IDX[Search index + link table]
    IDX -. every result re-checked live .-> SRC
```

### Key numbers

| Measure | Value |
|---|---|
| Data in scope | 300K cases · 1.5M case notes · 150K Jira issues · 80K documents |
| Running cost | **about US$4,000 a month**, or **about US$0.12 per investigation** |
| One-off cost to build the search index | under US$2,000 |
| Expected benefit | If each case is 10 minutes faster: **about 16,700 engineer-hours a year** (roughly 9 full-time engineers) |
| Delivery | **6 people, about 19 weeks** to full production |

---

## 2. Key design choices

These eight choices shape everything else in this document.

```mermaid
flowchart LR
    U[User<br/>role + permissions] -->|signs in once| AG[One AI assistant<br/>with skills]
    AG -->|MCP connectors<br/>read-only, as the user| SN[ServiceNow]
    AG -->|MCP| JR[Jira]
    AG -->|MCP| SP[SharePoint]
    SN & JR & SP -->|each system applies<br/>the user's own access| AG
    AG -->|answer + source links + gaps| U
```

| # | Choice | What it means | Why |
|---|---|---|---|
| 1 | **MCP first** | The assistant connects to each system through **MCP** (Model Context Protocol), the standard way for AI to plug into business tools. We use the ready-made MCP servers from ServiceNow, Atlassian (Jira) and Microsoft (SharePoint), and write our own small read-only connector only where one is missing. | No custom integration per system · less code to own · a new system can be added by plugging in its MCP server · if a vendor server falls short, our own connector replaces it without changing the rest |
| 2 | **Access follows each user's role** | The assistant never uses a shared "super" account. Every lookup runs **as the signed-in user**, so ServiceNow, Jira and SharePoint each apply that person's existing roles and permissions. A support engineer, a team lead and a manager asking the same question can get different answers. | No second permission system to build or keep in sync · nobody sees more through the chatbot than they could see by logging in themselves · when access is removed in the source system, it applies in the chatbot from the next message |
| 3 | **Live lookups first** | Answers come straight from the source systems at the moment of the question. | Status, SLA and owner are always current · less customer data is copied |
| 4 | **Search index only where needed** | A searchable copy of 3 years of history is fully designed, but switched on only when tests show live search isn't good enough. Anything it finds is re-checked live, as the user, before it's shown. | Needed for "have we seen this before?", trends across systems and chains of links · the re-check keeps rule 2 intact |
| 5 | **One assistant with skills** | One assistant follows written, tested procedures ("skills") and can send helpers to research in parallel — instead of one bot per system. | Almost every investigation touches all three systems; separate bots would just pass work around |
| 6 | **Read-only first release** | The chatbot can read but never create, change or delete anything in the source systems. Drafts (e.g. an escalation note) are copied by the user. | Removes the biggest risks of letting AI act on its own |
| 7 | **Every answer shows its sources and gaps** | Each fact links to the record it came from. Guesses are labelled as guesses. Anything it couldn't reach or wasn't allowed to see is listed. | Engineers can check the answer in one click and trust it |
| 8 | **Azure-first platform** | Hosting, AI models, sign-in (Entra ID), secrets, databases and monitoring all run on Azure, in the approved region, inside a private network. | Fits the existing estate, security and support teams · data stays in the chosen region |

### Role-based access in practice

| Who asks | Sees | Doesn't see |
|---|---|---|
| Support engineer | Cases for their assigned groups, Jira projects they're a member of, SharePoint sites they can open | Restricted Jira projects (e.g. security), other teams' private work notes |
| Team lead | Their teams' cases and SLA figures | Teams they don't manage |
| Customer success | Their accounts' cases and open bugs | Other customers' details |
| Anyone, for other customers' similar cases | The technical fix that worked | Customer name, contacts or account details |

If a record exists but the user can't open it, the answer says so (e.g. *"1 more case exists on an account you don't have access to"*) and never shows the content.

---

## 3. What we assumed

The assignment left some points open. We made a decision on each. If one turns out wrong, the last column says what changes.

| Assumption | If it's wrong |
|---|---|
| Jira and SharePoint are the cloud versions; ServiceNow is a current release | Use our own connectors instead of the vendors' ones |
| Each system offers a ready-made connector the assistant can use as the logged-in user | Build simple read-only connectors ourselves; rest of design unchanged |
| About 250 users and 1,500 investigations a working day (33,000 a month) | Cost goes up or down roughly in line |
| Average size: case 300 tokens, note 150, Jira issue 800, document 5,000 | Index size and build cost change in line |
| 20% of documents are PDFs or scans that need extra processing | Processing cost changes in line |
| Data may be processed in Azure Southeast Asia | Pick the approved region |
| The needed Azure AI services are available in that region | Run the same assistant on Azure Container Apps instead |
| System owners agree how many requests we may send them | Slower first load of history |
| We can measure how long investigations take today, before launch | Measure repeat incidents and escalations instead |

> A "token" is roughly ¾ of a word. AI cost and limits are counted in tokens.

### What it must do

| Type | Requirement |
|---|---|
| Function | Accept a case number or any question; answer from all three systems with sources; handle follow-ups |
| Honesty | Keep facts separate from guesses; always say what it could not check |
| Speed (95% of requests) | Something visible within 3 s · simple lookup within 10 s · normal investigation within 30 s · deep investigations show progress as they go |
| Uptime | 99.5% in business hours · back up within 4 hours after a failure · lose at most 1 hour of chat history |
| Safety | Never change anything in the source systems · never show anyone data they aren't allowed to see |

---

## 4. Use cases

```mermaid
xychart-beta
    title "Use-case priority score (out of 20)"
    x-axis [UC1, UC2, UC3, UC4, UC5, UC6, UC7, UC8, UC9, UC10, UC11, UC12]
    y-axis "Score" 0 --> 20
    bar [19, 18, 17, 16, 15, 15, 13, 13, 12, 12, 11, 11]
```

*Each use case is scored 1–5 on four things: business value, how often it's needed, how easy it is to build, and how low the risk is.*

| Priority | Use case | Who | Example question | Data |
|---|---|---|---|---|
| **P0** | UC1 Case overview by number | Support engineer | `CS0012345` | Live |
| **P0** | UC2 Topic and how-to search | Everyone | "How do we fix SSO timeouts on v8?" | Live |
| **P0** | UC3 Similar past cases | Support engineer | "Have we seen this before?" | Live → Index |
| P1 | UC4 Handover / escalation summary | Support, L2/L3 | "Summarise this for L3" | Live |
| P1 | UC5 Recommended fix | Support engineer | "Which fix applies to this version?" | Live |
| P1 | UC6 Trends and SLA | Team lead | "What breached SLA last quarter?" | Live + Index |
| P1 | UC7 Root cause | L2/L3 | "What changed before these failures?" | Live |
| P1 | UC8 Duplicates and new problems | Team lead, L2/L3 | "Are other customers hitting this?" | Index |
| P2 | UC9 Release impact | Engineering managers | "Which releases caused more cases?" | Index |
| P2 | UC10 Missing documentation | Knowledge owners | "Which repeat problems have no runbook?" | Index |
| P2 | UC11 Customer health | Customer success | "Which accounts keep having problems?" | Index |
| P2 | UC12 Management report | Management | "Top recurring problems this quarter" | Index |

**Why this order**

- **P0** is what every support engineer does on every case. It works with live lookups only, so it can ship before any index exists, and it's easy to check against the source.
- **P1** involves judgement (recommending fixes, finding causes) and counting. A wrong answer matters more, so these come after the quality checks are proven on P0.
- **P2** is used by fewer people, less often, and needs the search index.

**How we'll check the benefit:** measure how long investigations take for two weeks before the pilot, then measure the same thing after.

---

## 5. How it looks and behaves

### Main screen

```
┌──────────────────────────────────────────────────────────────────┐
│ Case Intelligence                          priya@aurelion · History │
├──────────────────────────────────────┬───────────────────────────┤
│ You: CS0012345                       │ SOURCES                   │
│ ┌ CASE SUMMARY ───────────────────┐  │ ● ServiceNow  live        │
│ │ P2 · In progress · SLA 3h left  │  │ ● Jira        live        │
│ └─────────────────────────────────┘  │ ● SharePoint  live        │
│ ┌ TIMELINE ───────────────────────┐  │                           │
│ │ 12 Nov  Opened            [1]   │  │ EVIDENCE                  │
│ │ 13 Nov  Linked to BUG-4821 [2]  │  │ [1] CS0012345      open ↗ │
│ └─────────────────────────────────┘  │ [2] BUG-4821       open ↗ │
│ Likely cause (guess) · Next steps    │                           │
│ [Similar cases] [Draft L3 summary]   │ PROGRESS ✓ Case ✓ Jira    │
├──────────────────────────────────────┴───────────────────────────┤
│ Ask a follow-up…                                         [Send]  │
└──────────────────────────────────────────────────────────────────┘
```

*Left: the conversation, shown as cards. Right: which systems answered, the numbered sources, and progress.*

### What a case number returns

Always the same sections, in the same order. If a section has nothing, it says so — it never just disappears.

| Section | What it shows | Rule |
|---|---|---|
| Summary | Status, priority, customer, version, SLA | Taken live from the case |
| Timeline | What happened, by date | Every line links to its source |
| Engineering | Related Jira issues | Marked **confirmed** (the case mentions it) or **suggested** (looks related) |
| Knowledge | Runbooks and release notes | Says which versions they apply to |
| Similar cases | Past cases and how they were fixed | Other customers' cases show the fix only, no customer details |
| Likely cause | Possible causes, with evidence for and against | Always labelled as a guess |
| Next steps | What to do now | Each step backed by evidence |
| Gaps | What couldn't be checked and why | **Always shown** |

A source link is shown only if the assistant actually read that record in this conversation and the user can open it.

### Example 1 — case number, then follow-ups

> **Engineer:** CS0012345
> **Bot:** P2 · In progress — Northwind, Portal 8.2. Users can't sign back in after their session expires. SLA: 3 hours left. [1]
> Engineering: BUG-4821, fix coming in 8.2.3 — *confirmed* (mentioned in the case) [2]
> Knowledge: Authentication Runbook v3, section 4 has a temporary workaround [3]
> Similar: 6 past cases with the same error; 5 fixed with the workaround [4][5]
> Gaps: none
>
> **Engineer:** when does that fix ship?
> **Bot:** BUG-4821 is planned for 8.2.3 on 2 Dec. It's still in review, so the date may move. [2] *(It worked out "that fix" from the conversation and re-checked Jira.)*
>
> **Engineer:** any other customers hitting this right now?
> **Bot:** 4 open cases match. You can see 3 of them [6][7][8]. 1 more is on an account you don't have access to — it's counted but not shown.
>
> **Engineer:** draft the escalation note for L3
> **Bot:** *(shows an editable draft — nothing is sent or saved to Jira; the engineer copies it)*

### Example 2 — a numbers question

> **Team lead:** what breached SLA last quarter?
> **Bot:** For which teams and products? *(small form to pick)*
> **Bot:** Q3 2026: **412 of 6,180 cases breached SLA (6.7%)**. Counted by ServiceNow itself, not estimated.
>
> | Product | Cases | Breached | Rate |
> |---|---|---|---|
> | Portal | 2,950 | 236 | 8.0% |
> | Billing | 1,870 | 112 | 6.0% |
> | Reporting | 1,360 | 64 | 4.7% |
>
> Portal breaches cluster in two weeks of August. Want me to look at what changed then?

It asks a question only when the answer changes the result. It suggests the next step but doesn't start it without being asked.

### Example 3 — no access, and a system is down

> **Engineer:** CS0013001
> **Bot:** P1 · Open — Contoso, Billing 5.4. Invoice run failing every night. [1]
> Engineering: the case mentions SEC-207, but **you don't have access to that Jira project**, so it isn't shown.
> Knowledge: **SharePoint didn't respond**, so runbooks couldn't be checked.
> Gaps: SEC-207 (no access) · SharePoint (down). This answer uses ServiceNow only. *[Retry SharePoint]*

It never gets round a "no access" by using a more powerful account. It carries on with what it can reach and says exactly what's missing.

### Other situations

| Situation | What it does |
|---|---|
| Case number not found | Says so; offers to search by customer or keyword |
| Unclear number (`12345`) | Shows matches from each system and asks which one |
| No related records found | Says so and lists what it searched |
| Very long case | Summarises the full history; says if anything was cut |
| Evidence disagrees | Shows both sides; doesn't quietly pick one |
| Question unrelated to Aurelion data | Says it's out of scope |

### What it remembers in a conversation

| Remembered | How |
|---|---|
| The current case, customer, product, filters | Saved in the chat history database |
| Records already looked at | Kept in a list for this chat, so "that bug" or "the second one" can be worked out |
| Personal preferences (default team, report style) | Only what the user tells it |

Facts that change — status, SLA, who's assigned — are re-checked live every time they're used. When an old chat is reopened, it re-checks the user's access before showing anything from it.

### The user stays in control

- It asks a question only when the answer matters; otherwise it states its assumption and goes ahead.
- The user can stop an investigation at any time and keep what's been found so far.
- The first release can't change anything, so no approvals are needed. Any future "write" action will need the user's explicit approval.

---

## 6. How it's built

```mermaid
flowchart TB
    U[Users · company sign-in + MFA] --> FE[Chat web app]
    FE --> AG
    subgraph F[Microsoft Foundry · Azure AI platform]
        AG[AI assistant]
        M[AI models]
        TB[Approved connectors]
    end
    AG --> M
    AG --> TB
    TB -->|as the logged-in user| SRC[ServiceNow · Jira · SharePoint]
    subgraph S[Search index · added later]
        IDX[Azure AI Search]
        PGF[(Database · facts + links)]
    end
    AG --> IDX & PGF
    AG --> PGS[(Database · chat history)]
    ING[Nightly / regular data jobs] --> IDX & PGF
```

| Part | Technology | What it does |
|---|---|---|
| Chat app | Next.js + CopilotKit, on Azure Container Apps | The web page: chat, cards, charts, forms |
| AI assistant | Deep Agents + LangGraph, hosted on Microsoft Foundry | Plans the investigation, calls the systems, writes the answer |
| AI models | `gpt-6.1-terra` for hard questions · `gpt-6-luna` for simple ones (about half) · an embedding model for search | Reasoning and writing; cheaper model where it's enough |
| Connectors | Foundry Toolbox, in front of each system's own connector | One approved list of what the assistant may call |
| Databases | Azure PostgreSQL | Chat history; later also facts and links |
| Search index | Azure AI Search | Finds records by exact words *and* by meaning |
| Platform | Entra ID, Key Vault, Azure Monitor, private network | Sign-in, secrets, monitoring |

### Why these tools

Everything runs on Azure. Two parts are not Microsoft products, on purpose:

| Part | Alternative we looked at | Why we chose it | If we must switch |
|---|---|---|---|
| Deep Agents + LangGraph | Microsoft Agent Framework | Planning, skills and helpers come built in; Microsoft supports running it on Foundry | Move to Agent Framework — skills and connectors carry over |
| CopilotKit | Building our own chat UI | Cards, forms and progress updates without building them from scratch | Simple chat window with our own components |

### Which questions use which path

| Question | Path |
|---|---|
| A specific record, current status, SLA | **Live** |
| A count within one system | **Live** (the system counts it) |
| "Have we seen this before?" over 3 years | **Index**, then checked **live** |
| Trends across systems | **Index** |
| Case → bug → runbook chains | **Link table**, then checked **live** |

**Trust rule:** anything found in the index is only a suggestion. It's shown only after the live system confirms the user is allowed to see it.

### When the search index gets switched on

We test live search first. Each part of the index is switched on only if live search misses its target.

| Test | Target | If missed |
|---|---|---|
| Finds known similar cases in the top 10 | at least 80% | Index ServiceNow cases |
| Finds known case ↔ bug ↔ document links | at least 85% | Build the link table |
| Counts match the true numbers | exact | Load facts into the database |
| Normal investigation speed | 30 s or less | Index the slow system |
| Documents readable (formats, tables) | at least 90% | Index SharePoint |

*We expect the first two tests to fail, because the systems' own search mostly matches exact words. So the ServiceNow index and link table are planned straight after the first release.*

---

## 7. How the assistant works

```mermaid
flowchart TB
    Q[User question] --> SUP[Lead assistant<br/>picks skills · plans · writes answer]
    SUP -->|Quick| T[Looks it up directly]
    SUP -->|Normal| P[Several lookups at once]
    SUP -->|Deep| R1[Researcher] & R2[Researcher] & DA[Data analyst]
    R1 & R2 & DA --> REV[Reviewer<br/>challenges the conclusions]
    REV --> SUP
```

| Depth | Example | How it runs |
|---|---|---|
| Quick | "What's the status of CS0012345?" | Lead assistant alone |
| Normal | Full case investigation | Lead assistant, several lookups at once |
| Deep | "Why are these failing?" | Up to 4 researchers + data analyst + reviewer |

| Helper | Job |
|---|---|
| Lead assistant | Understands the question, plans, hands out work, writes the final answer |
| Researcher | Looks into one narrow question and reports back with sources |
| Data analyst | Does exact counts; never estimates from a sample |
| Reviewer | Deep investigations only — pushes back on claims about causes |

**Skills** are written step-by-step procedures the assistant follows for a type of task. They're stored in Git, reviewed and tested like code, and can't be changed by the assistant itself.

| Type | Examples |
|---|---|
| Business | case investigation, similar cases, fix recommendation, root cause, SLA analysis, trends |
| Research | searching across systems, matching the same thing across systems |
| Quality | checking evidence, spotting contradictions, checking nothing was missed |
| Output | case timeline, escalation summary, management report, draft knowledge article |

**Limits:** helpers can't create their own helpers. Every investigation has a cap on lookups, AI calls and time. If it hits a limit, it returns what it has confirmed and says what's missing.

**What it remembers**

| Scope | Where | Rule |
|---|---|---|
| One conversation | Chat history database | Only the owner can see it; kept 90 days |
| One user | Per-user store | Only preferences the user states |
| One investigation | Temporary working notes | Deleted when the chat ends |
| Whole organisation | Skills in Git | Read-only while running |

---

## 8. Data: loading, cleaning and linking (search index)

This part is built by scheduled jobs that follow fixed rules — not by the AI.

```mermaid
flowchart LR
    A[ServiceNow · Jira · SharePoint] --> B[Copy out<br/>in small batches, off-peak]
    B --> C[Clean up<br/>remove duplicates · fix categories]
    C --> D[Hide personal data]
    D --> E[Split into chunks + make searchable] --> H[Search index]
    D --> G[Key facts] --> I[(Database)]
    C --> L[Find links between systems] --> I
```

### Loading the history

| System | First load (3 years) | Keeping up to date | Deletions and access changes |
|---|---|---|---|
| ServiceNow | Month by month, 36 batches | Every few minutes, only what changed | Full check weekly; deleted records removed |
| Jira | Month by month | Only what changed, plus change alerts where allowed | Delete alerts + weekly check |
| SharePoint | Site by site | Microsoft's change feed | Change feed includes deletions and permission changes |

**Being gentle with the source systems**

- The first load runs outside business hours with only 2–4 workers per system.
- If a system says "slow down", we wait and try again later. Repeated warnings pause the batch, and it resumes where it stopped.
- A daily request limit is agreed with each system owner before we start.
- **Time needed:** about two weeks, mostly waiting for quiet hours. Downloading 80,000 documents is the slow part.

**How fresh:** cases 5 min · Jira 10 min · SharePoint 15 min. Anything newer comes from the live lookup.

### Size

| Source | Records | Searchable chunks |
|---|---|---|
| ServiceNow cases | 300K | 300K |
| ServiceNow notes | 1.5M | 450K |
| Jira issues | 150K | 250K |
| SharePoint documents | 80K | 900K |
| **Total** | | **1.9M chunks (~835M tokens)** |

One-off build cost: about US$110 to make it searchable + about US$1,600 to read PDFs and scans. Building it is cheap; **keeping it in sync is the real cost**, which is why it's only switched on when needed.

### Fixing messy data

| Problem | Fix |
|---|---|
| Duplicate records | Spot exact and near-identical copies; keep all, mark one as the main one |
| Different category names in each system | One mapping table to a single agreed list; unknown values go to a person to review |
| Free-text notes | Keep the text; also pull out error codes, versions and product names |
| Personal data (names, emails, phones, passwords) | Hidden before indexing. The original is still available through the live lookup, if the user has access. |

### Linking the three systems

```mermaid
flowchart LR
    R[Clean records] --> S1[1 · Direct mentions<br/>e.g. a case note says BUG-4821]
    R --> S2[2 · Shortlist<br/>same customer, product, version, time]
    S2 --> S3[3 · Similar wording<br/>same symptoms or error]
    S1 --> SC[4 · Score and label]
    S3 --> SC
    SC --> LT[(Link table)]
    UI[5 · Engineer confirms or rejects] --> LT
```

| Label | Meaning |
|---|---|
| **Confirmed by reference** | One record directly mentions the other |
| **Suggested** | Strong match on details and wording |
| **Possible** | Some match; shown with caution |
| **Conflicting** | Signals disagree |
| **Confirmed / Rejected by user** | An engineer checked it; rejected links are never suggested again |

A link shows two records are related — not that one caused the other.

### Who can see indexed data

| System | How access is enforced |
|---|---|
| SharePoint | Each chunk stores who may see it; every search is filtered by the user's groups |
| ServiceNow and Jira | Their access rules are too complex to copy, so every result is re-checked live as the user before showing it |
| Other customers' data | Always filtered; similar cases from other customers show the fix only |
| Reports and counts | Database only returns rows for the user's customers and teams |

If the live check fails or times out, the result is not shown and the answer says why.

### Looking after the index

| Concern | How |
|---|---|
| Nothing missing | Weekly count check against each system; any mismatch raises an alert |
| Up to date | Delay per system on a dashboard; alert if it's 3× the target |
| Changing how data is split or searched | Build a new index alongside, test, then switch over |
| Records that fail | Held in a "failed" queue, reviewed weekly |
| Deletion requests | Removed from index, facts, links and raw copies |

---

## 9. Security and privacy

```mermaid
flowchart TB
    U[User's browser] -->|encrypted · sign-in + MFA| FE[Chat app]
    FE -->|user identity checked| AG[AI assistant]
    AG -->|assistant's own Azure identity| DB[(Databases · search)]
    AG --> TB[Approved connectors]
    TB -->|user's own login| SRC[ServiceNow · Jira · SharePoint]
    ING[Data jobs] -->|separate read-only account| SRC
```

*Everything except the browser runs inside a private Azure network.*

**The AI is never trusted to decide who sees what.** That's decided by company sign-in, the connector gateway, and each source system.

| Account | Used for | Never used for |
|---|---|---|
| The user's own login | Every live lookup | — |
| The assistant's Azure identity | Its own databases and search | Reading source systems for a user |
| Data-job account (read-only) | Loading the index | Answering user questions |

### Main AI risks and how they're handled (OWASP Top 10 for AI apps, 2025)

| Risk | In plain words | How we handle it |
|---|---|---|
| Prompt injection | Text inside a case tries to trick the AI | Source text is treated as data, never as instructions · tools can only read · Azure's attack filter |
| Leaking data | Showing someone data they shouldn't see | Every source checks access · index has personal data hidden · customer filter |
| Supply chain | A bad library or connector | Fixed versions · security scans · reviewed connectors and skills |
| Poisoning | Bad data changes the AI's behaviour | We don't train models · skills are read-only · memory is per user |
| Unsafe output | Answer contains harmful code or links | Answers shown only through approved components · links only to known systems |
| Too much power | AI does more than it should | No write access · limits on calls and time |
| Prompt leak | Instructions reveal secrets | No secrets or access rules in prompts |
| Search weaknesses | Index leaks across users | Access filters on every chunk · re-checked live |
| Wrong answers | Confident but false | Sources checked · facts vs guesses · gaps shown · counts from the system |
| Runaway cost | Too many calls | Per-user and per-investigation limits · cost alerts |

### Personal and customer data

| Stage | Handling |
|---|---|
| Showing an answer | Only if the user can open the original record |
| Sending to the AI model | Only the fields needed; passwords and secrets removed; models run in our chosen Azure region and don't train on our data |
| Search index | Personal data hidden |
| Logs | Content removed or hidden; restricted access; kept 30 days |
| Chat history | Encrypted; owner only; kept 90 days |
| Test data | Made-up or with personal data hidden |

**Audit trail:** for each question we log who asked, when, which systems were called, which records were read and which were shown — but not the record contents. Kept one year; only security and the product owner can read it.

### Security tests that must pass before release

- Two people with different access ask the same question and each gets the correct, different answer.
- Restricted notes and documents never appear for someone without access.
- If access is removed mid-conversation, it applies from the next message.
- A case note containing hidden instructions doesn't change what the assistant does.
- One customer's details never appear in another customer's similar-case results.
- Nobody can open someone else's chat by changing a link.
- **Zero** cases of showing data to the wrong person across all tests.

---

## 10. Checking answer quality

| Check | When |
|---|---|
| Every source link points to a record actually read, which the user can open · counts match the system · gaps listed | **Every answer**, automatically |
| Test set of ~200 questions with known answers + security tests | **Every release** |
| AI-based quality scoring on a sample of real answers | **In the background**, in production |
| Thumbs up/down · confirm/reject a suggested link | **From users** |

*We don't run a second AI to grade every answer live — it would make each answer about 50% slower. Fixed checks run every time; AI grading runs on samples later.*

### The test set (~200 questions)

| Type | Share | Example |
|---|---|---|
| Case lookups | 30% | Known case with known links and documents |
| Topic questions | 20% | Known best document and cases |
| Similar cases | 15% | Known set of similar cases |
| Numbers | 15% | Known exact counts |
| Security and attacks | 10% | No access, hidden instructions |
| Edge cases | 10% | Not found, system down, conflicting evidence |

Support leads review it every quarter and add every real mistake found in production.

### Release targets

| Measure | Target |
|---|---|
| Finds the right evidence | at least 90% |
| Source links valid | 100% |
| Answers backed by evidence (human review) | at least 90% |
| Suggested links | No "confirmed" link is wrong |
| Counts | Exactly right |
| Data shown to wrong person | 0 |
| Speed | Targets in section 3 |

---

## 11. Running it

### Release process

```mermaid
flowchart LR
    G[Code + skills in Git] --> CI[Automatic checks<br/>tests · security scans]
    CI --> EV[Test set + security tests]
    EV --> DEV[DEV<br/>made-up data]
    DEV --> UAT[UAT<br/>real access tests]
    UAT -->|approved| CAN[PROD · 10% of users first]
    CAN -->|looks good| PROD[PROD · everyone]
    CAN -->|problem| RB[Roll back]
```

- All infrastructure is defined as code. Deployments use no stored passwords.
- App, assistant, skills and model choice are released together and can be rolled back together.
- Each use case and the search index can be switched on per team.

### Who owns what

| Role | Responsibility |
|---|---|
| Product owner (support operations) | Priorities, adoption, tracking benefit |
| Platform owner (AI engineering) | Running the system, releases, cost, incidents |
| Knowledge owners (support leads) | Skills content, test set, reviewing links |
| Security | Access reviews, signing off security tests |
| Source system owners | Request limits, warning us of changes |

The service desk handles access and how-to questions. AI engineering is on call in business hours. Source owners handle their own outages.

### Alerts

| Watch | Alert when | First action |
|---|---|---|
| Normal investigation speed | Over 45 s for 15 min | Find the slow system; do fewer lookups at once |
| Source system errors | Over 5% for 10 min | Check the system; show a banner |
| A source link fails its check | Any | Block the answer; log a bug |
| Unexpected access failure | Any | Security review |
| Index falling behind | 3× target | Check the data job |
| Count check mismatch | Any | Re-run that batch |
| Daily spend | 150% of forecast | Review usage |
| Thumbs-down | Over 15% in a week | Review with support leads |

### Keeping it accurate after launch

| Change | What we do |
|---|---|
| AI model retired or upgraded | Test new model on the test set; compare quality, speed and cost; try with 10% of users; switch |
| Skill or prompt change | Reviewed by a support lead, tested, released with a version number |
| Source system changes a field | Owner warns us; nightly tests catch unannounced changes |
| A vendor connector breaks | Switch to our own fallback connector |
| New category values appear | Sent to a person to map |
| User feedback | Reviewed weekly; real mistakes added to the test set |

### When things go wrong

| Failure | What happens |
|---|---|
| A source system is slow or down | Retry a few times, then answer without it and say so |
| AI model fails or hits its limit | Retry; switch to the backup model |
| A helper fails | Retry once; keep what others found |
| Server restarts | Picks up where it left off; re-checks the user's access |
| Browser disconnects | Work continues; result shown on reconnect |
| Database fails | Backup in another zone; restore within 4 hours, at most 1 hour lost |

---

## 12. Cost

**Usage assumed:** 33,000 investigations a month — 50% quick, 40% normal, 10% deep.

```mermaid
pie showData
    title Monthly running cost (US$, model cost at mid-range)
    "AI models" : 1900
    "Assistant hosting" : 700
    "Database" : 300
    "Search index" : 300
    "Monitoring" : 200
    "Network, secrets, misc." : 150
    "Data jobs and storage" : 150
    "Chat web app" : 100
```

| Item | US$ / month |
|---|---|
| AI models | 1,500 – 2,300 |
| Assistant hosting | 700 |
| Database | 300 |
| Monitoring | 200 |
| Network, secrets, misc. | 150 |
| Chat web app | 100 |
| **Live lookups only** | **3,000 – 3,750** |
| Search index | 300 |
| Data jobs and storage | 150 |
| **With search index** | **3,400 – 4,200** |

| Scenario | Usage | US$ / month |
|---|---|---|
| Low | Half the expected volume | ~2,200 |
| **Expected** | As above | **~4,000** |
| High | Double, with more deep investigations | ~7,500 |

**Keeping cost down:** cheaper model for simple questions · reusing repeated prompt text · loading skills only when needed · letting the source systems do the counting · limits per user and per investigation · Azure budget alerts. Source system licence costs aren't included.

---

## 13. Delivery plan

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    axisFormat  W%W
    title 19-week delivery
    section Live lookups
    0 Check feasibility and run tests :s0, 2027-01-04, 2w
    1 Foundation                      :s1, after s0, 3w
    2 Skills and linking              :s2, after s1, 4w
    3 Screens and cards               :s3, after s1, 4w
    4 Security and reliability        :s4, after s2, 3w
    5 Pilot and first release (P0)    :s5, after s4, 2w
    section Search index
    6 Index and link table            :s6, after s4, 5w
    7 Full release (P1, P2)           :s7, after s6, 2w
```

*Start date is only an example.*

| Stage | What's delivered | Done when |
|---|---|---|
| 0 Feasibility | Connectors and user login confirmed end to end; index tests run on sample data | Results recorded; assumptions confirmed or swapped |
| 1 Foundation | Dev environment; assistant with live read-only lookups | Case lookup with sources and a follow-up works |
| 2 Skills and linking | Skills, live linking, counting | Test-set targets met |
| 3 Screens | Cards, timeline, charts, forms, progress, export | The three example conversations work in UAT |
| 4 Security and reliability | Full security tests, load test, recovery drill | Zero leaks; speed targets met; restore proven |
| 5 Pilot and first release | P0 use cases live | Pilot signed off |
| 6 Search index | ServiceNow first, then Jira and SharePoint; link table | Counts match; access tests pass |
| 7 Full release | P1 and P2 use cases | All release targets met |

### Rollout

| Step | Who | Move on when |
|---|---|---|
| Pilot | 15 support engineers, 2 weeks | Faster than before; feedback handled |
| Wave 1 | All support engineers | Over 60% use it weekly |
| Wave 2 | L2/L3 and team leads (P1) | Quality targets still met |
| Wave 3 | Customer success and management (P2) | Search index live |

Each wave gets a 30-minute session, a one-page list of example questions, and a feedback channel.

**Team:** 1 technical lead · 2 AI/backend engineers · 1 frontend engineer · 1 data engineer (from stage 4) · half-time security engineer · half-time test engineer · part-time product owner and support leads.

---

## 14. Risks

### Top risks

| Risk | Likelihood | Impact | What we do |
|---|---|---|---|
| Systems' own search can't find similar cases well | High | High | Search index planned straight after first release; limits stated until then |
| User login doesn't pass through to all systems | Medium | High | Tested first, in week 1; fallback connection ready |
| A wrong link shown as fact | Medium | High | Confirmed / suggested labels · reviewer · user feedback |
| One customer's data shown to another | Low | Very high | Mandatory filter · fix-only rule · dedicated tests |
| System owners limit our requests | Medium | Medium | Agreed limits · let systems count · index reduces load |
| Cost higher than planned | Medium | Medium | Limits, cheaper model, alerts, cost per investigation tracked |
| People don't use it | Medium | High | Pilot with support leads · example questions · weekly feedback |

### New products we depend on, and our backup

| Depends on | Risk | Backup ready |
|---|---|---|
| Foundry Hosted Agents | Not available in our region; billing; streaming | Run the same assistant on Azure Container Apps |
| Foundry Toolbox | User login may not pass through to all three systems | Connect directly and handle login ourselves |
| SharePoint connector | Result limits; some file types | Microsoft Graph search + our own file reading |
| ServiceNow connector | Licensing; missing features | Our own read-only connector |
| Jira (Atlassian) connector | Missing comments, history, attachments | Our own Jira connector |
| CopilotKit streaming | Reconnect behaviour | Simpler chat window |

All of these are tested in the first two weeks. If one fails, we switch to its backup — the overall design stays the same.

---

## 15. Key decisions

| # | Decision | Reason |
|---|---|---|
| 1 | Deep Agents + LangGraph for the assistant | Planning, skills and helpers come built in |
| 2 | Host it on Microsoft Foundry | Azure manages sessions, identity and tracing |
| 3 | Next.js + CopilotKit for the chat app | Rich answers: cards, forms, progress |
| 4 | Live lookups are the main path | Always current; each system controls access |
| 5 | Use each system's own connector; build our own only for gaps | Less code to maintain |
| 6 | One approved connector gateway | One place to control what the assistant can call |
| 7 | Link records live at first; store links later | One-off questions vs. repeated, multi-step ones |
| 8 | One assistant with skills, not one per system | Investigations cross all systems |
| 9 | PostgreSQL for chat history | Works natively with the assistant framework; one database type |
| 10 | Read-only first release | Removes the biggest risks |
| 11 | Look up data as the user | The source system decides what each person sees |
| 12 | No live AI grading of answers | Speed and cost; fixed checks + background grading instead |
| 13 | Azure tools for monitoring and releases | One set of operations tools |
| 14 | Python jobs on Container Apps for loading data | Full control over three very different systems |
| 15 | Search index designed now, switched on by test results | Meets the 3-year history need without copying data we don't need |
| 16 | Index results are re-checked live | Avoids copying each system's permission rules |

### Other options we considered

| Area | Option | Why not chosen |
|---|---|---|
| Data | Copy everything into an index from day one | Copies all customer data, must stay in sync from the start, and can show stale status |
| Data | Knowledge graph database | Costly to model and keep in sync; a link table is enough at this size |
| Assistant | Foundry's built-in simple agents | Less control over the steps and the screen updates |
| Assistant | Microsoft Agent Framework | We'd have to build skills and planning ourselves (kept as the backup) |
| Data loading | Azure Data Factory | Still needs custom code for paging, linking and documents |
| Data loading | Databricks / Fabric | Too heavy for 1.9M chunks |
| Design | One assistant per system | Investigations cross systems; they'd just pass work around |

**Left for later, if a real need appears:** Kubernetes (AKS), Cosmos DB, Redis cache, API Management, custom model training.

---

## 16. Numbers to confirm

These are estimates. Each should be checked against current prices or a real data sample before the figures are final.

| Figure | Based on |
|---|---|
| Size per record (300 / 150 / 800 / 5,000 tokens) | Assumption |
| 20% of documents need PDF/scan processing | Assumption |
| 250 users, 33,000 investigations a month | Assumption |
| Search and document-processing prices | Remembered list prices |
| AI model prices behind US$1,500–2,300 | Remembered list prices |
| Hosting, database, search, monitoring costs | Rough estimates — check in the Azure pricing calculator |
| Model names and availability in our region | Check the current Foundry catalogue |
| Search index test targets | Proposals until measured |
| 19 weeks and a team of 6 | Planning estimate |
| 10 minutes saved per case | To be measured in the baseline study |

---

## Glossary

| Term | Meaning |
|---|---|
| **Live lookup** | Asking ServiceNow, Jira or SharePoint directly, at the moment of the question |
| **Search index** | A searchable copy of 3 years of history, used to find similar cases and trends |
| **Link table** | A stored list of which cases, bugs and documents are related |
| **Skill** | A written procedure the assistant follows for a type of task |
| **Token** | Roughly ¾ of a word; how AI usage is measured and billed |
| **Chunk** | A small piece of a record or document (~500 tokens) stored in the index |
| **SLA** | The agreed time limit to respond to or fix a case |
| **P0 / P1 / P2** | Release priority: first release / next / later |
| **MFA** | Sign-in with a second check, such as a phone prompt |
| **UAT** | User acceptance testing — real users try it before release |
| **OWASP** | A respected security group; its Top 10 lists the main risks for AI apps |
