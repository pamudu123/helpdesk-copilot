"""Mock ServiceNow MCP server: customer support cases and their journal (comments, work notes)."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from psycopg import Connection
from pydantic import BaseModel, Field

from .. import sla
from ..db import one, rows
from ..evidence import (bad_request, clamp, decode_cursor, envelope, evidence, excerpt, jsonable,
                        norm, norm_id, not_found, page, parse_ts)
from ..fts import pick_query
from ..runtime import guard, run_tool

SERVER = "servicenow"
RO = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

# Must match the expression of index servicenow.case_fts exactly so the GIN index is used.
CASE_TSV = ("to_tsvector('english', coalesce(c.short_description, '') || ' ' || "
            "coalesce(c.description, '') || ' ' || coalesce(c.resolution_notes, ''))")
CASE_TEXT = ("coalesce(c.short_description, '') || '. ' || coalesce(c.description, '') || ' ' || "
             "coalesce(c.resolution_notes, '')")
HEADLINE_OPTS = ('MaxWords=60, MinWords=20, MaxFragments=2, FragmentDelimiter=" … ", '
                 'StartSel="", StopSel=""')

CASE_COLUMNS = """c.number, c.customer_id, cu.name as customer_name, c.contact_name, c.contact_email,
  c.product, c.version, c.category, c.subcategory, c.priority, c.state, c.assignment_group,
  c.assigned_to, c.short_description, c.description, c.resolution_code, c.resolution_notes,
  c.opened_at, c.resolved_at, c.closed_at, c.sla_due_at, c.sla_breached, c.csat, c.duplicate_of,
  c.updated_at"""

SUMMARY_FIELDS = ("customer_id", "customer_name", "product", "version", "category", "priority", "state",
                  "assignment_group", "assigned_to", "opened_at", "resolved_at", "resolution_code",
                  "sla_due_at", "sla_breached")

STATES = ("New", "In Progress", "On Hold", "Resolved", "Closed")
PRIORITIES = ("P1", "P2", "P3", "P4")

mcp = FastMCP(
    name="servicenow",
    instructions=(
        "Mock ServiceNow customer-support system (read-only). Holds support cases (IDs like "
        "CS0012345) with customer, product/version, priority, state, SLA and resolution, plus each "
        "case's journal of customer comments and internal work notes. Only records the signed-in "
        "user is entitled to are ever returned. Search is keyword (full-text) only: it will miss "
        "cases that describe the same problem in different words."
    ),
)


# ---------------------------------------------------------------------------------------------
# Shared loaders (also used by the REST record viewer)
# ---------------------------------------------------------------------------------------------

def load_case(conn: Connection, number: str) -> dict[str, Any] | None:
    return one(conn, f"""
        select {CASE_COLUMNS}
        from servicenow.case c left join servicenow.customer cu on cu.id = c.customer_id
        where c.number = %s""", [number])


def load_journal(conn: Connection, number: str, include_work_notes: bool = True,
                 limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
    sql = """select j.id, j.case_number, j.kind, j.restricted, j.author, j.body, j.created_at
             from servicenow.journal j where j.case_number = %(n)s"""
    if not include_work_notes:
        sql += " and j.kind = 'comment'"
    sql += " order by j.created_at, j.id"
    params: dict[str, Any] = {"n": number}
    if limit is not None:
        sql += " limit %(lim)s offset %(off)s"
        params.update(lim=limit, off=offset)
    return rows(conn, sql, params)


def case_evidence(r: dict[str, Any], full: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    if full:
        fields = {k: v for k, v in r.items() if k not in ("short_description",)}
        fields.pop("number", None)
    else:
        fields = {k: r.get(k) for k in SUMMARY_FIELDS}
    if extra:
        fields.update(extra)
    text = r.get("description") or ""
    if r.get("resolution_notes") and r.get("state") in ("Resolved", "Closed"):
        text = f"{text} Resolution: {r['resolution_notes']}"
    return evidence(SERVER, "case", r["number"], r["short_description"], r["updated_at"],
                    r.get("_excerpt") or text, fields)


def journal_evidence(j: dict[str, Any]) -> dict[str, Any]:
    label = "Work note" if j["kind"] == "work_note" else "Comment"
    return evidence(
        SERVER, "journal", j["case_number"], f"{label} by {j['author']} on {j['case_number']}",
        j["created_at"], j["body"],
        {"journal_id": j["id"], "kind": j["kind"], "author": j["author"], "created_at": j["created_at"],
         "restricted": j["restricted"], "body": j["body"][:4000],
         "body_truncated": len(j["body"]) > 4000},
    )


# ---------------------------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------------------------

CaseNumber = Annotated[str, Field(description="ServiceNow case number, e.g. CS0012345.")]


@mcp.tool(annotations=RO)
@guard
async def get_case(number: CaseNumber) -> dict[str, Any]:
    """Fetch one support case by number with all of its fields: customer, contact, product and
    version, category, priority, state, assignment group and assignee, short description, full
    description, resolution code/notes, opened/resolved/closed dates, SLA due date and breach flag,
    CSAT and duplicate_of. `fields.journal_counts` gives how many comments and work notes you can
    read (fetch them with get_case_notes). Returns error not_found_or_denied if the case does not
    exist or you are not entitled to it."""
    num = norm_id(number, "number")

    def body(conn: Connection) -> dict[str, Any]:
        r = load_case(conn, num)
        if r is None:
            raise not_found("case")
        counts = {"comment": 0, "work_note": 0}
        for row in rows(conn, """select kind, count(*)::int as n from servicenow.journal
                                 where case_number = %s group by kind""", [num]):
            counts[row["kind"]] = row["n"]
        return case_evidence(r, full=True, extra={"journal_counts": counts})

    return await run_tool(SERVER, "get_case", body)


@mcp.tool(annotations=RO)
@guard
async def get_case_notes(
    number: CaseNumber,
    include_work_notes: Annotated[bool, Field(description="Include internal work notes (true) or only customer-visible comments (false).")] = True,
    limit: Annotated[int, Field(ge=1, le=200, description="Max entries per page (1-200).")] = 50,
    cursor: Annotated[str | None, Field(description="next_cursor from a previous call to get the next page.")] = None,
) -> dict[str, Any]:
    """List a case's journal entries — customer comments and internal work notes — oldest first.
    Work notes often contain engineering references (e.g. Jira keys like PORT-4821), workarounds
    and escalation history. Each item has record_type "journal", id = the case number and
    `fields.journal_id`, `fields.kind`, `fields.author`, `fields.body`. Restricted notes are
    included only if you are entitled to them."""
    num = norm_id(number, "number")
    lim = clamp(limit, 50, 1, 200)
    off = decode_cursor(cursor)

    def body(conn: Connection) -> dict[str, Any]:
        if one(conn, "select 1 as ok from servicenow.case where number = %s", [num]) is None:
            raise not_found("case")
        total_row = one(conn, "select count(*)::int as n from servicenow.journal where case_number = %s"
                        + ("" if include_work_notes else " and kind = 'comment'"), [num])
        js = load_journal(conn, num, include_work_notes, lim + 1, off)
        js, nxt = page(js, off, lim)
        return envelope([journal_evidence(j) for j in js], total_row["n"] if total_row else None, nxt)

    return await run_tool(SERVER, "get_case_notes", body)


def _case_filters(where: list[str], params: dict[str, Any], *, customer_id=None, product=None,
                  version=None, state=None, priority=None, opened_after=None, opened_before=None,
                  sla_breached=None, assignment_group=None, category=None) -> dict[str, Any]:
    applied: dict[str, Any] = {}
    if (v := norm(customer_id)):
        where.append("upper(c.customer_id) = upper(%(customer_id)s)"); params["customer_id"] = v; applied["customer_id"] = v
    if (v := norm(product)):
        where.append("lower(c.product) = lower(%(product)s)"); params["product"] = v; applied["product"] = v
    if (v := norm(version)):
        # "8.2" matches 8.2 and 8.2.x; "8.2.1" matches exactly.
        where.append("(c.version = %(version)s or c.version like %(version_prefix)s)")
        params["version"] = v; params["version_prefix"] = v + ".%"; applied["version"] = v
    if (v := norm(state)):
        where.append("lower(c.state) = lower(%(state)s)"); params["state"] = v; applied["state"] = v
    if (v := norm(priority)):
        where.append("upper(c.priority) = upper(%(priority)s)"); params["priority"] = v; applied["priority"] = v.upper()
    if (v := parse_ts(opened_after, "opened_after")):
        where.append("c.opened_at >= %(opened_after)s"); params["opened_after"] = v; applied["opened_after"] = opened_after
    if (v := parse_ts(opened_before, "opened_before")):
        where.append("c.opened_at < %(opened_before)s"); params["opened_before"] = v; applied["opened_before"] = opened_before
    if sla_breached is not None:
        where.append("c.sla_breached = %(sla_breached)s"); params["sla_breached"] = bool(sla_breached); applied["sla_breached"] = bool(sla_breached)
    if (v := norm(assignment_group)):
        where.append("lower(c.assignment_group) = lower(%(assignment_group)s)"); params["assignment_group"] = v; applied["assignment_group"] = v
    if (v := norm(category)):
        where.append("lower(c.category) = lower(%(category)s)"); params["category"] = v; applied["category"] = v
    return applied


@mcp.tool(annotations=RO)
@guard
async def search_cases(
    query: Annotated[str, Field(description="Keywords to match in case short description, description, resolution notes and journal entries. Supports web-search syntax: \"exact phrase\", OR, -exclude. Empty string lists cases by filters only, newest first.")],
    customer_id: Annotated[str | None, Field(description="Customer ID, e.g. CUST-001.")] = None,
    product: Annotated[str | None, Field(description="Product: Portal, Billing or Reporting.")] = None,
    version: Annotated[str | None, Field(description="Product version, e.g. 8.2.1 (exact) or 8.2 (matches 8.2.x).")] = None,
    state: Annotated[str | None, Field(description="Case state: New, In Progress, On Hold, Resolved or Closed.")] = None,
    priority: Annotated[str | None, Field(description="Priority: P1 (critical) to P4 (low).")] = None,
    opened_after: Annotated[str | None, Field(description="Only cases opened on/after this ISO date, e.g. 2026-09-01.")] = None,
    opened_before: Annotated[str | None, Field(description="Only cases opened before this ISO date.")] = None,
    limit: Annotated[int, Field(ge=1, le=50, description="Max results per page (1-50).")] = 10,
    cursor: Annotated[str | None, Field(description="next_cursor from a previous call to get the next page.")] = None,
) -> dict[str, Any]:
    """Keyword (full-text) search over support cases you can see, ranked by relevance. Matches
    words in the case text and in its comments/work notes (so searching a Jira key such as
    PORT-4821 finds cases whose notes mention it). This is NOT semantic search: cases describing
    the same problem with different words will be missed — try several phrasings/synonyms.
    Returns compact case evidence items (`fields.matched_in` says whether the hit was in the case
    text or its journal); use get_case for full details. `total` is the exact number of matches."""
    q = (query or "").strip()
    lim = clamp(limit, 10, 1, 50)
    off = decode_cursor(cursor)
    where: list[str] = []
    params: dict[str, Any] = {"q": q, "lim": lim + 1, "off": off, "hl": HEADLINE_OPTS}
    _case_filters(where, params, customer_id=customer_id, product=product, version=version, state=state,
                  priority=priority, opened_after=opened_after, opened_before=opened_before)

    def body(conn: Connection) -> dict[str, Any]:
        filt = (" and " + " and ".join(where)) if where else ""
        relaxed = None
        if q:
            exists = (f"select 1 from servicenow.case c where ({CASE_TSV} @@ websearch_to_tsquery('english', %(q)s) "
                      "or exists (select 1 from servicenow.journal j where j.case_number = c.number "
                      f"and to_tsvector('english', j.body) @@ websearch_to_tsquery('english', %(q)s))) {filt} limit 1")
            params["q"], relaxed = pick_query(conn, q, exists, params)
            sql = f"""
            with tq as (select websearch_to_tsquery('english', %(q)s) as q),
            case_hits as (select c.number from servicenow.case c, tq where {CASE_TSV} @@ tq.q),
            note_hits as (select distinct j.case_number as number from servicenow.journal j, tq
                          where to_tsvector('english', j.body) @@ tq.q),
            ids as (select number from case_hits union select number from note_hits),
            hits as (
              select {CASE_COLUMNS},
                     (c.number in (select number from case_hits)) as in_case,
                     (c.number in (select number from note_hits)) as in_journal,
                     ts_rank_cd({CASE_TSV}, tq.q) as rank,
                     count(*) over () as total
              from servicenow.case c
              join ids on ids.number = c.number
              left join servicenow.customer cu on cu.id = c.customer_id
              cross join tq
              where true {filt}
              order by in_case desc, rank desc, c.opened_at desc, c.number
              limit %(lim)s offset %(off)s
            )
            select h.*, ts_headline('english', coalesce(h.short_description, '') || '. ' ||
                     coalesce(h.description, '') || ' ' || coalesce(h.resolution_notes, ''), tq.q, %(hl)s) as _excerpt
            from hits h cross join tq
            order by h.in_case desc, h.rank desc, h.opened_at desc, h.number"""
        else:
            sql = f"""
            select {CASE_COLUMNS}, true as in_case, false as in_journal, count(*) over () as total
            from servicenow.case c left join servicenow.customer cu on cu.id = c.customer_id
            where true {filt}
            order by c.opened_at desc, c.number
            limit %(lim)s offset %(off)s"""
        rs = rows(conn, sql, params)
        total = int(rs[0]["total"]) if rs else (0 if off == 0 else None)
        rs, nxt = page(rs, off, lim)
        items = []
        for r in rs:
            matched = [n for n, f in (("case", r["in_case"]), ("journal", r["in_journal"])) if f]
            items.append(case_evidence(r, extra={"matched_in": matched}))
        note = relaxed
        if q and total == 0:
            note = "No keyword matches, also with the words unquoted or any one of them; try synonyms."
        return envelope(items, total, nxt, note)

    return await run_tool(SERVER, "search_cases", body)


GroupBy = Literal["product", "priority", "state", "assignment_group", "customer_id", "category", "month", "week"]
GROUP_EXPR: dict[str, str] = {
    "product": "c.product",
    "priority": "c.priority",
    "state": "c.state",
    "assignment_group": "c.assignment_group",
    "customer_id": "c.customer_id",
    "category": "coalesce(c.category, '(none)')",
    "month": "to_char(date_trunc('month', c.opened_at at time zone 'UTC'), 'YYYY-MM')",
    "week": "to_char(date_trunc('week', c.opened_at at time zone 'UTC'), 'YYYY-MM-DD')",
}


class CaseFilters(BaseModel):
    product: str | None = Field(None, description="Portal, Billing or Reporting.")
    state: str | None = Field(None, description="New, In Progress, On Hold, Resolved or Closed.")
    priority: str | None = Field(None, description="P1-P4.")
    sla_breached: bool | None = Field(None, description="true = only cases that breached SLA.")
    opened_after: str | None = Field(None, description="ISO date, inclusive, e.g. 2026-09-01.")
    opened_before: str | None = Field(None, description="ISO date, exclusive.")
    assignment_group: str | None = Field(None, description="Assignment group name, e.g. Portal Support.")
    customer_id: str | None = Field(None, description="Customer ID, e.g. CUST-001.")


@mcp.tool(annotations=RO)
@guard
async def aggregate_cases(
    group_by: Annotated[list[GroupBy], Field(max_length=3, description="Zero to three dimensions to group by. 'month' groups by the month the case was opened (YYYY-MM, UTC); 'week' by the Monday of its ISO week (YYYY-MM-DD). For trends with spike detection use case_trend.")],
    filters: Annotated[CaseFilters | None, Field(description="Optional filters applied before counting.")] = None,
) -> dict[str, Any]:
    """Exact case counts grouped by dimensions (SQL GROUP BY), for analytics questions such as
    "how many P1 cases per product since September" or "SLA breaches by month". Counts cover only
    cases you are entitled to see. Returns {"rows": [{"group": {...}, "count": n}], "total": n,
    "filters": {...}}. Rows are ordered by month / week (if grouped by time) then by count descending.
    To list the cases behind a count, use list_cases with the same filters."""
    dims: list[str] = []
    for g in group_by or []:
        if g not in GROUP_EXPR:
            return {"error": {"code": "bad_request", "message": f"group_by must be among {sorted(GROUP_EXPR)}"}}
        if g not in dims:
            dims.append(g)
    f = filters or CaseFilters()
    where: list[str] = []
    params: dict[str, Any] = {}
    try:
        applied = _case_filters(where, params, product=f.product, state=f.state, priority=f.priority,
                                sla_breached=f.sla_breached, opened_after=f.opened_after,
                                opened_before=f.opened_before, assignment_group=f.assignment_group,
                                customer_id=f.customer_id)
    except Exception as exc:  # ToolFailure from parse_ts
        return {"error": {"code": "bad_request", "message": str(exc)}}

    def body(conn: Connection) -> dict[str, Any]:
        sel = ", ".join(f"{GROUP_EXPR[d]} as {d}" for d in dims)
        filt = (" where " + " and ".join(where)) if where else ""
        if dims:
            time_dims = [d for d in ("month", "week") if d in dims]
            order = time_dims + ["n desc"] + [d for d in dims if d not in time_dims]
            sql = (f"select {sel}, count(*)::int as n from servicenow.case c{filt} "
                   f"group by {', '.join(dims)} order by {', '.join(order)} limit 1001")
        else:
            sql = f"select count(*)::int as n from servicenow.case c{filt}"
        rs = rows(conn, sql, params)
        truncated = len(rs) > 1000
        rs = rs[:1000]
        total_row = one(conn, f"select count(*)::int as n from servicenow.case c{filt}", params)
        out_rows = [{"group": {d: r[d] for d in dims}, "count": r["n"]} for r in rs]
        return {
            "rows": out_rows,
            "total": total_row["n"] if total_row else 0,
            "group_by": dims,
            "filters": jsonable(applied),
            "truncated": truncated,
            "coverage_note": "Counts include only cases you are entitled to see.",
        }

    return await run_tool(SERVER, "aggregate_cases", body)


@mcp.tool(annotations=RO)
@guard
async def check_access(
    numbers: Annotated[list[str], Field(max_length=500, description="Case numbers to check, e.g. [\"CS0012345\", \"CS0012398\"].")],
) -> dict[str, Any]:
    """Check in one call which case numbers you can read. Returns {"accessible": [...], "denied":
    [...]}; a case that does not exist is reported as denied (indistinguishable from no access).
    Use before citing cases."""
    wanted = list(dict.fromkeys((n or "").strip().upper() for n in numbers if n and n.strip()))

    def body(conn: Connection) -> dict[str, Any]:
        seen = {r["number"] for r in rows(conn, "select number from servicenow.case where number = any(%s)", [wanted])}
        return {"accessible": [n for n in wanted if n in seen], "denied": [n for n in wanted if n not in seen]}

    return await run_tool(SERVER, "check_access", body)


# Analytics tools (list_cases, case_trend) live in sources/analytics.py and register on this server.
from .. import analytics as _analytics  # noqa: E402,F401


@mcp.tool(annotations=RO)
@guard
async def sla_risk(
    scope: Annotated[Literal["queue", "visible"], Field(description="'queue' = open cases assigned to you or your assignment groups (\"my cases\"); 'visible' = every open case you can see.")] = "queue",
    min_level: Annotated[Literal["low", "medium", "high"], Field(description="Only return cases at or above this risk level.")] = "low",
    limit: Annotated[int, Field(ge=1, le=50, description="Max cases to return (1-50), highest risk first.")] = 20,
) -> dict[str, Any]:
    """Deterministic SLA risk for open cases, highest risk first — answers "which of my cases are
    at risk?". Each item is a case evidence item whose `fields.risk` has `score` (0-100), `level`
    (high >= 60, medium >= 30, else low), `hours_left` until the SLA due time (negative = breached),
    `hours_since_update`, and `reasons`: badges such as "2h left", "SLA breached 5h ago",
    "No update for 26h", "Reopened", "Waiting on PORT-4821" (an unresolved linked Jira issue you can
    see). Score = time left vs the priority's target (P1 24h, P2 72h, P3 120h, P4 240h) + priority +
    no activity for 8/24/48/72h (P1-P4) + reopened + waiting on an unresolved issue. `by_level`
    counts all open cases in scope."""
    order = {"low": 0, "medium": 1, "high": 2}

    def body(conn: Connection) -> dict[str, Any]:
        data = sla.queue_rows(conn, scope)
        kept = [i for i in data["items"] if order[i["risk"]["level"]] >= order[min_level]]
        items = []
        for i in kept[:limit]:
            items.append(evidence(
                SERVER, "case", i["number"], i["title"], i["updated_at"],
                "; ".join(r["label"] for r in i["risk"]["reasons"]) or "No risk flags",
                {k: i[k] for k in ("customer_id", "customer_name", "product", "version", "priority", "state",
                                   "assignment_group", "assigned_to", "assigned_to_me", "sla_due_at", "sla_breached")}
                | {"risk": i["risk"]}))
        out = envelope(items, len(kept), None,
                       f"Risk computed at {data['now']} over open cases you can see"
                       + (" that are assigned to you or your groups." if scope == "queue" else "."),
                       truncated=len(kept) > limit)
        out["by_level"] = data["by_level"]
        out["scope"] = scope
        return out

    return await run_tool(SERVER, "sla_risk", body)
