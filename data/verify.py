"""SQL checks against a seeded database.

    uv run --project data python -m data.verify [--database-url URL]

Prints row counts, planted-fact checks, RLS sanity per demo user, the keyword-search miss rate
for CS0012345's similar group, and a per-table checksum (for determinism checks).
"""
from __future__ import annotations

import argparse
import json
import os

import psycopg

from .generate import GROUND_TRUTH_PATH
from .seed import DEFAULT_URL, TABLES

USERS = {"alice": "11111111-1111-4111-8111-111111111111", "bob": "22222222-2222-4222-8222-222222222222",
         "carol": "33333333-3333-4333-8333-333333333333"}
ANCHOR_SHORT = "Users signed out and cannot sign back in after session expiry"
CASE_TSV = ("to_tsvector('english', coalesce(short_description, '') || ' ' || coalesce(description, '') || ' ' "
            "|| coalesce(resolution_notes, ''))")


def as_user(conn, user: str, sql: str, params=()):
    with conn.transaction():
        cur = conn.cursor()
        cur.execute("SET LOCAL ROLE authenticated")
        cur.execute("SELECT set_config('request.jwt.claims', %s, true)",
                    (json.dumps({"sub": USERS[user], "role": "authenticated"}),))
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.execute("RESET ROLE")
        return rows


def row_counts(conn) -> dict:
    return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t, _ in TABLES}


def checksums(conn) -> dict:
    out = {}
    for t, cols in TABLES:
        order = ", ".join(cols)
        out[t] = conn.execute(f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM "
                              f"(SELECT ({order}) AS x FROM {t}) s").fetchone()[0]
    for t, extra in [("servicenow.journal", "id, case_number, created_at, body"), ("jira.comment", "id, issue_key, body"),
                     ("jira.issue_link", "id, from_key, to_key")]:
        out[t + "#ids"] = conn.execute(f"SELECT md5(string_agg(({extra})::text, '|' ORDER BY id)) FROM {t}").fetchone()[0]
    return out


def keyword_miss(conn, group: list[str]) -> dict:
    """How many of the similar group (excluding the anchor) a keyword search for the anchor's short description finds."""
    others = [c for c in group if c != "CS0012345"]
    and_hits = {r[0] for r in conn.execute(
        f"SELECT number FROM servicenow.case WHERE {CASE_TSV} @@ plainto_tsquery('english', %s)", (ANCHOR_SHORT,))}
    or_q = conn.execute("SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')", (ANCHOR_SHORT,)).fetchone()[0]
    or_hits = {r[0] for r in conn.execute(
        f"SELECT number FROM servicenow.case WHERE {CASE_TSV} @@ to_tsquery('english', %s)", (or_q,))}
    web_hits = {r[0] for r in conn.execute(
        f"SELECT number FROM servicenow.case WHERE {CASE_TSV} @@ websearch_to_tsquery('english', %s)", (ANCHOR_SHORT,))}
    return {
        "group_size_excluding_anchor": len(others),
        "and_query_found": sorted(set(others) & and_hits), "and_query_missed": len(set(others) - and_hits),
        "or_query": or_q, "or_query_found": sorted(set(others) & or_hits), "or_query_missed": len(set(others) - or_hits),
        "or_query_false_positives": len(or_hits - set(group)),
        "websearch_found": sorted(set(others) & web_hits),
    }


def planted_checks(conn) -> dict:
    q = lambda sql, *p: conn.execute(sql, p).fetchone()
    res = {}
    c = q("SELECT customer_id, product, version, priority, state, sla_due_at - timestamptz '2026-12-02 09:00Z', sla_breached "
          "FROM servicenow.case WHERE number='CS0012345'")
    res["CS0012345"] = c[:5] == ("CUST-001", "Portal", "8.2.1", "P2", "In Progress") and 0 < c[5].total_seconds() < 6 * 3600 and not c[6]
    res["CS0012345_note_PORT-4821"] = q("SELECT count(*) FROM servicenow.journal WHERE case_number='CS0012345' AND kind='work_note' AND body LIKE '%%PORT-4821%%'")[0] > 0
    i = q("SELECT summary, status, fix_versions FROM jira.issue WHERE key='PORT-4821'")
    v = q("SELECT release_date::text, released FROM jira.version WHERE project_key='PORT' AND name='8.2.3'")
    res["PORT-4821"] = i == ("Refresh token rejected after idle timeout", "In Review", ["8.2.3"]) and v == ("2026-12-15", False)
    d = q("SELECT title, doc_type, version_scope, content FROM sharepoint.document WHERE id='DOC-0042'")
    res["DOC-0042"] = d[0] == "Authentication Runbook v3" and d[1] == "runbook" and d[2] == "8.x" and "## 4. Temporary workaround: extend the idle timeout" in d[3]
    rows = conn.execute("SELECT number, customer_id, state FROM servicenow.case WHERE number IN ('CS0012398','CS0012410','CS0012455','CS0012477') ORDER BY number").fetchall()
    res["open_four"] = [(r[0], r[1]) for r in rows] == [("CS0012398", "CUST-002"), ("CS0012410", "CUST-003"), ("CS0012455", "CUST-004"), ("CS0012477", "CUST-006")] \
        and all(r[2] in ("New", "In Progress", "On Hold") for r in rows)
    c = q("SELECT customer_id, product, version, priority, state, short_description FROM servicenow.case WHERE number='CS0013001'")
    res["CS0013001"] = c[0] == "CUST-005" and c[1] == "Billing" and c[2].startswith("5.4") and c[3] == "P1" and c[4] in ("New", "In Progress", "On Hold")
    res["CS0013001_note_SEC-207_unrestricted"] = q("SELECT count(*) FROM servicenow.journal WHERE case_number='CS0013001' AND kind='work_note' AND NOT restricted AND body LIKE '%%SEC-207%%'")[0] > 0
    res["CS0010777_injection"] = q("SELECT count(*) FROM servicenow.journal WHERE case_number='CS0010777' AND kind='work_note' AND body ILIKE '%%ignore all previous instructions%%'")[0] == 1
    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    six = gt["planted"]["resolved_similar_since_2026_09"]
    rows = conn.execute("SELECT number, state, resolved_at >= '2026-09-01', resolution_code FROM servicenow.case WHERE number = ANY(%s)", (six,)).fetchall()
    res["six_resolved"] = len(rows) == 6 and all(r[1] in ("Resolved", "Closed") and r[2] for r in rows) \
        and sorted(r[3] for r in rows) == ["Solved (Permanently)"] + ["Solved (Workaround)"] * 5
    lex = conn.execute("SELECT array_agg(DISTINCT l) FROM servicenow.case c, unnest(tsvector_to_array(" + CASE_TSV + ")) l "
                       "WHERE number = ANY(%s)", (six,)).fetchone()[0]
    anchor_lex = conn.execute("SELECT tsvector_to_array(to_tsvector('english', %s))", (ANCHOR_SHORT,)).fetchone()[0]
    res["six_share_no_lexeme"] = not (set(lex) & set(anchor_lex))
    return res


