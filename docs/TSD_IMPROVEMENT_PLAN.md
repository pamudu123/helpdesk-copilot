# TSD Improvement Plan — Case Intelligence Chatbot

Reviewed: `Case_Intelligence_Chatbot_Technical_Solution_Expanded.pdf` (v1.1, 40 pages) against `ASSIGNMENT.md`.

**Decision taken:** keep **MCP-first** as the primary data path; add the **hybrid approach** (indexed history + link table alongside live lookups) as the **secondary path**.

## 1. What the decision changes in the document

Today the TSD calls ingestion a "conditional fallback" that may never be built. The assignment asks for the three-year ingest-and-link design explicitly, so the secondary path must read as *designed, sized and scheduled*, not as an escape hatch.

| Item | Now (v1.1) | Change to |
|---|---|---|
| Wording | "Conditional ingestion", "fallback", "only if gaps justify" | "Secondary path: hybrid indexed intelligence", with a fixed place in the roadmap |
| ADR 04 / ADR 15 | MCP-first decided; ingestion conditional | ADR 04: MCP-first primary. ADR 15: hybrid secondary, **designed now, activated per capability by gate** |
| Activation | "Measured gap" with no numbers | Numeric gates (section 2 below) |
| Use-case mapping | None | Table: which path serves each use case (section 3 below) |
| Linking | Runtime discovery only; link table "if needed" | Runtime discovery in primary path; persistent link table specified in secondary path |
| Sizing and cost | "No unverified price estimate" | Order-of-magnitude numbers with stated assumptions |

## 2. Activation gates for the secondary path

State these as assumptions to be confirmed in the feasibility stage. The numbers below are proposals to put in the TSD, not measurements.

| Gate | Measure on a labelled test set | Proposed threshold | If missed |
|---|---|---|---|
| Similar-case recall | Known similar cases found in top 10 via source search | at least 80% | Index ServiceNow cases and notes |
| Cross-system link recall | Known case-to-issue-to-document links found at runtime | at least 85% | Build persistent link table |
| Analytical completeness | Counts from source aggregates vs. ground truth | exact match | Load structured facts into PostgreSQL |
| Latency | p95 for a standard investigation | 30 s or less | Index the slow source |
| Source load | API calls per investigation vs. agreed source quota | within quota at peak | Index to take load off the source |
| Document coverage | SharePoint formats and tables retrievable | at least 90% of sampled documents | Index SharePoint with document extraction |

Activation is **per capability and per source**, so the design can end up partly live and partly indexed. That is the hybrid.

## 3. Which path serves which use case

| Use case | Primary (MCP live) | Secondary (hybrid index) | Risk if primary only |
|---|---|---|---|
| Case intelligence by ID | Yes | Enriches with similar cases | Low |
| Topic / knowledge search | Yes | Better recall across sources | Medium |
| Similar incident discovery | Attempt with query expansion | Likely needed | **High** — source search is mostly keyword |
| Root cause investigation | Yes | Link table speeds multi-hop | Medium |
| Resolution recommendation | Yes | Similar resolved cases | Medium |
| Trends and SLA | Source-side aggregates | Cross-system joins | Medium |
| Release impact | Partial | Needs case-to-release links | **High** |
| Customer health | Partial | Needs joined history | **High** |
| Executive reporting | Partial | Yes | High |
| Knowledge gap analysis | No practical route | Yes | **High** |

Be open in the TSD that three or four use cases probably need the secondary path. That is a stronger position than implying live retrieval covers everything.

## 4. Work items, in order

### A. Reposition the data strategy (sections 01, 05, 16, 17, 23, 25.04)
- Apply the wording and ADR changes from section 1.
- Add the gates table and the use-case mapping.
- Redraw Figure 1 with two labelled paths (primary solid, secondary as a designed second lane, not a dashed afterthought).

### B. Make the secondary path concrete (sections 16–17)
- **Linking pipeline**, step by step:
  1. Deterministic: extract Jira keys, case numbers and URLs from work notes, comments and documents.
  2. Candidate matching: same customer, product, component, version, time window.
  3. Semantic matching: embedding similarity on symptom and error text.
  4. Scoring and labelling: verified, inferred, conflicting; store evidence for each link.
  5. Feedback: engineers confirm or reject links in the UI.
- **Link table schema** and a small data model diagram.
- **Data quality**: de-duplication rule, category normalisation map, PII redaction before embedding.
- **Named choices**: embedding model, chunking per content type, hybrid search with semantic re-ranking, index layout.
- **Sizing**: chunk counts, index size, one-off embedding cost, monthly run cost. My rough estimate is about 0.8 billion tokens for the full corpus; verify prices before quoting a figure.
- **Permissions on indexed content**: SharePoint groups as index filters; for ServiceNow and Jira, re-check access live against the source before showing any indexed result.

### C. Expand the use cases (section 04)
- One block per use case: purpose, user, how it is used (a short scenario), data sources, expected value.
- Add a scoring matrix (value, feasibility, risk, data path) to justify the ranking.
- Size the value: about 100,000 cases a year; 10 minutes saved per case is roughly 16,700 engineer-hours.
- Add two or three wider ideas, for example duplicate-case detection at intake, emerging-issue alerts, drafted knowledge articles from resolved cases.

### D. Deepen the chatbot design (section 06)
- Three worked conversations: case ID with follow-ups, open analytics question, permission denied.
- Answer template with citation format and "fact vs. hypothesis" labels.
- Edge cases: ID not found, ambiguous ID, no links found, one source down.
- Sequence diagram for a case request and one screen wireframe.

### E. Commit to choices
- Name the model deployments, region, and frontend and agent versions.
- Move every "validate / candidate / proposed" into one assumptions-and-risks table; write the body text as decisions.
- Strengthen the case for LangGraph / Deep Agents and CopilotKit over Microsoft Agent Framework, since Azure managed services are preferred.
- Remove references to "architecture discussions" and "page 4 of the supplied document".

### F. Security additions (sections 14–15)
- Full OWASP LLM Top 10 mapping table.
- Cross-customer leakage control for "similar case" answers.
- Where PII is redacted, what is sent to the model, data residency.
- Network and identity topology diagram.

### G. Deployment and maintenance (sections 20–22)
- Operating model: owner, support tiers, on-call, runbooks.
- Alert thresholds, recovery targets with numbers.
- Change processes: model version retirement, skill and prompt changes, re-indexing, golden-set upkeep.
- Rollout: pilot group, canary, adoption and training.
- Monthly cost range, team size and a timeline in weeks for each roadmap stage.

### H. Restructure and present
- Target 20–25 pages of body; move section 25 comparisons to an appendix.
- Build a 12–15 slide deck and a question-and-answer sheet. Expect these questions:
  - Why not ingest everything from day one?
  - What happens when a gate fails?
  - How do you stop one customer's data appearing in another's answer?
  - What does it cost per month?
  - Which preview features does go-live depend on?

## 5. Before any build

If you do build a prototype, the feasibility stage should test the gates in section 2 first, on synthetic data. That gives you measured numbers to replace the proposed thresholds and shows the panel the primary/secondary decision is evidence-led.
