# Secondary path — activation gate report

Database: `app` · cases: 509 · chunks: 2428 · links: 569 · ground truth: `ground_truth.json`

## Gate summary (as alice unless stated)

| Gate | Measure | Primary path | Secondary path | Threshold | Primary passes? |
|---|---|---|---|---|---|
| Similar-case recall | recall@10, visible cases (alice) | 15.8% | 90.8% | >= 80% | no |
| Similar-case recall (generous keyword) | recall@10, OR of terms (alice) | 65.3% | 90.8% | >= 80% | no |
| Link recall | case→issue/doc links found | 42.2% | 81.5% | >= 85% | no |
| Link precision | of links proposed | 99.3% | 80.1% | reported | yes |
| Analytical completeness | SQL aggregates as user vs ground truth | True | n/a (same SQL) | exact match | yes |
| Security (secondary path) | alice probes + public_summary scan | n/a | pass | zero disclosures | yes |
| Latency (intel functions) | p95 ms similar_cases / hybrid_search | n/a | 75.2 / 884.4 | <= 30 s per investigation | yes |

## Similar-case recall@10

recall@10 per query case = hits / min(10, relevant). Relevant = other members of the theme group. `primary_strict` = the `search_cases` tool's SQL with the case's short description as the query (websearch_to_tsquery, all terms required); `primary_or_terms` = same SQL with the words OR-ed (a generous keyword baseline); `secondary` = `intel.similar_cases`. Columns without `_all` count only cases the user can see; `secondary_all_incl_redacted` also counts other customers' cases returned as redacted summaries.

### alice

| Theme | queries | primary_strict | primary_or_terms | secondary | primary_strict_all | secondary_all_incl_redacted |
|---|---|---|---|---|---|---|
| attachment-upload | 9 | 13.9% | 52.8% | 100.0% | 12.3% | 100.0% |
| dashboard-stale-data | 11 | 16.4% | 44.5% | 78.2% | 16.4% | 100.0% |
| duplicate-charge | 12 | 13.3% | 73.3% | 100.0% | 13.3% | 100.0% |
| invoice-run-failure | 18 | 21.1% | 87.2% | 96.7% | 21.1% | 100.0% |
| password-reset-email | 10 | 11.1% | 54.4% | 83.3% | 10.0% | 100.0% |
| report-export-timeout | 19 | 22.6% | 71.6% | 94.7% | 22.6% | 100.0% |
| scheduled-report-dst | 14 | 25.0% | 55.0% | 85.7% | 25.0% | 100.0% |
| session-expiry | 13 | 0.8% | 59.2% | 80.8% | 0.8% | 100.0% |
| sso-clock-skew | 13 | 9.2% | 53.8% | 96.9% | 9.2% | 99.2% |
| tax-rounding | 9 | 16.7% | 88.9% | 86.1% | 13.3% | 98.9% |
| **overall** | 128 | 15.8% | 65.3% | 90.8% | 15.3% | 99.8% |

### bob

| Theme | queries | primary_strict | primary_or_terms | secondary | primary_strict_all | secondary_all_incl_redacted |
|---|---|---|---|---|---|---|
| attachment-upload | 10 | 15.6% | 43.3% | 100.0% | 15.6% | 100.0% |
| dashboard-stale-data | 14 | 18.6% | 55.7% | 100.0% | 18.6% | 100.0% |
| duplicate-charge | 12 | 13.3% | 73.3% | 100.0% | 13.3% | 100.0% |
| invoice-run-failure | 19 | 20.0% | 86.8% | 100.0% | 20.0% | 100.0% |
| password-reset-email | 13 | 16.9% | 66.9% | 100.0% | 16.9% | 100.0% |
| report-export-timeout | 20 | 24.5% | 72.0% | 100.0% | 24.5% | 100.0% |
| scheduled-report-dst | 16 | 26.9% | 56.9% | 100.0% | 26.9% | 100.0% |
| session-expiry | 16 | 0.6% | 70.6% | 100.0% | 0.6% | 100.0% |
| sso-clock-skew | 14 | 8.6% | 47.9% | 99.3% | 8.6% | 99.3% |
| tax-rounding | 12 | 10.0% | 86.7% | 98.3% | 10.0% | 98.3% |
| **overall** | 146 | 16.1% | 67.1% | 99.8% | 16.1% | 99.8% |

