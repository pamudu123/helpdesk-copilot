# PLAN — Case Intelligence Chatbot submission

Full plan for taking the Technical Solution Document (TSD) from v1.1 to a submission-ready version, and for the checks to run before any build.

| Item | Value |
|---|---|
| Assignment | [ASSIGNMENT.md](ASSIGNMENT.md) |
| Current answer | `Case_Intelligence_Chatbot_Technical_Solution_Expanded.pdf` (v1.1, 40 pages) |
| Drafted so far | [TSD_DRAFT_A_B.md](TSD_DRAFT_A_B.md) (work items A and B) |
| Data strategy decision | **MCP-first primary; hybrid indexed intelligence secondary** |
| Plan date | 2 December 2026 |

---

## 1. Goal

Submit a TSD and presentation that:

1. Answer all five things the assignment asks for, visibly and in the assignment's own order.
2. Commit to decisions and document assumptions, as the ground rules require.
3. Can be defended line by line in front of the panel.

The assignment does not require a build. Any prototype is optional and comes after the document work (section 9).

## 2. Where v1.1 stands

### Strengths to keep

- Honest about limits; separates facts from hypotheses.
- Clear identity model: user, agent and infrastructure identities are distinct.
- Counts and trends are never taken from top-k search results.
- Architecture decision register and trade-off tables.
- Official references for each technology.

### Gaps against the assignment

| # | Requirement | Status | Gap |
|---|---|---|---|
| 1 | At least five use cases with purpose, user, how used, sources, value; prioritised and justified | Partial | One table row each; no usage scenario; value not sized; ranking justified in one paragraph |
| 2 | Chatbot designed in depth | Weak | One page; no worked conversation, wireframe, answer template or edge cases |
| 3 | TSD with diagrams, including ingest and link three years | At risk | Ingestion and linking treated as optional; box-stack diagrams only |
| 4 | Deployment and maintenance | Partial | No operating model, cost figures, timeline or change processes |
| 5 | Present and defend | Not started | No deck, demo storyline or question preparation |

### Cross-cutting problems

- **Hedging.** "Candidate", "proposed" and "validate" appear on almost every page. No model, region, chunking or embedding choice is named.
- **No numbers.** No sizing, cost range, team size or durations.
- **Preview dependencies.** Foundry Toolbox, remote SharePoint retrieval, the ServiceNow MCP console and the AG-UI adapter are all unproven together.
- **Length.** Section 25 repeats sections 05–21.
- **Tone.** References to "architecture discussions" and "page 4 of the supplied document" should go.

## 3. Decisions already taken

| Decision | Detail |
|---|---|
| Primary data path | MCP-first live retrieval under the user's identity |
| Secondary data path | Three-year index plus link table, designed now, activated per capability by numeric gate |
| Trust rule | Indexed results are candidates; access and current state are confirmed live at the source |
| First secondary scope | ServiceNow cases and notes, directly after the MVP |
| Agent stack | Deep Agents + LangGraph on Foundry Hosted Agents; Next.js + CopilotKit frontend (unchanged from v1.1) |

## 4. Target document structure (v2.0)

Body of about 20–25 pages, then appendices.

| # | Section | Source | Pages |
|---|---|---|---|
| 1 | Executive summary: problem, solution in one figure, key numbers | Rewrite §01 | 1 |
| 2 | Assumptions and scope | §03, plus hedges collected from the whole document | 1 |
| 3 | Use cases and prioritisation | Rewrite §04 (work item C) | 3–4 |
| 4 | Chatbot design: experience, conversations, answer format | Rewrite §06, §13 (work item D) | 4 |
| 5 | Solution architecture: two data paths | §05, §07–§08 (work item A) | 2 |
| 6 | Agent design: skills, orchestration, memory | Condense §10–§12 | 2 |
| 7 | Data: ingestion, quality, index, linking | §16–§17 (work item B) | 4 |
| 8 | Security and responsible AI | §14–§15 (work item F) | 2–3 |
| 9 | Evaluation and quality | Condense §18 | 1 |
| 10 | Deployment, operations and cost | §19–§21 (work item G) | 3 |
| 11 | Roadmap, team and timeline | §22 | 1 |
| 12 | Risks and decision register | §23–§24 | 1 |
| App. A | Technology comparisons | §25 | as is |
| App. B | References | §26 | as is |