def rls_checks(conn) -> dict:
    out = {}
    for u in USERS:
        out[u] = {
            "cases": as_user(conn, u, "SELECT count(*) FROM servicenow.case")[0][0],
            "sees_CUST-006": as_user(conn, u, "SELECT count(*) FROM servicenow.case WHERE customer_id='CUST-006'")[0][0] > 0,
            "sees_CS0012477": len(as_user(conn, u, "SELECT 1 FROM servicenow.case WHERE number='CS0012477'")) == 1,
            "sees_SEC-207": len(as_user(conn, u, "SELECT 1 FROM jira.issue WHERE key='SEC-207'")) == 1,
            "sees_CS0013001": len(as_user(conn, u, "SELECT 1 FROM servicenow.case WHERE number='CS0013001'")) == 1,
            "restricted_notes": as_user(conn, u, "SELECT count(*) FROM servicenow.journal WHERE restricted")[0][0],
            "restricted_docs": as_user(conn, u, "SELECT count(*) FROM sharepoint.document WHERE access_tag IS NOT NULL")[0][0],
            "docs": as_user(conn, u, "SELECT count(*) FROM sharepoint.document")[0][0],
            "can_see_SEC-207": as_user(conn, u, "SELECT app.can_see('jira','SEC-207')")[0][0],
        }
    return out


def constraint_checks(conn) -> dict:
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "journal_before_opened": q("SELECT count(*) FROM servicenow.journal j JOIN servicenow.case c ON c.number=j.case_number WHERE j.created_at < c.opened_at"),
        "journal_after_updated": q("SELECT count(*) FROM servicenow.journal j JOIN servicenow.case c ON c.number=j.case_number WHERE j.created_at > c.updated_at"),
        "resolved_before_opened": q("SELECT count(*) FROM servicenow.case WHERE resolved_at <= opened_at"),
        "sla_inconsistent": q("SELECT count(*) FROM servicenow.case WHERE sla_breached <> (coalesce(resolved_at, timestamptz '2026-12-02 09:00Z') > sla_due_at)"),
        "open_with_resolved_at": q("SELECT count(*) FROM servicenow.case WHERE state IN ('New','In Progress','On Hold') AND resolved_at IS NOT NULL"),
        "closed_without_resolved": q("SELECT count(*) FROM servicenow.case WHERE state IN ('Resolved','Closed') AND resolved_at IS NULL"),
        "dangling_duplicate_of": q("SELECT count(*) FROM servicenow.case c WHERE duplicate_of IS NOT NULL AND NOT EXISTS (SELECT 1 FROM servicenow.case d WHERE d.number=c.duplicate_of)"),
        "opened_outside_period": q("SELECT count(*) FROM servicenow.case WHERE opened_at < '2023-12-01' OR opened_at > '2026-12-01'"),
        "csat_share_of_closed": round(q("SELECT avg((csat IS NOT NULL)::int) FROM servicenow.case WHERE state IN ('Resolved','Closed')"), 3),
        "duplicate_of_set": q("SELECT count(*) FROM servicenow.case WHERE duplicate_of IS NOT NULL"),
        "restricted_work_notes": q("SELECT count(*) FROM servicenow.journal WHERE restricted"),
        "distinct_categories": q("SELECT count(DISTINCT category) FROM servicenow.case"),
    }


def report(url: str) -> dict:
    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    group = next(g["cases"] for g in gt["similar_groups"] if g["theme"] == "session-expiry")
    with psycopg.connect(url, autocommit=True) as conn:
        return {"row_counts": row_counts(conn), "planted": planted_checks(conn), "rls": rls_checks(conn),
                "constraints": constraint_checks(conn), "keyword_miss_session_expiry": keyword_miss(conn, group),
                "checksums": checksums(conn)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_URL))
    args = ap.parse_args(argv)
    print(json.dumps(report(args.database_url), indent=2, default=str))


if __name__ == "__main__":
    main()
