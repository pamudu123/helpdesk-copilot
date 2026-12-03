"""Mock Jira MCP server: engineering issues, comments, issue links and versions."""
from __future__ import annotations

from typing import Annotated, Any

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from psycopg import Connection
from pydantic import Field

from ..db import one, rows
from ..evidence import (ISSUE_KEY_RE, clamp, decode_cursor, envelope, evidence, norm, norm_id,
                        not_found, page)
from ..fts import pick_query
from ..runtime import guard, run_tool

SERVER = "jira"
RO = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

# Must match index jira.issue_fts.
ISSUE_TSV = "to_tsvector('english', coalesce(i.summary, '') || ' ' || coalesce(i.description, ''))"
HEADLINE_OPTS = ('MaxWords=60, MinWords=20, MaxFragments=2, FragmentDelimiter=" … ", '
                 'StartSel="", StopSel=""')

ISSUE_COLUMNS = """i.key, i.project_key, p.name as project_name, i.issue_type, i.summary, i.description,
  i.status, i.priority, i.components, i.labels, i.affects_versions, i.fix_versions, i.reporter,
  i.assignee, i.created_at, i.updated_at, i.resolved_at"""

SUMMARY_FIELDS = ("project_key", "issue_type", "status", "priority", "components", "labels",
                  "affects_versions", "fix_versions", "assignee", "created_at", "resolved_at")

mcp = FastMCP(
    name="jira",
    instructions=(
        "Mock Jira engineering tracker (read-only). Projects: PORT (Portal), BILL (Billing), "
        "REP (Reporting), plus restricted projects visible only to entitled users. Issues have "
        "status, components, affects/fix versions (with release dates), comments and links to "
        "other issues. Search is keyword (full-text) only."
    ),
)


def load_issue(conn: Connection, key: str) -> dict[str, Any] | None:
    return one(conn, f"""select {ISSUE_COLUMNS} from jira.issue i
                         left join jira.project p on p.key = i.project_key where i.key = %s""", [key])


def load_versions(conn: Connection, project_key: str, names: list[str]) -> list[dict[str, Any]]:
    if not names:
        return []
    rs = rows(conn, """select name, release_date, released from jira.version
                       where project_key = %s and name = any(%s)""", [project_key, names])
    by = {r["name"]: r for r in rs}
    return [{"name": n, "release_date": by[n]["release_date"] if n in by else None,
             "released": by[n]["released"] if n in by else None} for n in names]


def load_links(conn: Connection, key: str) -> list[dict[str, Any]]:
    """Links where both ends are visible (RLS on jira.issue_link), with the other issue's basics."""
    return rows(conn, """
        select l.id as link_id, l.link_type,
               case when l.from_key = %(k)s then 'outward' else 'inward' end as direction,
               o.key, o.summary, o.status, o.issue_type, o.fix_versions, o.updated_at, o.description,
               o.project_key, o.priority, o.components, o.affects_versions, o.labels, o.assignee,
               o.created_at, o.resolved_at
        from jira.issue_link l
        join jira.issue o on o.key = case when l.from_key = %(k)s then l.to_key else l.from_key end
        where l.from_key = %(k)s or l.to_key = %(k)s
        order by l.id""", {"k": key})


def load_comments(conn: Connection, key: str, latest: int | None = None) -> list[dict[str, Any]]:
    if latest is None:
        return rows(conn, """select id, author, body, created_at from jira.comment
                             where issue_key = %s order by created_at, id""", [key])
    rs = rows(conn, """select id, author, body, created_at from jira.comment
                       where issue_key = %s order by created_at desc, id desc limit %s""", [key, latest])
    return list(reversed(rs))


def relation_text(key: str, link: dict[str, Any]) -> str:
    if link["direction"] == "outward":
        return f"{key} {link['link_type']} {link['key']}"
    return f"{link['key']} {link['link_type']} {key}"