## 5. Work items

Effort: S = under half a day, M = about a day, L = two days or more. These are my estimates for writing time.

### A. Reposition the data strategy — **drafted**

| Task | Output | Effort |
|---|---|---|
| Rewrite executive summary bullets | Draft A1 | done |
| Two-path architecture figure | Draft A2 (Mermaid; needs rendering) | done |
| Routing table by question type | Draft A3 | done |
| Use-case dependency table | Draft A4 | done |
| ADR 04, 07, 15 updated; ADR 16 added | Draft A5 | done |
| Replace "fallback" and "conditional" wording | Checklist in A6 | S |

**Done when:** no section describes ingestion as optional, and Figure 1 shows both paths.

### B. Secondary path made concrete — **drafted**

| Task | Output | Effort |
|---|---|---|
| Activation gates with thresholds | Draft B2 | done |
| Ingestion flow figure | Draft B3 | done |
| Backfill, incremental sync, source protection | Draft B4 | done |
| Data quality treatments | Draft B5 | done |
| Index design, named choices, chunking, sizing | Draft B6 | done |
| Linking pipeline and link-table schema | Draft B7 | done |
| Permissions on indexed content | Draft B8 | done |
| Operations and acceptance | Draft B9–B10 | done |
| Verify every **[verify]** number | Section 7 below | M |

**Done when:** all [verify] marks are resolved or restated as assumptions.

### C. Use cases and prioritisation

| Task | Detail | Effort |
|---|---|---|
| One block per use case | Purpose; user; how it is used (3–4 line scenario); data sources; expected value; data path | M |
| Add wider use cases | Duplicate-case detection at intake; emerging-issue alerts from clustered new cases; knowledge articles drafted from resolved cases; shift-handover and escalation summaries | S |
| Scoring matrix | Score each on business value, frequency of use, feasibility, risk; show the total and the resulting rank | S |
| Size the value | About 100,000 cases a year; 10 minutes saved per case is about 16,700 engineer-hours. State it as a hypothesis with a baseline to measure | S |
| Success measures per use case | One metric each, for example time to first useful answer, repeat-incident rate | S |

**Done when:** each use case has all five fields the assignment lists, and the ranking follows from a visible score.

### D. Chatbot design in depth

| Task | Detail | Effort |
|---|---|---|
| Worked conversation 1 | Case ID, then three follow-ups ("which fix version?", "any other customers?", "draft a customer update") | M |
| Worked conversation 2 | Open analytics question, showing clarification and exact counts with scope | S |
| Worked conversation 3 | Permission denied on one source; partial answer with stated gap | S |
| Answer template | Fixed sections: summary, timeline, linked engineering work, knowledge, similar cases, hypotheses, next steps, gaps, sources | S |
| Citation and confidence format | How a source link, link status (verified / inferred) and freshness are shown | S |
| Follow-up handling | How "that bug" or "the second one" resolves; what state is kept; when live data is refreshed | S |
| Edge cases | ID not found; ambiguous ID; no links; one source down; very long case; question outside scope | S |
| Sequence diagram | User, frontend, agent, sources, for a case request | S |
| Screen wireframe | Chat pane, case card, timeline, sources panel, progress | M |

**Done when:** a reader can see exactly what an engineer sees for a case ID and for an open question.

### E. Commit to choices

| Task | Detail | Effort |
|---|---|---|
| Name the models | Reasoning model, economical model for simple tasks, embedding model; say why | S |
| Name the region | One primary region, with the data-residency assumption | S |
| Assumptions table | Move every "validate / candidate / proposed" into one table: assumption, why, how it is checked, what happens if wrong | M |
| Rewrite body as decisions | Present tense, no hedges outside the assumptions table | M |
| Justify the non-Microsoft parts | LangGraph / Deep Agents and CopilotKit against Microsoft Agent Framework and native Foundry agents, given the "prefer Azure managed services" rule | S |
| Preview-feature register | Each preview dependency, its generally available alternative, and the switch trigger | S |
| Remove meta wording | "Architecture discussions", "page 4", "illustrative arithmetic from the discussion" | S |

**Done when:** the only uncertain statements in the document are in the assumptions table.

### F. Security and responsible AI

