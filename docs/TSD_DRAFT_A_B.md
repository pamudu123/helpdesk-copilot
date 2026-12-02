# TSD revised sections — A (data strategy) and B (secondary path)

Draft text to replace parts of TSD v1.1. Section numbers refer to the current PDF.
Items marked **[verify]** are my estimates or recalled list prices; check them before submission.

---

# Part A — Data strategy repositioning

## A1. Executive summary (replaces the "Why this design" bullets in §01)

- **Primary path: MCP-first live retrieval.** The agent reads ServiceNow, Jira and SharePoint through their own tools under the signed-in user's identity. Answers are current, and each source keeps enforcing its own permissions.
- **Secondary path: hybrid indexed intelligence.** A three-year index and a cross-system link table sit alongside the live path. They serve the questions live search cannot answer well: similar incidents, cross-system trends and multi-hop links.
- **The secondary path is designed and sized in this document** (§16–17). It is switched on per capability and per source when a numeric gate fails (§16.2), not left as an open option.
- **Live source always wins.** Indexed content is used to find candidates; current state and access rights are confirmed against the source before anything is shown.
- Deep Agents skills, planning and memory are configured, not rebuilt. Mandatory LLM grading stays off the interactive path.

## A2. Two-path architecture (replaces Figure 1 in §05)

```mermaid
flowchart TB
    U[Support engineer<br/>Entra ID sign-in] --> FE[Next.js + CopilotKit<br/>Azure Container Apps]
    FE --> AG[Deep Agents on Foundry Hosted Agents<br/>skills, planning, subagents]

    subgraph P[Primary path - live, user-delegated]
        SN[ServiceNow MCP]
        JR[Jira Rovo MCP]
        SP[SharePoint remote retrieval / Graph]
    end

    subgraph S[Secondary path - hybrid indexed intelligence]
        IDX[Azure AI Search<br/>hybrid + semantic ranking]
        PG[(PostgreSQL<br/>facts + link table)]
    end

    AG -->|exact lookup, current state| P
    AG -->|similar cases, trends, links| S
    S -. candidate IDs .-> AG
    AG -->|confirm access + freshness| P

    ING[Ingestion jobs<br/>backfill + incremental] --> IDX
    ING --> PG
    SRC[Source APIs] --> ING
```

*Figure 1. Primary and secondary data paths. Indexed results are candidates; the source confirms access and current state.*

## A3. Routing rule (add to §08 "Retrieval routing")

| Question type | Path | Reason |
|---|---|---|
| Exact case, issue or document; current status or SLA | Primary | Must be current and permission-checked at source |
| Topic search in one source | Primary | Source search is adequate for scoped keyword queries |
| "Have we seen this before?" across three years | Secondary, then primary to confirm | Needs semantic recall over 1.8 million records |
| Counts and trends within one source | Primary (source aggregates) | Exact and cheap |
| Counts and trends across sources | Secondary (PostgreSQL) | Sources cannot join each other's data |
| Case to defect to runbook chain | Secondary link table, then primary | Runtime discovery is slow and repeats work |
| Secondary path not yet active for a source | Primary, with a stated coverage limit | Never present a sample as complete |

## A4. Use-case dependency (add to §04)

| Use case | Primary alone | Needs secondary |
|---|---|---|
| Case intelligence by ID | Yes | Enrichment only |
| Topic / knowledge search | Yes | Improves recall |
| Similar incident discovery | Limited | **Yes** |
| Root cause investigation | Yes | Speeds multi-hop |
| Resolution recommendation | Yes | Similar resolved cases |
| Trends and SLA | Yes, per source | Cross-system only |
| Release impact | Partial | **Yes** |
| Customer health | Partial | **Yes** |
| Executive reporting | Partial | **Yes** |
| Knowledge gap analysis | No | **Yes** |

The MVP ships the primary path. The secondary path is planned for the stage directly after, starting with ServiceNow cases and notes, because similar-incident discovery is a P0 use case.

## A5. ADR changes (§23)

