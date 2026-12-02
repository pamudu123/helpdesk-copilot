"""History MCP server (secondary path): hybrid search over the intel index, similar cases,
stored cross-source links and cross-source statistics.

All calls go through intel.* security-definer functions (or RLS-protected source tables) as the
calling user. Cases from other customers appear only as redacted items: id/url/title are null
and `fields.redacted` is true; the excerpt is the masked public summary.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from psycopg import Connection
from pydantic import Field

from ..db import one, rows
from ..embedding import EmbeddingUnavailable, to_pgvector
from ..evidence import (SOURCES, bad_request, clamp, envelope, evidence, excerpt, jsonable, norm,
                        norm_id, not_found, parse_ts)
from ..runtime import guard, rt, run_tool

SERVER = "history"
RO = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

REDACTED_TITLE = "Similar case at another customer (details restricted)"

mcp = FastMCP(
    name="history",
    instructions=(
        "Secondary path over a pre-built index of ServiceNow, Jira and SharePoint content "
        "(read-only). Adds what the source systems cannot do: semantic + keyword hybrid search, "
        "similar-case retrieval, stored links between records (with status verified / inferred / "
        "candidate / confirmed and confidence) and cross-source statistics. Results respect the "
        "user's entitlements; similar cases from customers the user cannot see are returned "
        "redacted (no id, customer or title), only as a masked technical summary. Always confirm "
        "important facts in the source systems before citing them."
    ),
)


def _redacted(source: str, record_type: str, snippet: str | None, fields: dict[str, Any]) -> dict[str, Any]:
    item = evidence(source, record_type, None, REDACTED_TITLE, None, snippet or "",
                    {**fields, "redacted": True})
    item["url"] = None
    return item


def _lookup_updated(conn: Connection, ids_by_source: dict[str, set[str]]) -> dict[tuple[str, str], Any]:
    out: dict[tuple[str, str], Any] = {}
    queries = {
        "servicenow": "select number as id, updated_at as ts, short_description as title from servicenow.case where number = any(%s)",
        "jira": "select key as id, updated_at as ts, summary as title from jira.issue where key = any(%s)",
        "sharepoint": "select id, modified_at as ts, title from sharepoint.document where id = any(%s)",
    }
    for src, ids in ids_by_source.items():
        if ids and src in queries:
            for r in rows(conn, queries[src], [list(ids)]):
                out[(src, r["id"])] = r
    return out


def _citable_id(source: str, record_type: str, record_id: str | None, parent_id: str | None) -> str | None:
    if record_type in ("journal", "comment") and parent_id:
        return parent_id
    return record_id


@mcp.tool(annotations=RO)
@guard
async def search_all(
    query: Annotated[str, Field(description="Natural-language description of the problem or topic, e.g. 'users logged out after idle and cannot log back in'.")],
    sources: Annotated[list[Literal["servicenow", "jira", "sharepoint"]] | None, Field(description="Limit to these sources; default all three.")] = None,
    k: Annotated[int, Field(ge=1, le=50, description="Number of results (1-50).")] = 10,
) -> dict[str, Any]:
    """Hybrid (semantic + keyword) search across cases, case notes, Jira issues/comments and
    SharePoint documents from the pre-built index. Finds records that describe the same problem
    in DIFFERENT words — use it when keyword search in the source servers misses things. One item
    per record, best first, with `fields.score` and the matching snippet. Items from other
    customers' cases you cannot see are redacted (`id: null`, `fields.redacted: true`). Verify
    visible items with the source servers (get_case / get_issue / get_document) before relying
    on details."""
    q = (query or "").strip()
    if not q:
        return {"error": {"code": "bad_request", "message": "query is required"}}
    srcs = list(dict.fromkeys(sources or SOURCES))
    if any(s not in SOURCES for s in srcs):
        return {"error": {"code": "bad_request", "message": f"sources must be among {list(SOURCES)}"}}
    kk = clamp(k, 10, 1, 50)
    state: dict[str, Any] = {"vec": None, "semantic": True}

    def pre() -> None:
        try:
            state["vec"] = to_pgvector(rt().embedder.embed_query(q))
        except EmbeddingUnavailable:
            state["semantic"] = False

    def body(conn: Connection) -> dict[str, Any]:
        rs = rows(conn, """select * from intel.hybrid_search(%s::extensions.vector, %s, %s, %s::text[], '{}'::text[], true)""",
                  [state["vec"], q, kk, srcs])
        ids: dict[str, set[str]] = defaultdict(set)
        for r in rs:
            if r["visible"]:
                cid = _citable_id(r["source"], r["record_type"], r["record_id"], r["parent_id"])
                if cid:
                    ids[r["source"]].add(cid)
        meta = _lookup_updated(conn, ids)
        items = []
        for r in rs:
            base = {"score": round(float(r["score"]), 5), "vector_rank": r["vector_rank"],
                    "text_rank": r["text_rank"], "product": r["product"], "version": r["version"]}
            if not r["visible"]:
                items.append(_redacted(r["source"], r["record_type"], r["snippet"], base))
                continue
            cid = _citable_id(r["source"], r["record_type"], r["record_id"], r["parent_id"])
            m = meta.get((r["source"], cid or ""), {})
            title = r["title"] or m.get("title") or cid
            items.append(evidence(r["source"], r["record_type"], cid, title, m.get("ts"), r["snippet"],
                                  {**base, "redacted": False, "chunk_id": r["chunk_id"]}))
        note = None
        if not state["semantic"]:
            note = "Semantic search was unavailable (embedding service error); results use keyword ranking only."
        return envelope(items, None, None, note, truncated=len(items) >= kk)

    return await run_tool(SERVER, "search_all", body, pre=pre)


@mcp.tool(annotations=RO)
@guard
async def find_similar_cases(
    case_number: Annotated[str, Field(description="Anchor case number, e.g. CS0012345.")],
    k: Annotated[int, Field(ge=1, le=50, description="Number of similar cases (1-50).")] = 10,
    include_other_customers: Annotated[bool, Field(description="Include redacted similar cases from customers you cannot see (masked summary only).")] = True,
) -> dict[str, Any]:
    """Find past and open cases most similar to a given case by meaning (embedding similarity),
    even when worded differently; duplicates of the anchor are excluded. Each item has
    `fields.similarity` (0-1). Visible cases include state, customer, resolution code and
    resolution notes so you can see how they were solved; cases from customers you cannot see
    are redacted (`id: null`, `fields.redacted: true`, masked summary only)."""
    num = norm_id(case_number, "case_number")
    kk = clamp(k, 10, 1, 50)

    def body(conn: Connection) -> dict[str, Any]:
        if one(conn, "select 1 as ok from servicenow.case where number = %s", [num]) is None:
            raise not_found("case")
        rs = rows(conn, "select * from intel.similar_cases(%s, %s, %s)", [num, kk, bool(include_other_customers)])
        visible_ids = [r["record_id"] for r in rs if r["visible"] and r["record_id"]]
        cases = {r["number"]: r for r in rows(conn, """
            select number, customer_id, state, priority, product, version, resolution_code, resolution_notes,
                   opened_at, resolved_at, updated_at, short_description
            from servicenow.case where number = any(%s)""", [visible_ids])}
        items = []
        for r in rs:
            sim = round(float(r["similarity"]), 4) if r["similarity"] is not None else None
            base = {"similarity": sim, "product": r["product"], "version": r["version"]}
            if not r["visible"]:
                items.append(_redacted("servicenow", "case", r["snippet"], base))
                continue
            c = cases.get(r["record_id"], {})
            items.append(evidence("servicenow", "case", r["record_id"], r["title"] or c.get("short_description"),
                                  c.get("updated_at"), r["snippet"], {
                                      **base, "redacted": False, "customer_id": c.get("customer_id"),
                                      "state": c.get("state"), "priority": c.get("priority"),
                                      "resolution_code": c.get("resolution_code"),
                                      "resolution_notes": excerpt(c.get("resolution_notes"), limit=400) or None,
                                      "opened_at": c.get("opened_at"), "resolved_at": c.get("resolved_at")}))
        note = "No similar cases found (the case may not be indexed yet)." if not rs else None
        return envelope(items, None, None, note, truncated=len(items) >= kk)

    return await run_tool(SERVER, "find_similar_cases", body)


@mcp.tool(annotations=RO)
@guard
async def get_links(
    source: Annotated[Literal["servicenow", "jira", "sharepoint"], Field(description="Source of the record.")],
    id: Annotated[str, Field(description="Record ID: case number, issue key or document ID.")],
) -> dict[str, Any]:
    """Stored links between a record and records in other systems (case→Jira issue it references
    or is fixed by, case→runbook it is documented in, case→similar case). Each item describes the
    OTHER record with `fields.link_type` (references | fixed_by | documented_in | similar_to),
    `fields.status` (verified = explicit reference found; inferred / candidate = machine-suggested;
    confirmed = engineer-confirmed), `fields.confidence`, `fields.evidence` and `fields.link_id`.
    Treat inferred/candidate links as hypotheses, not facts. Rejected links and links to records
    you cannot access are omitted."""
    if source not in SOURCES:
        return {"error": {"code": "bad_request", "message": f"source must be one of {list(SOURCES)}"}}
    rid = norm_id(id, "id")

    def body(conn: Connection) -> dict[str, Any]:
        vis = one(conn, "select app.can_see(%s, %s) as v", [source, rid])
        if not vis or not vis["v"]:
            raise not_found("record")
        rs = [r for r in rows(conn, "select * from intel.links_for(%s, %s)", [source, rid])
              if r["other_visible"] and r["other_id"]]
        ids: dict[str, set[str]] = defaultdict(set)
        for r in rs:
            ids[r["other_source"]].add(r["other_id"])
        meta = _lookup_updated(conn, ids)
        items = []
        for r in rs:
            m = meta.get((r["other_source"], r["other_id"]), {})
            ev = r["evidence"] or {}
            ex = ev.get("summary") or ev.get("snippet") or ev.get("text") if isinstance(ev, dict) else None
            items.append(evidence(r["other_source"], "link", r["other_id"], m.get("title") or r["other_id"],
                                  m.get("ts"), ex or f"{r['link_type']} ({r['status']})", {
                                      "link_id": r["link_id"], "link_type": r["link_type"], "status": r["status"],
                                      "confidence": r["confidence"], "evidence": ev, "method": r["method"],
                                      "direction": r["direction"], "from": {"source": source, "id": rid}}))
        return envelope(items, len(items), None)

    return await run_tool(SERVER, "get_links", body)


@mcp.tool(annotations=RO)
@guard
async def cross_source_stats(
    stat: Annotated[Literal["cases_by_linked_issue", "cases_by_fix_version"], Field(description="cases_by_linked_issue: number of cases linked to each Jira issue. cases_by_fix_version: number of cases whose linked issue is fixed in each fix version.")],
    product: Annotated[str | None, Field(description="Only cases for this product (Portal, Billing, Reporting).")] = None,
    opened_after: Annotated[str | None, Field(description="Only cases opened on/after this ISO date.")] = None,
    opened_before: Annotated[str | None, Field(description="Only cases opened before this ISO date.")] = None,
) -> dict[str, Any]:
    """Cross-source statistics joining cases with the Jira issues they are linked to (stored
    links of type references/fixed_by). Exact counts over cases and issues you can see. Each row:
    {"group": {...}, "count": n (distinct cases with a verified, confirmed or inferred link),
    "verified_count": n (verified or confirmed only), "candidate_count": n (unreviewed
    candidates, not included in count)}. Answers e.g. "which engineering issues drive the most
    cases" or "how many cases will fix version 8.2.3 resolve"."""
    where = ["l.other_source = 'jira'", "l.other_visible", "l.link_type in ('references', 'fixed_by')"]
    params: dict[str, Any] = {}
    applied: dict[str, Any] = {}
    if (v := norm(product)):
        where.append("lower(c.product) = lower(%(product)s)"); params["product"] = v; applied["product"] = v
    try:
        if (v := parse_ts(opened_after, "opened_after")):
            where.append("c.opened_at >= %(oa)s"); params["oa"] = v; applied["opened_after"] = opened_after
        if (v := parse_ts(opened_before, "opened_before")):
            where.append("c.opened_at < %(ob)s"); params["ob"] = v; applied["opened_before"] = opened_before
    except Exception as exc:
        return {"error": {"code": "bad_request", "message": str(exc)}}

    def body(conn: Connection) -> dict[str, Any]:
        # Runs as the user: RLS limits servicenow.case and jira.issue; intel.links_for applies
        # visibility to the other end of every link.
        base = f"""
          select c.number, l.status, i.key, i.summary, i.status as issue_status, i.project_key, i.fix_versions
          from servicenow.case c
          cross join lateral intel.links_for('servicenow', c.number) l
          join jira.issue i on i.key = l.other_id
          where {' and '.join(where)}"""
        counts = """count(distinct number) filter (where status in ('verified', 'confirmed', 'inferred'))::int as n,
                    count(distinct number) filter (where status in ('verified', 'confirmed'))::int as nv,
                    count(distinct number) filter (where status in ('candidate', 'conflicting'))::int as nc"""
        if stat == "cases_by_linked_issue":
            sql = f"""with b as ({base}) select key, summary, issue_status, fix_versions, {counts}
                      from b group by key, summary, issue_status, fix_versions order by n desc, nc desc, key limit 500"""
            rs = rows(conn, sql, params)
            out = [{"group": {"issue_key": r["key"], "summary": r["summary"], "status": r["issue_status"],
                              "fix_versions": r["fix_versions"], "url": f"/records/jira/{r['key']}"},
                    "count": r["n"], "verified_count": r["nv"], "candidate_count": r["nc"]} for r in rs]
        else:
            sql = f"""with b as ({base}),
                      u as (select b.*, coalesce(fv, '(none)') as fix_version
                            from b left join lateral unnest(b.fix_versions) fv on true)
                      select u.project_key, u.fix_version, v.release_date, v.released, {counts}
                      from u left join jira.version v on v.project_key = u.project_key and v.name = u.fix_version
                      group by u.project_key, u.fix_version, v.release_date, v.released
                      order by n desc, u.project_key, u.fix_version limit 500"""
            rs = rows(conn, sql, params)
            out = [{"group": {"project": r["project_key"], "fix_version": r["fix_version"],
                              "release_date": r["release_date"], "released": r["released"]},
                    "count": r["n"], "verified_count": r["nv"], "candidate_count": r["nc"]} for r in rs]
        tot = one(conn, f"""with b as ({base}) select count(distinct number) filter
                            (where status in ('verified', 'confirmed', 'inferred'))::int as n from b""", params)
        return {"stat": stat, "rows": jsonable(out), "total": tot["n"] if tot else 0, "filters": jsonable(applied),
                "coverage_note": "Counts cover only cases and issues you can see, and only links stored in the index."}

    return await run_tool(SERVER, "cross_source_stats", body)