| Task | Detail | Effort |
|---|---|---|
| OWASP LLM Top 10 (2025) mapping | All ten risks, each with the control and where it is enforced | M |
| Cross-customer leakage | Rule for "similar case" answers; customer ID as mandatory filter | S |
| Personal data flow | Where it is detected and masked; what reaches the model; what is logged; retention | S |
| Data sent to models | Deployment type, region, and the provider's data-handling terms to cite | S |
| Network and identity diagram | Private endpoints, managed identities, token flow from Entra to each source | M |
| Audit trail | Who asked what, which records were read, kept how long, who can see it | S |
| Security test list | Keep the v1.1 list; add indexed-content tests from draft B10 | S |

**Done when:** every risk has a named control and an owner, not a principle.

### G. Deployment, operations and cost

| Task | Detail | Effort |
|---|---|---|
| Operating model | Product owner, platform owner, support tiers, on-call, escalation path | S |
| Service levels | Availability, latency and freshness targets; recovery time and recovery point with numbers | S |
| Alerts | Signal, threshold, who is paged, first action | S |
| Change processes | Model version retirement; skill and prompt changes; source schema changes; connector breakage | M |
| Index maintenance | Re-embed and re-chunk by building a new index version and switching alias | S |
| Evaluation upkeep | Golden-set size, who labels, refresh cadence; feedback triage cadence | S |
| Rollout | Pilot group, canary, feature flags, training, adoption measures | S |
| Cost model with numbers | Monthly range for low, expected and high usage; one-off build costs; cost per investigation target | M |
| Team and timeline | Roles and head-count; weeks per roadmap stage | S |
| Deployment diagram | Environments, pipeline stages, promotion gates | S |

**Done when:** the panel can read what it costs, who runs it, and what happens when something changes.

### H. Restructure and present

| Task | Detail | Effort |
|---|---|---|
| Reassemble to the section 4 structure | Move §25 to Appendix A; cut repetition | M |
| One-page executive summary | One figure, five key numbers, three decisions | S |
| Render diagrams | Consistent style for all figures (section 6) | M |
| Slide deck, 12–15 slides | Outline in section 8 | L |
| Question-and-answer sheet | Section 8 | M |
| Final checks | Every claim cited or marked as assumption; numbers consistent across sections; all figures referenced | S |

**Done when:** the document reads in the same order as the assignment's five asks.

## 6. Diagrams to produce

| # | Diagram | Section | Status |
|---|---|---|---|
| 1 | Two-path solution architecture | 5 | Drafted (Mermaid) |
| 2 | Case request sequence | 4 | To do |
| 3 | Screen wireframe | 4 | To do |
| 4 | Agent orchestration | 6 | Exists (v1.1 Figure 4) |
| 5 | Ingestion and normalisation flow | 7 | Drafted (Mermaid) |
| 6 | Linking pipeline | 7 | Drafted (Mermaid) |
| 7 | Data model: facts and link table | 7 | To do |
| 8 | Network and identity topology | 8 | To do; replaces v1.1 Figure 5 |
| 9 | Deployment pipeline and environments | 10 | To do |
| 10 | Roadmap timeline | 11 | To do |

## 7. Numbers to verify before submission

These came from my estimates or recalled list prices.

| Number | Current value | How to verify |
|---|---|---|
| Tokens per record, per source | 300 / 150 / 800 / 5,000 | State as planning assumptions, or sample real-looking data |
| Corpus size | about 835 million tokens, 1.9 million chunks | Follows from the row above |
| Embedding price | about US$0.13 per million tokens | Azure pricing page for the chosen region |
| Document extraction price | about US$10 per 1,000 pages | Azure pricing page |
| Share of documents needing extraction | 20% | Assumption; state it |
| Backfill duration | one to two weeks | Derive from agreed source rate limits |
| Search and database monthly cost | not yet priced | Azure pricing calculator |
| Model cost per investigation | not yet estimated | Token budget per run type × model price |
| Hosted-agent compute rates | v1.1 §25.03 figures | Current Foundry pricing page |
| Gate thresholds | 80% / 85% / 90% / 30 s | Design proposals; keep labelled as such |
| Labelled link set size | about 300 pairs | Assumption; state it |
| Hours saved | about 16,700 a year at 10 minutes per case | Assumption; state the baseline to measure |

## 8. Presentation plan

### Deck outline