| ADR | Decision | Rationale / status |
|---|---|---|
| 04 | MCP-first live retrieval is the **primary** path | Freshness and source-enforced permissions. Decided. |
| 07 | Runtime link discovery in the primary path; **persistent link table** in the secondary path | Runtime for one-off questions; stored links for repeated and multi-hop ones. Decided. |
| 15 | Hybrid indexed intelligence is the **secondary** path: designed now, activated per capability by gate | Meets the three-year ingest-and-link requirement without duplicating data that is not needed. Decided; activation gated. |
| 16 (new) | Indexed results are candidates only; access and current state are confirmed live | Avoids replicating ServiceNow and Jira permission logic. Decided. |

## A6. Wording changes elsewhere

- §03 "Data" row: replace "No full replication or graph database initially; conditional ingestion if needed" with "Live retrieval first; three-year index and link table as the secondary path (§16–17)."
- §16 title: "Conditional ingestion: when and how" becomes "Secondary path: hybrid indexed intelligence".
- §22 roadmap stage 5: "Conditional data layer" becomes "Secondary path activation", with ServiceNow cases and notes as the first scope.
- §25.04: move "Hybrid live + indexed intelligence" from an alternative to the selected secondary approach.
- Replace "fallback" with "secondary path" throughout.

---

# Part B — Secondary path: hybrid indexed intelligence

## B1. Purpose and principles (§16.1)

The secondary path gives the agent three things the live path cannot: semantic search over the full three-year history, exact cross-system analytics, and stored links between cases, issues and documents.

1. **Sources stay authoritative.** The index holds searchable text, metadata and links, not a system of record.
2. **Candidates, then confirmation.** Every indexed hit is re-read or access-checked at the source before display.
3. **Complete within declared scope.** When a source is indexed, all eligible records in scope are indexed and reconciled. No convenience samples.
4. **Deterministic pipeline.** Ingestion is scheduled code, not an agent.

## B2. Activation gates (§16.2)

Measured in the feasibility stage on a labelled test set. Thresholds are design proposals until measured.

| Gate | Measure | Threshold | Action if missed |
|---|---|---|---|
| Similar-case recall | Known similar cases in top 10 from source search | at least 80% | Index ServiceNow cases and notes |
| Link recall | Known case-issue-document links found at runtime | at least 85% | Build the link table |
| Analytical completeness | Source aggregates vs. ground truth | exact match | Load structured facts to PostgreSQL |
| Latency | p95, standard investigation | 30 s or less | Index the slow source |
| Source load | API calls per investigation at peak | within agreed quota | Index to relieve the source |
| Document coverage | SharePoint formats and tables retrievable | at least 90% of sample | Index SharePoint with extraction |

Planning assumption: the similar-case and link gates will be missed, so ServiceNow indexing and the link table are scheduled, not speculative.

## B3. Ingestion flow (§16.3, replaces Figure 6)

```mermaid
flowchart LR
    A[ServiceNow Table API<br/>Jira REST<br/>Microsoft Graph] --> B[Extract jobs<br/>Container Apps Jobs<br/>windowed + checkpointed]
    B --> C[Blob Storage<br/>raw landing, short retention]
    C --> D[Normalise<br/>dedupe, map categories]
    D --> E[Redact PII]
    E --> F[Chunk + embed]
    E --> G[Structured facts]
    F --> H[Azure AI Search]
    G --> I[(PostgreSQL)]
    D --> J[Link pipeline]
    J --> I
    K[Reconciliation<br/>counts, deletes, ACL changes] --> H
    K --> I
```

*Figure 6. Ingestion, normalisation and linking. Service Bus carries batch manifests between stages with retries and a dead-letter queue.*

## B4. Backfill and incremental sync (§17.1)

| Source | Backfill | Incremental | Deletes and permission changes |
|---|---|---|---|
| ServiceNow | Table API, 36 monthly windows on created date, stable sort on `sys_id`; journal entries and attachments fetched as child entities | `sys_updated_on` watermark with a 5-minute overlap | Weekly ID reconciliation; removed records purged from index |
| Jira | JQL by created-date window with page tokens; comments, changelog, links expanded | `updated >=` watermark; webhooks where allowed | Webhook delete events plus weekly reconciliation |
| SharePoint | Enumerate sites and libraries; Graph drive delta from an initial token | Stored delta links per drive | Delta reports deletions and permission changes |

**Protecting the source systems**

