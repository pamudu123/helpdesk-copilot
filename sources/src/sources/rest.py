"""REST endpoints: health, record viewer, link review, answer feedback, demo controls (CONTRACTS.md sections 8, 9b)."""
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

from . import analytics
from .auth import User
from .db import one, rows
from . import sla, watches
from .evidence import ISSUE_KEY_RE, SOURCES, ToolFailure, clamp, decode_cursor, error, iso, jsonable, record_url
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

FEEDBACK_REASONS = ("wrong_facts", "missing_information", "wrong_citation", "too_slow", "not_useful", "other")
QUESTION_MAX = 500
COMMENT_MAX = 2000


def parse_feedback(body: Any) -> dict[str, Any] | str:
    """Validates a feedback body; returns the clean row or an error message."""
    if not isinstance(body, dict):
        return "expected a JSON object"

    def ident(name: str) -> str | None:
        v = body.get(name)
        return v.strip() if isinstance(v, str) and 0 < len(v.strip()) <= 200 else None

    thread_id, message_id = ident("thread_id"), ident("user_message_id")
    if not thread_id or not message_id:
        return "thread_id and user_message_id are required (1-200 chars)"
    rating = body.get("rating")
    if rating not in ("up", "down"):
        return "rating must be 'up' or 'down'"
    reasons = body.get("reasons") or []
    if not isinstance(reasons, list) or any(r not in FEEDBACK_REASONS for r in reasons):
        return f"reasons must be a list of {list(FEEDBACK_REASONS)}"
    reasons = [] if rating == "up" else sorted(set(reasons), key=FEEDBACK_REASONS.index)
    comment = body.get("comment")
    if comment is not None and not isinstance(comment, str):
        return "comment must be a string"
    comment = (comment or "").strip()[:COMMENT_MAX] or None
    if rating == "up":
        comment = None
    question = body.get("question")
    question = (question.strip()[:QUESTION_MAX] or None) if isinstance(question, str) else None
    route = body.get("route")
    if route not in (None, "quick", "deep"):
        return "route must be 'quick' or 'deep'"
    duration = body.get("duration_ms")
    if duration is not None and (isinstance(duration, bool) or not isinstance(duration, (int, float))
                                 or not 0 <= duration < 86_400_000):
        return "duration_ms must be a non-negative number"
    return {"thread_id": thread_id, "user_message_id": message_id, "question": question, "rating": rating,
            "reasons": reasons, "comment": comment, "route": route,
            "duration_ms": None if duration is None else int(duration)}


