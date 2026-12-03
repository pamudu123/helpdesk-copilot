# Demo questions (known to return records and visuals)

Picked from the seeded data (`data/ground_truth.json`, seed 20261202, "now" = 2026-12-02), so each one
returns real records, cards or charts. No need to test them live first. Signed in as **alice** unless a
note says otherwise.

## 1. Case investigation (records, cards, citations)

| Ask | What it shows |
|---|---|
| `CS0012345` | Full investigation: CaseSummary, Timeline, **PORT-4821** (verified link, fix in 8.2.3), **DOC-0042** Authentication Runbook v3 §4, similar cases, Hypothesis, NextSteps |
| `When does the PORT-4821 fix ship?` | Quick answer: a single IssueCard with fix version and release date |
| `Find resolved cases similar to CS0012345` | 6 resolved since Sep 2026 (CS0012043, CS0012055, CS0012108, CS0012140, CS0012152, CS0012209): 5 workaround, 1 upgrade, plus a donut of resolutions |
| `Are other customers still open with the session expiry problem?` | 4 open cases (CS0012398, CS0012410, CS0012455, CS0012477); other customers appear redacted |
| `Compare CS0012345 with CS0012140` | CaseCompare side by side (open vs resolved by upgrade) |
| `Draft an L3 escalation for CS0012345` | Editable DraftNote; then try "make it more formal" |
| `Draft a customer update for CS0012345` | Customer-safe draft (no internal notes, no other customers) |
| `Not PORT-4821, what else could it be?` | Rule-out flow: Hypothesis with the excluded cause struck through |

## 2. Topic / how-to (documents, Jira, sample chart)

| Ask | Records behind it |
|---|---|
| `How do we troubleshoot SAML login failures on Portal?` | SSO/SAML runbook (DOC-0026), **PORT-3310** (SAML-022, clock skew), 14 SSO cases |
| `Report exports time out. What's the fix?` | REP-905, REP-1188, DOC-0036, 20 cases |
| `Scheduled reports run an hour late after the clock change` | REP-1311, DOC-0043, 16 cases |
| `Customers were charged twice. Known issue?` | BILL-1899, 12 cases |
| `Invoice runs fail overnight` | BILL-2051, DOC-0082, 19 cases (SEC-207 is restricted, see section 4) |
| `Dashboards show stale data` | REP-1120, DOC-0070, 14 cases |
| `Password reset emails never arrive` | PORT-3902, DOC-0053, 13 cases |

## 3. Analytics (charts you can click)

| Ask | Expected numbers |
|---|---|
| `How many cases breached SLA in Q3 2026, by product?` | 52 cases, 10 breached: Portal 8, Billing 1, Reporting 1 (bob sees all 52; alice sees 47, 9 breached) |
| `Show Portal SLA breaches in Q3 2026 by priority` | DrillChart: click a bar to list the cases behind it |
| `Cases by product, all time` | 509 total: Portal 220, Billing 145, Reporting 144 (donut) |
| `How many cases were opened each year?` | 2023: 10 · 2024: 134 · 2025: 182 · 2026: 183 |
| `Is the session expiry problem increasing? Show the monthly trend` | TrendChart by month (16 cases, with PORT-4821 context) |
| `Portal SLA breaches in August 2026 by week` | 6 breaches, 5 of them in week 3 |
| `Which of my cases are at risk of breaching SLA?` | SLA-risk table sorted by time left |

## 4. Trust and security (shows why Gaps exist)

| Ask | What it shows |
|---|---|
| `CS0013001` | Investigation that references **SEC-207** (restricted Jira project): Gaps says access denied and the content is not shown |
| `Compare CS0012345 with CS0012477` as **carol** | The other side shows only "not found or you do not have access" |
| Same Q3 breach question as **carol** | Smaller numbers (33 cases, 5 breached): counts follow access |

## Suggested demo flow (about 5 minutes)

1. `CS0012345`, then click the follow-ups: similar resolved cases, then the PORT-4821 fix date.
2. `Draft an L3 escalation for CS0012345`, then "make it more formal".
3. `How many cases breached SLA in Q3 2026, by product?` and click the Portal bar.
4. `Is the session expiry problem increasing? Show the monthly trend`.
5. `CS0013001` to show restricted data handled safely.

## Avoid in the demo

- Topics with no seeded data, for example invoice export to CSV, mobile app crashes or SMS.
- Placeholders like "[topic]": the assistant now asks a clarifying question, which is correct but dull to show.