- Run backfill off-peak with fixed low concurrency per source (start at 2–4 workers).
- Honour `Retry-After`; exponential backoff with jitter; stop a window after repeated throttling.
- Agree a daily call budget with each system owner before starting.
- Start incremental sync at a captured boundary while backfill runs, then deduplicate on source ID.

**Expected duration [verify]:** record extraction is small (about 1.8 million ServiceNow rows and 150,000 Jira issues). SharePoint document download and extraction of 80,000 files is the slow part. Plan one to two weeks elapsed including reconciliation, most of it waiting on throttled off-peak windows.

**Target freshness:** cases and notes 5 minutes, Jira 10 minutes, SharePoint 15 minutes. The live path covers anything newer.

## B5. Data quality (§17.2)

| Problem in the brief | Treatment |
|---|---|
| Duplicates | Exact: hash of normalised text per source ID. Near-duplicate: embedding similarity above a threshold within the same customer and 7-day window; keep all records, mark a canonical one |
| Inconsistent categories | Mapping table from each source's category, component and product values to one controlled list; unmapped values go to a review queue, not a guess |
| Free text | Keep original text for search; extract error codes, versions and product names into fields |
| Personal data | Detect and mask names, emails, phone numbers and credentials before embedding (Azure AI Language PII detection). Customer account ID stays as a structured, access-controlled field |
| Weak links | Link pipeline, B7 |

The index holds the redacted copy. An engineer who needs the unredacted record opens it through the live path under their own permissions.

## B6. Index design (§17.3)

**Named choices**

| Decision | Choice | Why |
|---|---|---|
| Search service | Azure AI Search, hybrid (keyword + vector) with semantic re-ranking | Error codes and IDs need exact match; symptoms need semantic match |
| Embedding model | `text-embedding-3-large` on Foundry, reduced to 1,024 dimensions | Good quality; a third of the vector storage of full size |
| Document extraction | Native parsers for Word, PowerPoint and Excel; Azure AI Document Intelligence layout for PDFs and scans | Keeps the expensive extractor for files that need it |
| Structured store | Azure Database for PostgreSQL (same server class as agent state, separate database) | Exact counts, joins, link table |
| Index layout | One index per source, shared field names | Independent re-indexing and activation per source |

**Chunking**

| Content | Chunk rule |
|---|---|
| Case | One chunk: short description, description, resolution notes, key fields |
| Comments and work notes | Grouped per case in time order, about 500 tokens per chunk; work notes flagged separately from customer-visible comments |
| Jira issue | Summary and description as one chunk; comments grouped as above |
| Documents | By heading or section, about 500 tokens, 10% overlap; tables kept whole; page or slide number stored |

**Common fields:** chunk ID, source, source record ID, parent ID, source URL, title, content, vector, customer ID, product, component, version, record type, created and updated times, access tags, content hash, pipeline version.

**Sizing [verify — my estimates]**

| Source | Records | Assumed tokens each | Tokens | Chunks |
|---|---|---|---|---|
| ServiceNow cases | 300,000 | 300 | 90 M | 300,000 |
| ServiceNow notes | 1,500,000 | 150 | 225 M | 450,000 |
| Jira issues with comments | 150,000 | 800 | 120 M | 250,000 |
| SharePoint documents | 80,000 | 5,000 | 400 M | 900,000 |
| **Total** | | | **about 835 M** | **about 1.9 M** |

- Vector storage at 1,024 dimensions: 1.9 M × 1,024 × 4 bytes is about 7.8 GB before compression.
- One-off embedding cost: 835 M tokens at about US$0.13 per million is roughly **US$110 [verify price]**.
- One-off document extraction is the larger cost. If 20% of documents need Document Intelligence at about 10 pages each, that is 160,000 pages; at about US$10 per 1,000 pages, roughly **US$1,600 [verify price]**.
- Monthly run cost is dominated by the search service tier and PostgreSQL, not by embeddings. Price both in the Azure calculator for the chosen region.

The conclusion to state in the TSD: the one-off build cost is small. The real cost of the secondary path is operating it (sync, deletes, permissions), which is why it is activated by gate and not by default.

## B7. Linking pipeline (§17.4)

```mermaid
flowchart LR
    R[Normalised records] --> S1[1. Explicit references<br/>IDs and URLs in text and fields]
    R --> S2[2. Candidate blocking<br/>customer, product, component,<br/>version, time window]
    S2 --> S3[3. Semantic match<br/>symptom and error similarity]
    S1 --> SC[4. Score + label]
    S3 --> SC
    SC --> LT[(Link table)]
    UI[5. Engineer confirms / rejects] --> LT
```