async def save_feedback(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = None
    parsed = parse_feedback(body)
    if isinstance(parsed, str):
        return JSONResponse(error("bad_request", parsed), status_code=400)
    user = _user(request)

    def work(conn: Connection) -> dict[str, Any] | None:
        # user_id defaults to auth.uid(); RLS only lets a user insert / update their own row.
        return one(conn, """
            insert into app.feedback (thread_id, user_message_id, question, rating, reasons, comment, route, duration_ms)
            values (%(thread_id)s, %(user_message_id)s, %(question)s, %(rating)s, %(reasons)s, %(comment)s,
                    %(route)s, %(duration_ms)s)
            on conflict (user_id, user_message_id) do update set
              rating = excluded.rating, reasons = excluded.reasons, comment = excluded.comment,
              question = coalesce(excluded.question, app.feedback.question),
              route = coalesce(excluded.route, app.feedback.route),
              duration_ms = coalesce(excluded.duration_ms, app.feedback.duration_ms), updated_at = now()
            returning id, rating, reasons, comment, created_at, updated_at""", parsed)

    try:
        row = await anyio.to_thread.run_sync(lambda: rt().db.as_user(user, work, read_only=False))
    except psycopg.errors.InsufficientPrivilege:
        return JSONResponse(error("not_found_or_denied", "feedback not allowed"), status_code=403)
    except psycopg.errors.ForeignKeyViolation:
        return JSONResponse(error("not_found_or_denied", "unknown user"), status_code=403)
    except psycopg.OperationalError:
        return JSONResponse(error("source_unavailable", "database unavailable"), status_code=503)
    log.info("feedback", extra={"fields": {"user": user.sub, "rating": parsed["rating"], "route": parsed["route"]}})
    return JSONResponse(jsonable(row))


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


# --- My queue and watched issues (CONTRACTS.md section 8b) ------------------------------------

async def _as_user(request: Request, fn, read_only: bool = True):
    user = _user(request)
    return await anyio.to_thread.run_sync(lambda: rt().db.as_user(user, fn, read_only=read_only))


def _unavailable() -> JSONResponse:
    return JSONResponse(error("source_unavailable", "database unavailable"), status_code=503)


async def get_queue(request: Request) -> JSONResponse:
    scope = request.query_params.get("scope", "queue")
    if scope not in ("queue", "visible"):
        return JSONResponse(error("bad_request", "scope must be 'queue' or 'visible'"), status_code=400)
    if rt().is_down("servicenow"):
        return JSONResponse(error("source_unavailable", "servicenow is currently unavailable"), status_code=503)
    try:
        data = await _as_user(request, lambda c: sla.queue_rows(c, scope))
    except psycopg.OperationalError:
        return _unavailable()
    log.info("queue_view", extra={"fields": {"user": _user(request).sub, "scope": scope, "items": data["total"]}})
    return JSONResponse(jsonable(data))


def _issue_key(raw: object) -> str | None:
    key = str(raw or "").strip().upper()
    return key if ISSUE_KEY_RE.match(key) else None


async def get_watches(request: Request) -> JSONResponse:
    if rt().is_down("jira"):
        return JSONResponse(error("source_unavailable", "jira is currently unavailable"), status_code=503)
    try:
        items = await _as_user(request, watches.list_watches)
    except psycopg.OperationalError:
        return _unavailable()
    return JSONResponse(jsonable({"items": items, "total": len(items),
                                  "changed": sum(1 for i in items if i["changed"])}))


async def post_watch(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = None
    key = _issue_key(body.get("issue_key") if isinstance(body, dict) else None)
    if key is None:
        return JSONResponse(error("bad_request", 'expected JSON body {"issue_key": "PORT-4821"}'), status_code=400)
    if rt().is_down("jira"):
        return JSONResponse(error("source_unavailable", "jira is currently unavailable"), status_code=503)
    try:
        res = await _as_user(request, lambda c: watches.upsert_watch(c, key), read_only=False)
    except psycopg.OperationalError:
        return _unavailable()
    if res is None:
        return _not_found()
    log.info("watch", extra={"fields": {"user": _user(request).sub, "issue": key}})
    return JSONResponse(res)


async def delete_watch(request: Request) -> JSONResponse:
    key = _issue_key(request.path_params["key"])
    if key is None:
        return _not_found()
    try:
        removed = await _as_user(request, lambda c: watches.delete_watch(c, key), read_only=False)
    except psycopg.OperationalError:
        return _unavailable()
    return JSONResponse({"issue_key": key, "watching": False, "removed": removed})


# Demo control: change a Jira issue's fix version / status so "Changed since you watched" can be
# shown. Uses the service connection (like the down switches) and remembers the original values
# so {"reset": true} restores them.
_JIRA_ORIGINALS: dict[str, dict[str, Any]] = {}


def _admin_ok(request: Request) -> bool:
    supplied = request.headers.get("x-admin-token", "")
    return hmac.compare_digest(supplied.encode(), rt().settings.admin_token.encode())


def _jira_edit(key: str, body: dict[str, Any]) -> dict[str, Any] | None:
    with rt().db.pool.connection() as conn:
        with conn.transaction():
            cur = one(conn, "select key, status, fix_versions from jira.issue where key = %s for update", [key])
            if cur is None:
                return None
            if body.get("reset"):
                orig = _JIRA_ORIGINALS.pop(key, None)
                if orig is not None:
                    conn.execute("update jira.issue set status = %s, fix_versions = %s, updated_at = %s where key = %s",
                                 [orig["status"], orig["fix_versions"], orig["updated_at"], key])
            else:
                if key not in _JIRA_ORIGINALS:
                    full = one(conn, "select status, fix_versions, updated_at from jira.issue where key = %s", [key])
                    _JIRA_ORIGINALS[key] = dict(full or {})
                status = body.get("status") or cur["status"]
                fix = body["fix_versions"] if "fix_versions" in body else cur["fix_versions"]
                conn.execute("update jira.issue set status = %s, fix_versions = %s, updated_at = now() where key = %s",
                             [status, list(fix), key])
            after = one(conn, "select key, status, fix_versions, updated_at from jira.issue where key = %s", [key])
    return {"issue": jsonable(after), "modified": key in _JIRA_ORIGINALS}


async def admin_jira(request: Request) -> JSONResponse:
    if not _admin_ok(request):
        return JSONResponse(error("unauthorized", "invalid admin token"), status_code=401)
    if request.method == "GET":
        return JSONResponse({"modified": sorted(_JIRA_ORIGINALS)})
    key = _issue_key(request.path_params.get("key"))
    try:
        body = await request.json()
    except Exception:
        body = None
    ok = isinstance(body, dict) and key is not None and (
        body.get("reset") is True
        or ("fix_versions" in body and isinstance(body["fix_versions"], list)
            and all(isinstance(v, str) and 0 < len(v) <= 40 for v in body["fix_versions"]))
        or (isinstance(body.get("status"), str) and 0 < len(body["status"]) <= 40))
    if not ok:
        return JSONResponse(error("bad_request", 'body must be {"fix_versions": [..]}, {"status": ".."} or {"reset": true}'),
                            status_code=400)
    try:
        res = await anyio.to_thread.run_sync(lambda: _jira_edit(key, body))
    except psycopg.OperationalError:
        return _unavailable()
    if res is None:
        return _not_found()
    log.info("admin_jira", extra={"fields": {"issue": key, "reset": bool(body.get("reset"))}})
    return JSONResponse(res)


async def analytics_cases(request: Request) -> JSONResponse:
    """Drill-down from a chart click: the exact cases behind one chart category (CONTRACTS §8)."""
    user = _user(request)
    if rt().is_down("servicenow"):
        return JSONResponse(error("source_unavailable", "servicenow is currently unavailable"), status_code=503)
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        return JSONResponse(error("bad_request", "expected a JSON object {filters, limit?, cursor?, sort?}"), status_code=400)
    try:
        f = analytics.parse_filters(body.get("filters"))
        analytics.apply_filters([], {}, f)
        limit = clamp(body.get("limit") if isinstance(body.get("limit"), int) else None, 25, 1, 100)
        offset = decode_cursor(body.get("cursor") if isinstance(body.get("cursor"), str) else None)
        sort = body.get("sort") if body.get("sort") in analytics.SORTS else "opened_desc"
    except ToolFailure as exc:
        return JSONResponse(error(exc.code, exc.message), status_code=400)
    try:
        out = await anyio.to_thread.run_sync(
            lambda: rt().db.as_user(user, lambda c: analytics.list_cases_query(c, f, limit, offset, sort)))
    except ToolFailure as exc:
        return JSONResponse(error(exc.code, exc.message), status_code=400)
    except psycopg.errors.QueryCanceled:
        return JSONResponse(error("source_unavailable", "query timed out; narrow the filters"), status_code=503)
    except psycopg.OperationalError:
        return JSONResponse(error("source_unavailable", "database unavailable"), status_code=503)
    except psycopg.DataError:
        return JSONResponse(error("bad_request", "invalid filter value"), status_code=400)
    log.info("analytics_cases", extra={"fields": {"user": user.sub, "items": len(out["items"]), "total": out["total"]}})
    return JSONResponse(jsonable(out))


async def analytics_dashboard(request: Request) -> JSONResponse:
    """Team-lead dashboard data, computed as the user. 403 for anyone who is not a team lead."""
    user = _user(request)
    try:
        days = clamp(int(request.query_params.get("days", "90")), 90, 7, 730)
    except ValueError:
        return JSONResponse(error("bad_request", "days must be an integer"), status_code=400)
    runtime = rt()
    try:
        out = await anyio.to_thread.run_sync(lambda: runtime.db.as_user(
            user, lambda c: analytics.dashboard_query(c, days, not runtime.is_down("servicenow"),
                                                      not runtime.is_down("history"))))
    except analytics.Forbidden:
        return JSONResponse(error("forbidden", "the dashboard is available to team leads"), status_code=403)
    except psycopg.OperationalError:
        return JSONResponse(error("source_unavailable", "database unavailable"), status_code=503)
    log.info("analytics_dashboard", extra={"fields": {"user": user.sub, "days": days}})
    return JSONResponse(out)




routes = [
    Route("/health", health, methods=["GET"]),
    Route("/records/{source}/{id}", get_record, methods=["GET"]),
    Route("/links/{link_id:int}/review", review_link, methods=["POST"]),
    Route("/feedback", save_feedback, methods=["POST"]),
    Route("/admin/state", admin_state, methods=["GET", "POST"]),
    Route("/queue", get_queue, methods=["GET"]),
    Route("/watches", get_watches, methods=["GET"]),
    Route("/watches", post_watch, methods=["POST"]),
    Route("/watches/{key}", delete_watch, methods=["DELETE"]),
    Route("/admin/jira", admin_jira, methods=["GET"]),
    Route("/admin/jira/{key}", admin_jira, methods=["POST"]),
    Route("/analytics/cases", analytics_cases, methods=["POST"]),
    Route("/analytics/dashboard", analytics_dashboard, methods=["GET"]),
]
