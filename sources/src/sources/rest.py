"""REST endpoints: health, record viewer, link review, demo controls (CONTRACTS.md section 8)."""
from __future__ import annotations

import hmac
import logging
from typing import Any

import anyio
import psycopg
from psycopg import Connection
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .auth import User
from .db import rows
from .evidence import SOURCES, error, iso, jsonable, record_url
from .runtime import SERVERS, rt
from .servers import jira as jira_srv
from .servers import servicenow as sn_srv
from .servers import sharepoint as sp_srv

log = logging.getLogger("sources.rest")


def _user(request: Request) -> User:
    return request.state.user  # set by BearerAuthMiddleware


def _not_found() -> JSONResponse:
    return JSONResponse(error("not_found_or_denied", "record not found or not accessible"), status_code=404)


def _intel_links(conn: Connection, source: str, rid: str) -> list[dict[str, Any]]:
    out = []
    for r in rows(conn, "select * from intel.links_for(%s, %s)", [source, rid]):
        if not (r["other_visible"] and r["other_id"]):
            continue
        out.append({"link_id": r["link_id"], "direction": r["direction"], "source": r["other_source"],
                    "id": r["other_id"], "url": record_url(r["other_source"], r["other_id"]),
                    "link_type": r["link_type"], "status": r["status"], "confidence": r["confidence"],
                    "evidence": r["evidence"], "method": r["method"]})
    return out


def _load_record(conn: Connection, source: str, rid: str) -> dict[str, Any] | None:
    if source == "servicenow":
        r = sn_srv.load_case(conn, rid)
        if r is None:
            return None
        return {"source": source, "record_type": "case", "id": rid, "title": r["short_description"],
                "url": record_url(source, rid), "updated_at": iso(r["updated_at"]), "record": r,
                "journal": sn_srv.load_journal(conn, rid), "links": _intel_links(conn, source, rid)}
    if source == "jira":
        r = jira_srv.load_issue(conn, rid)
        if r is None:
            return None
        issue_links = [{"link_id": l["link_id"], "key": l["key"], "link_type": l["link_type"],
                        "direction": l["direction"], "relation": jira_srv.relation_text(rid, l),
                        "summary": l["summary"], "status": l["status"], "url": record_url("jira", l["key"])}
                       for l in jira_srv.load_links(conn, rid)]
        return {"source": source, "record_type": "issue", "id": rid, "title": r["summary"],
                "url": record_url(source, rid), "updated_at": iso(r["updated_at"]),
                "record": {**r, "fix_version_details": jira_srv.load_versions(conn, r["project_key"], list(r["fix_versions"] or []))},
                "comments": jira_srv.load_comments(conn, rid), "issue_links": issue_links,
                "links": _intel_links(conn, source, rid)}
    if source == "sharepoint":
        r = sp_srv.load_document(conn, rid)
        if r is None:
            return None
        return {"source": source, "record_type": "document", "id": rid, "title": r["title"],
                "url": record_url(source, rid), "updated_at": iso(r["modified_at"]), "record": r,
                "links": _intel_links(conn, source, rid)}
    return None


async def health(request: Request) -> JSONResponse:
    runtime = rt()
    db_ok = await anyio.to_thread.run_sync(runtime.db.ping)
    return JSONResponse({"status": "ok" if db_ok else "degraded", "database": "up" if db_ok else "down",
                         "servers": runtime.state()})


async def get_record(request: Request) -> JSONResponse:
    source = request.path_params["source"]
    rid = request.path_params["id"].strip().upper()
    if source not in SOURCES:
        return _not_found()
    user = _user(request)
    try:
        rec = await anyio.to_thread.run_sync(lambda: rt().db.as_user(user, lambda c: _load_record(c, source, rid)))
    except psycopg.OperationalError:
        return JSONResponse(error("source_unavailable", "database unavailable"), status_code=503)
    log.info("record_view", extra={"fields": {"user": user.sub, "source": source, "found": rec is not None}})
    if rec is None:
        return _not_found()
    return JSONResponse(jsonable(rec))


async def review_link(request: Request) -> JSONResponse:
    try:
        link_id = int(request.path_params["link_id"])
        body = await request.json()
        decision = body.get("decision") if isinstance(body, dict) else None
    except Exception:
        return JSONResponse(error("bad_request", "expected JSON body {\"decision\": \"confirmed|rejected\"}"), status_code=400)
    if decision not in ("confirmed", "rejected"):
        return JSONResponse(error("bad_request", "decision must be 'confirmed' or 'rejected'"), status_code=400)
    user = _user(request)

    def work(conn: Connection) -> None:
        conn.execute("select intel.review_link(%s, %s)", [link_id, decision])

    try:
        await anyio.to_thread.run_sync(lambda: rt().db.as_user(user, work, read_only=False))
    except psycopg.errors.RaiseException:
        return JSONResponse(error("not_found_or_denied", "link not found or not accessible"), status_code=404)
    except psycopg.OperationalError:
        return JSONResponse(error("source_unavailable", "database unavailable"), status_code=503)
    log.info("link_review", extra={"fields": {"user": user.sub, "link_id": link_id, "decision": decision}})
    return JSONResponse({"link_id": link_id, "status": decision})


async def admin_state(request: Request) -> JSONResponse:
    runtime = rt()
    supplied = request.headers.get("x-admin-token", "")
    if not hmac.compare_digest(supplied.encode(), runtime.settings.admin_token.encode()):
        return JSONResponse(error("unauthorized", "invalid admin token"), status_code=401)
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = None
        down = body.get("down") if isinstance(body, dict) else None
        if not isinstance(down, dict) or any(k not in SERVERS or not isinstance(v, bool) for k, v in down.items()):
            return JSONResponse(error("bad_request", f"body must be {{\"down\": {{<server>: true|false}}}} with servers {list(SERVERS)}"),
                                status_code=400)
        runtime.set_down(down)
        log.info("admin_state", extra={"fields": {"servers": runtime.state()}})
    return JSONResponse({"servers": runtime.state()})


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/records/{source}/{id}", get_record, methods=["GET"]),
    Route("/links/{link_id:int}/review", review_link, methods=["POST"]),
    Route("/admin/state", admin_state, methods=["GET", "POST"]),
]