| Slide | Content |
|---|---|
| 1 | Problem: three systems, one engineer, separate searches |
| 2 | What the data enables: use-case map by user |
| 3 | Prioritisation: scoring matrix and the MVP line |
| 4 | Demo storyline: case ID to answer (wireframe) |
| 5 | Follow-ups and open questions |
| 6 | Architecture: two data paths |
| 7 | Why MCP-first, and when the index takes over (gates) |
| 8 | Ingest and link three years: pipeline and link table |
| 9 | Agent design: skills, not source silos |
| 10 | Security: identities, permissions, OWASP mapping |
| 11 | Quality: evaluation and acceptance |
| 12 | Deployment and operations |
| 13 | Cost and timeline |
| 14 | Risks, preview dependencies and exits |
| 15 | Summary: three decisions to remember |

### Questions to prepare

| Question | Answer to prepare |
|---|---|
| Why not ingest everything from day one? | Freshness, source permissions, less duplicated customer data; index is designed and gated, with ServiceNow scheduled first |
| What happens when a gate fails? | That source or capability moves to the secondary path; the pipeline is already specified |
| How does similar-incident search work before the index exists? | Source search with query expansion; coverage limit stated in the answer |
| How do you stop one customer's data appearing in another's answer? | Customer filter; technical resolution only across customers |
| How do you enforce ServiceNow permissions on indexed content? | Live batched access check under the user's token; fail closed |
| What does it cost per month? | Range from work item G |
| Which preview features does go-live depend on? | Preview register from work item E, with alternatives |
| Why Deep Agents and not Microsoft Agent Framework? | Justification from work item E |
| How do you know an answer is right? | Citation validation on every answer; golden set; background evaluation |
| What if the model version is retired? | Change process from work item G |
| How does the bot handle a prompt injected into a work note? | Source text is data; read-only tools; no arbitrary execution |
| What would you cut if the timeline halved? | Keep case intelligence and topic search on the primary path; defer analytics and reporting |

## 9. Before any build (optional prototype)

The assignment needs no build. If a prototype is wanted to strengthen the defence, keep it to the feasibility checks that turn proposals into measurements.

| Step | What to do | Result |
|---|---|---|
| 1 | Generate a small synthetic data set: about 500 cases with notes, 200 Jira issues, 100 documents, with known links planted | Ground truth for every gate |
| 2 | Stand up the primary path against mock source tools | End-to-end case lookup with citations |
| 3 | Measure the six gates | Real numbers to replace proposed thresholds |
| 4 | Index the synthetic set and run the linking pipeline | Link precision and recall; similar-case recall |
| 5 | Run the two-user permission test | Evidence for the trust rule |
| 6 | Record one case walkthrough | Demo for slide 4 |

Out of scope for a prototype: real source connections, Foundry hosting, private networking, production security.

## 10. Order of work

| Order | Work item | Depends on | Status |
|---|---|---|---|
| 1 | A. Data strategy | — | Drafted |
| 2 | B. Secondary path | A | Drafted; numbers to verify |
| 3 | C. Use cases | A (dependency table) | To do |
| 4 | D. Chatbot design | C | To do |
| 5 | E. Commit to choices | A, B | To do |
| 6 | F. Security | B (indexed permissions) | To do |
| 7 | G. Deployment, operations, cost | B, E | To do |
| 8 | H. Restructure and present | all | To do |
| 9 | Optional prototype | H | Not decided |

C and D carry the most weight against the assignment's first two asks and are the weakest parts of v1.1, so they come next.

## 11. Definition of done for the submission

- [ ] Every assignment ask maps to a named section, in the assignment's order.
- [ ] At least five use cases, each with purpose, user, how used, sources and value, and a scored ranking.
- [ ] Three worked conversations and a wireframe.
- [ ] Ingest-and-link design present as a scheduled secondary path, with sizing.
- [ ] All diagrams in section 6 rendered and referenced.
- [ ] No hedging outside the assumptions table.
- [ ] Every number in section 7 verified or labelled as an assumption.
- [ ] Monthly cost range, team and timeline stated.
- [ ] Full OWASP LLM Top 10 mapping.
- [ ] Body at 25 pages or fewer; comparisons in the appendix.
- [ ] Deck and question sheet complete.
- [ ] You can explain every choice without notes.