| Step | Method | Output |
|---|---|---|
| 1. Explicit references | Pattern match for Jira keys, case numbers and source URLs in work notes, comments, descriptions and documents; ServiceNow-to-Jira integration fields where present | Links labelled **verified** |
| 2. Candidate blocking | For each case, shortlist issues and documents sharing customer, product, component or version, within a time window around the case | Small candidate set, avoids comparing everything with everything |
| 3. Semantic match | Embedding similarity on symptom, error code and resolution text within the shortlist | Similarity score per candidate |
| 4. Score and label | Combine signals into a confidence score; above the upper threshold **inferred**, between thresholds **candidate**, contradictory signals **conflicting** | Row in link table with evidence |
| 5. Feedback | Engineers confirm or reject links in the chat UI | Label becomes **confirmed** or **rejected**; feeds threshold tuning |

Rules:

- An explicit reference proves a link exists, not that the defect caused the case. Causal claims stay with the agent's evidence review.
- Rejected links are kept, so the pipeline does not propose them again.
- Thresholds are tuned on a labelled set of about 300 known linked and unlinked pairs; report precision and recall per link type.

**Link table**

```sql
CREATE TABLE record_link (
    link_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    from_source    TEXT NOT NULL,   -- servicenow | jira | sharepoint
    from_id        TEXT NOT NULL,
    to_source      TEXT NOT NULL,
    to_id          TEXT NOT NULL,
    link_type      TEXT NOT NULL,   -- references | similar_to | fixed_by | documented_in
    status         TEXT NOT NULL,   -- verified | inferred | candidate | conflicting | confirmed | rejected
    confidence     NUMERIC(4,3),
    evidence       JSONB NOT NULL,  -- matched text span, fields, scores
    method         TEXT NOT NULL,   -- explicit | blocking+semantic | user
    pipeline_ver   TEXT NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_by    TEXT,
    reviewed_at    TIMESTAMPTZ,
    UNIQUE (from_source, from_id, to_source, to_id, link_type)
);
```

Supporting tables: `case_fact`, `issue_fact`, `document_fact` (structured fields for analytics), `category_map`, `ingest_checkpoint`.

## B8. Permissions on indexed content (§17.5)

| Source | Control |
|---|---|
| SharePoint | Store the Entra group and user IDs with access on each chunk; filter every query by the caller's group membership. Permission changes arrive through Graph delta |
| ServiceNow | Access rules are scripted and cannot be copied reliably. After search, check the candidate record IDs in one batched call under the user's own token; drop anything not returned |
| Jira | Same pattern: one JQL `key in (...)` call under the user's token; drop anything not returned |
| Cross-customer | Customer ID is a mandatory filter field; "similar case" results from other customers show the technical resolution only, never customer names or details, unless the user has access to that account |
| Analytics tables | Row-level security in PostgreSQL by customer and assignment group |

Fail closed: if the confirmation call fails or times out, the indexed result is not shown and the answer states that the source could not be confirmed.

Cost of this design: one extra source call per source per query. That is accepted in exchange for not maintaining a copy of two permission models.

## B9. Operating the secondary path (§17.6)

| Concern | Control |
|---|---|
| Completeness | Weekly count and ID reconciliation per source and window; mismatches raise an alert |
| Freshness | Sync lag per source on the dashboard; alert at 3× target |
| Re-embedding or re-chunking | Build a new index version beside the old one, compare on the golden set, then switch the alias |
| Failed records | Dead-letter queue with reason; reviewed weekly; quarantine for unparseable files |
| Deletion requests | Purge by source ID across index, facts, links and raw landing zone |
| Raw data retention | Short (for example 30 days) in Blob, for replay only |

## B10. Acceptance for the secondary path

- No missing eligible records in reconciliation for the activated scope.
- Similar-case recall at 10 and link precision and recall meet the agreed thresholds on the labelled set.
- Two-user permission test: a user never sees an indexed result they cannot open at the source.
- Revoked access takes effect on the next query (live confirmation), not on the next sync.
- Deleted source records disappear from answers within one reconciliation cycle.