def issue_evidence(r: dict[str, Any], full: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    if full:
        fields = {k: v for k, v in r.items() if k not in ("key", "summary", "_excerpt", "total", "rank")}
    else:
        fields = {k: r.get(k) for k in SUMMARY_FIELDS}
    if extra:
        fields.update(extra)
    return evidence(SERVER, "issue", r["key"], r["summary"], r["updated_at"],
                    r.get("_excerpt") or r.get("description") or "", fields)


IssueKey = Annotated[str, Field(description="Jira issue key, e.g. PORT-4821.")]


@mcp.tool(annotations=RO)
@guard
async def get_issue(key: IssueKey) -> dict[str, Any]:
    """Fetch one Jira issue with all fields: type, summary, description, status, priority,
    components, labels, affects/fix versions (`fields.fix_version_details` adds release date and
    released flag), reporter, assignee, dates; the latest 20 comments (`fields.comments`, oldest
    first, `fields.comment_count` = total) and linked issues (`fields.links` with link_type and
    direction). Returns not_found_or_denied if the issue does not exist or is in a project you
    cannot access."""
    k = norm_id(key, "key")

    def body(conn: Connection) -> dict[str, Any]:
        r = load_issue(conn, k)
        if r is None:
            raise not_found("issue")
        comments = load_comments(conn, k, latest=20)
        count = one(conn, "select count(*)::int as n from jira.comment where issue_key = %s", [k])
        links = load_links(conn, k)
        extra = {
            "fix_version_details": load_versions(conn, r["project_key"], list(r["fix_versions"] or [])),
            "comment_count": count["n"] if count else len(comments),
            "comments": [{"comment_id": c["id"], "author": c["author"], "created_at": c["created_at"],
                          "body": c["body"][:2000]} for c in comments],
            "links": [{"key": l["key"], "link_type": l["link_type"], "direction": l["direction"],
                       "relation": relation_text(k, l), "summary": l["summary"], "status": l["status"],
                       "url": f"/records/jira/{l['key']}"} for l in links],
        }
        return issue_evidence(r, full=True, extra=extra)

    return await run_tool(SERVER, "get_issue", body)


@mcp.tool(annotations=RO)
@guard
async def search_issues(
    text: Annotated[str | None, Field(description="Keywords to match in issue summary and description (web-search syntax: \"phrase\", OR, -exclude). An exact issue key also matches. Omit to list by filters only, most recently updated first.")] = None,
    project: Annotated[str | None, Field(description="Project key: PORT, BILL, REP (or another project you can access).")] = None,
    status: Annotated[str | None, Field(description="Status, e.g. Open, In Progress, In Review, Done, Won't Fix.")] = None,
    component: Annotated[str | None, Field(description="Component name, e.g. Authentication.")] = None,
    fix_version: Annotated[str | None, Field(description="Fix version, e.g. 8.2.3.")] = None,
    issue_type: Annotated[str | None, Field(description="Bug, Story, Task or Epic.")] = None,
    limit: Annotated[int, Field(ge=1, le=50, description="Max results per page (1-50).")] = 10,
    cursor: Annotated[str | None, Field(description="next_cursor from a previous call.")] = None,
) -> dict[str, Any]:
    """Keyword (full-text) search over Jira issues you can access, ranked by relevance, with
    optional filters. Not semantic: try synonyms and product terms (e.g. "refresh token",
    "idle timeout", "session"). Returns compact issue evidence items; use get_issue for comments
    and links."""
    q = (norm(text) or "")
    lim = clamp(limit, 10, 1, 50)
    off = decode_cursor(cursor)
    where: list[str] = []
    params: dict[str, Any] = {"q": q, "lim": lim + 1, "off": off, "hl": HEADLINE_OPTS,
                              "qkey": q.upper() if ISSUE_KEY_RE.match(q.upper()) else None}
    if (v := norm(project)):
        where.append("upper(i.project_key) = upper(%(project)s)"); params["project"] = v
    if (v := norm(status)):
        where.append("lower(i.status) = lower(%(status)s)"); params["status"] = v
    if (v := norm(component)):
        where.append("exists (select 1 from unnest(i.components) x where lower(x) = lower(%(component)s))"); params["component"] = v
    if (v := norm(fix_version)):
        where.append("%(fix_version)s = any(i.fix_versions)"); params["fix_version"] = v
    if (v := norm(issue_type)):
        where.append("lower(i.issue_type) = lower(%(issue_type)s)"); params["issue_type"] = v

    def body(conn: Connection) -> dict[str, Any]:
        filt = (" and " + " and ".join(where)) if where else ""
        relaxed = None
        if q:
            exists = (f"select 1 from jira.issue i where ({ISSUE_TSV} @@ websearch_to_tsquery('english', %(q)s) "
                      f"or i.key = %(qkey)s) {filt} limit 1")
            params["q"], relaxed = pick_query(conn, q, exists, params)
            sql = f"""
            with tq as (select websearch_to_tsquery('english', %(q)s) as q),
            hits as (
              select {ISSUE_COLUMNS}, ts_rank_cd({ISSUE_TSV}, tq.q) + (case when i.key = %(qkey)s then 10 else 0 end) as rank,
                     count(*) over () as total
              from jira.issue i left join jira.project p on p.key = i.project_key cross join tq
              where ({ISSUE_TSV} @@ tq.q or i.key = %(qkey)s) {filt}
              order by rank desc, i.updated_at desc, i.key
              limit %(lim)s offset %(off)s)
            select h.*, ts_headline('english', coalesce(h.summary, '') || '. ' || coalesce(h.description, ''), tq.q, %(hl)s) as _excerpt
            from hits h cross join tq order by h.rank desc, h.updated_at desc, h.key"""
        else:
            sql = f"""select {ISSUE_COLUMNS}, count(*) over () as total
                      from jira.issue i left join jira.project p on p.key = i.project_key
                      where true {filt} order by i.updated_at desc, i.key limit %(lim)s offset %(off)s"""
        rs = rows(conn, sql, params)
        total = int(rs[0]["total"]) if rs else (0 if off == 0 else None)
        rs, nxt = page(rs, off, lim)
        note = relaxed
        if q and total == 0:
            note = "No keyword matches, also with the words unquoted or any one of them."
        return envelope([issue_evidence(r) for r in rs], total, nxt, note)

    return await run_tool(SERVER, "search_issues", body)


@mcp.tool(annotations=RO)
@guard
async def get_issue_links(key: IssueKey) -> dict[str, Any]:
    """List the issues linked to a Jira issue (blocks, relates to, duplicates, is caused by).
    Each item is the linked issue's evidence with `fields.link_type`, `fields.direction`
    (outward = this issue is the subject) and `fields.relation` as readable text, e.g.
    "PORT-4821 relates to PORT-4700". Only links whose both ends you can access are returned."""
    k = norm_id(key, "key")

    def body(conn: Connection) -> dict[str, Any]:
        if one(conn, "select 1 as ok from jira.issue where key = %s", [k]) is None:
            raise not_found("issue")
        items = []
        for l in load_links(conn, k):
            r = dict(l, summary=l["summary"])
            items.append(issue_evidence(r, extra={"link_type": l["link_type"], "direction": l["direction"],
                                                  "relation": relation_text(k, l), "link_id": l["link_id"]}))
        return envelope(items, len(items), None)

    return await run_tool(SERVER, "get_issue_links", body)


@mcp.tool(annotations=RO)
@guard
async def check_access(
    keys: Annotated[list[str], Field(max_length=500, description="Issue keys to check, e.g. [\"PORT-4821\"].")],
) -> dict[str, Any]:
    """Check in one call which Jira issue keys you can read. Returns {"accessible": [...],
    "denied": [...]}; non-existent keys are reported as denied (indistinguishable from no access)."""
    wanted = list(dict.fromkeys((k or "").strip().upper() for k in keys if k and k.strip()))

    def body(conn: Connection) -> dict[str, Any]:
        seen = {r["key"] for r in rows(conn, "select key from jira.issue where key = any(%s)", [wanted])}
        return {"accessible": [k for k in wanted if k in seen], "denied": [k for k in wanted if k not in seen]}

    return await run_tool(SERVER, "check_access", body)