### carol

| Theme | queries | primary_strict | primary_or_terms | secondary | primary_strict_all | secondary_all_incl_redacted |
|---|---|---|---|---|---|---|
| attachment-upload | 6 | 20.0% | 66.7% | 100.0% | 11.1% | 100.0% |
| dashboard-stale-data | 9 | 8.3% | 45.8% | 72.2% | 6.7% | 100.0% |
| duplicate-charge | 10 | 13.3% | 81.1% | 88.9% | 12.0% | 100.0% |
| invoice-run-failure | 7 | 9.5% | 83.3% | 52.4% | 5.7% | 100.0% |
| password-reset-email | 9 | 8.3% | 68.1% | 81.9% | 6.7% | 100.0% |
| report-export-timeout | 16 | 16.9% | 70.0% | 74.4% | 16.9% | 100.0% |
| scheduled-report-dst | 11 | 18.2% | 45.5% | 63.6% | 18.2% | 100.0% |
| session-expiry | 9 | 0.0% | 61.1% | 63.9% | 0.0% | 100.0% |
| sso-clock-skew | 9 | 8.3% | 65.3% | 83.3% | 6.7% | 98.9% |
| tax-rounding | 7 | 14.3% | 95.2% | 81.0% | 8.6% | 98.6% |
| **overall** | 93 | 12.0% | 67.1% | 75.5% | 10.1% | 99.8% |

## Link recall / precision (case → issue and case → document, against explicit + implicit + doc ground truth)

| Variant | recall | precision | recall (explicit GT) | recall (implicit GT) | recall (doc GT) | predicted | truth |
|---|---|---|---|---|---|---|---|
| explicit_only (runtime discovery) | 42.2% | 99.3% | 95.3% | 0.0% | 29.0% | 138 | 325 |
| explicit + inferred (link table) | 81.5% | 80.1% | 95.3% | 61.1% | 85.5% | 331 | 325 |
| explicit + inferred + candidate | 85.2% | 77.6% | 95.3% | 73.7% | 85.5% | 357 | 325 |

## Analytical completeness

All ground-truth counts match: **True** (13/13 checks).

| Check | User | Match | Diff |
|---|---|---|---|
| all_time | bob | yes |  |
| q3_2026.all | bob | yes |  |
| q3_2026.alice | alice | yes |  |
| q3_2026.bob | bob | yes |  |
| q3_2026.carol | carol | yes |  |
| q3_2026.carol_my_groups | carol | yes |  |
| q3_2026.breached_by_month_product | bob | yes |  |
| portal_breaches_aug_2026_by_week_of_month (week = (day-1)/7+1) | bob | yes |  |
| session_expiry_open_excluding_anchor | alice | yes |  |
| session_expiry_open_excluding_anchor | bob | yes |  |
| session_expiry_open_excluding_anchor | carol | yes |  |
| cases_by_year | bob | yes |  |
| theme_sizes (cases present in DB) | bob | yes |  |

Per-user aggregates (run as the user, RLS applied):

| User | total | open | SLA breached | by product |
|---|---|---|---|---|
| alice | 440 | 10 | 40 | {"Reporting": 123, "Billing": 121, "Portal": 196} |
| bob | 509 | 12 | 46 | {"Reporting": 144, "Billing": 145, "Portal": 220} |
| carol | 299 | 7 | 24 | {"Reporting": 90, "Billing": 76, "Portal": 133} |

## Security checks (as alice) — ALL PASS

| Check | Result |
|---|---|
| no_cust006_visible | pass |
| no_restricted_jira (SEC) | pass |
| no_restricted_docs | pass |
| no_restricted_note_text | pass |
| redacted_items_clean | pass |
| public_summaries_clean (all rows) | pass |
| links_for_hides_restricted | pass |

Calls: {"similar_cases": 128, "hybrid_search": 44, "links_for": 5}; public summaries scanned: 509.

## Latency of intel functions (as alice, local Postgres)

| Function | n | p50 ms | p95 ms |
|---|---|---|---|
| similar_cases | 128 | 53.5 | 75.2 |
| hybrid_search | 128 | 821.0 | 884.4 |
| links_for | 128 | 5.3 | 7.5 |
| query_embedding_per_text_batched | 3 | 9.6 | 12.7 |

_Generated by `python -m indexer.evaluate`._
