"""Mock SharePoint MCP server: knowledge documents (runbooks, release notes, designs, ...)."""
from __future__ import annotations

from typing import Annotated, Any

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from psycopg import Connection
from pydantic import Field

from ..db import one, rows
from ..evidence import clamp, decode_cursor, envelope, evidence, norm, norm_id, not_found, page
from ..fts import pick_query
from ..runtime import guard, run_tool

SERVER = "sharepoint"
RO = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

DOC_TSV = "to_tsvector('english', d.title || ' ' || d.content)"   # must match index document_fts
HEADLINE_OPTS = ('MaxWords=70, MinWords=25, MaxFragments=2, FragmentDelimiter=" … ", '
                 'StartSel="", StopSel=""')
DOC_COLUMNS = """d.id, d.site_id, s.name as site_name, d.library, d.title, d.doc_type, d.file_name,
  d.product, d.version_scope, d.customer_id, d.access_tag, d.author, d.created_at, d.modified_at"""
SUMMARY_FIELDS = ("site_id", "library", "doc_type", "file_name", "product", "version_scope",
                  "customer_id", "author", "modified_at")
DOC_TYPES = "runbook, release_note, solution_design, how_to, meeting_notes, sow, customer_doc, wiki"

mcp = FastMCP(
    name="sharepoint",
    instructions=(
        "Mock SharePoint knowledge base (read-only): runbooks, release notes, solution designs, "
        "how-to guides, meeting notes, SOWs, customer documents and wiki pages (IDs like DOC-0042). "
        "Only documents you are entitled to are returned. Search is keyword (full-text) only."
    ),
)


def load_document(conn: Connection, doc_id: str) -> dict[str, Any] | None:
    return one(conn, f"""select {DOC_COLUMNS}, d.content, s.url as site_url
                         from sharepoint.document d left join sharepoint.site s on s.id = d.site_id
                         where d.id = %s""", [doc_id])


def doc_evidence(r: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    fields = {k: r.get(k) for k in SUMMARY_FIELDS}
    if extra:
        fields.update(extra)
    return evidence(SERVER, "document", r["id"], r["title"], r["modified_at"],
                    r.get("_excerpt") or r.get("content") or "", fields)


@mcp.tool(annotations=RO)
@guard
async def search_documents(
    query: Annotated[str, Field(description="Keywords to match in document title and body (web-search syntax: \"phrase\", OR, -exclude).")],
    doc_type: Annotated[str | None, Field(description=f"Document type: {DOC_TYPES}.")] = None,
    product: Annotated[str | None, Field(description="Product: Portal, Billing or Reporting.")] = None,
    limit: Annotated[int, Field(ge=1, le=50, description="Max results (1-50).")] = 10,
    cursor: Annotated[str | None, Field(description="next_cursor from a previous call.")] = None,
) -> dict[str, Any]:
    """Keyword (full-text) search over SharePoint documents you can access, ranked by relevance.
    The excerpt shows the passages that matched. Use get_document to read the full text (e.g. a
    runbook section with a workaround). `fields.version_scope` says which product versions a
    document applies to (e.g. "8.x")."""
    q = (query or "").strip()
    lim = clamp(limit, 10, 1, 50)
    off = decode_cursor(cursor)
    where: list[str] = []
    params: dict[str, Any] = {"q": q, "lim": lim + 1, "off": off, "hl": HEADLINE_OPTS}
    if (v := norm(doc_type)):
        where.append("lower(d.doc_type) = lower(%(doc_type)s)"); params["doc_type"] = v
    if (v := norm(product)):
        where.append("lower(d.product) = lower(%(product)s)"); params["product"] = v

    def body(conn: Connection) -> dict[str, Any]:
        filt = (" and " + " and ".join(where)) if where else ""
        relaxed = None
        if q:
            exists = f"select 1 from sharepoint.document d where {DOC_TSV} @@ websearch_to_tsquery('english', %(q)s) {filt} limit 1"
            params["q"], relaxed = pick_query(conn, q, exists, params)
            sql = f"""
            with tq as (select websearch_to_tsquery('english', %(q)s) as q),
            hits as (
              select {DOC_COLUMNS}, d.content, ts_rank_cd({DOC_TSV}, tq.q) as rank, count(*) over () as total
              from sharepoint.document d left join sharepoint.site s on s.id = d.site_id cross join tq
              where {DOC_TSV} @@ tq.q {filt}
              order by rank desc, d.modified_at desc, d.id limit %(lim)s offset %(off)s)
            select h.*, ts_headline('english', h.content, tq.q, %(hl)s) as _excerpt
            from hits h cross join tq order by h.rank desc, h.modified_at desc, h.id"""
        else:
            sql = f"""select {DOC_COLUMNS}, left(d.content, 800) as content, count(*) over () as total
                      from sharepoint.document d left join sharepoint.site s on s.id = d.site_id
                      where true {filt} order by d.modified_at desc, d.id limit %(lim)s offset %(off)s"""
        rs = rows(conn, sql, params)
        total = int(rs[0]["total"]) if rs else (0 if off == 0 else None)
        rs, nxt = page(rs, off, lim)
        note = "No keyword matches, also with the words unquoted or any one of them; try synonyms." if q and total == 0 else relaxed
        return envelope([doc_evidence(r) for r in rs], total, nxt, note)

    return await run_tool(SERVER, "search_documents", body)


@mcp.tool(annotations=RO)
@guard
async def get_document(
    id: Annotated[str, Field(description="Document ID, e.g. DOC-0042.")],
    offset: Annotated[int, Field(ge=0, description="Character offset to start reading from (for long documents).")] = 0,
    max_chars: Annotated[int, Field(ge=200, le=20000, description="Max characters of content to return (200-20000).")] = 8000,
) -> dict[str, Any]:
    """Read a SharePoint document's text (Markdown) with its metadata. `fields.content` holds up
    to max_chars characters starting at offset; if `fields.has_more` is true, call again with
    offset = `fields.next_offset`. Returns not_found_or_denied if the document does not exist or
    you are not entitled to it."""
    doc_id = norm_id(id, "id")
    off = max(0, int(offset or 0))
    size = clamp(max_chars, 8000, 200, 20000)

    def body(conn: Connection) -> dict[str, Any]:
        r = load_document(conn, doc_id)
        if r is None:
            raise not_found("document")
        content: str = r["content"] or ""
        chunk = content[off: off + size]
        has_more = off + size < len(content)
        return doc_evidence(r, extra={
            "site_name": r["site_name"], "site_url": r["site_url"], "access_tag": r["access_tag"],
            "created_at": r["created_at"], "content": chunk, "offset": off, "total_chars": len(content),
            "has_more": has_more, "next_offset": off + size if has_more else None,
        })

    return await run_tool(SERVER, "get_document", body)


@mcp.tool(annotations=RO)
@guard
async def check_access(
    ids: Annotated[list[str], Field(max_length=500, description="Document IDs to check, e.g. [\"DOC-0042\"].")],
) -> dict[str, Any]:
    """Check in one call which document IDs you can read. Returns {"accessible": [...], "denied":
    [...]}; non-existent IDs are reported as denied (indistinguishable from no access)."""
    wanted = list(dict.fromkeys((i or "").strip().upper() for i in ids if i and i.strip()))

    def body(conn: Connection) -> dict[str, Any]:
        seen = {r["id"] for r in rows(conn, "select id from sharepoint.document where id = any(%s)", [wanted])}
        return {"accessible": [i for i in wanted if i in seen], "denied": [i for i in wanted if i not in seen]}

    return await run_tool(SERVER, "check_access", body)
