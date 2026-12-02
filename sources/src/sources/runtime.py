"""Shared runtime: settings, database, demo down-switches, and the tool-call wrapper.

`run_tool` is the only path from an MCP tool to the database. It
  1. returns `source_unavailable` if the server is switched off (demo control),
  2. resolves the calling user from the Authorization header of the current HTTP request,
  3. runs the tool body in a worker thread inside the per-request RLS transaction,
  4. maps failures to the contract error shape (never a stack trace),
  5. logs one structured line per call (no record content, no argument values).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import anyio
import psycopg
import psycopg_pool
from fastmcp.server.dependencies import get_http_request
from psycopg import Connection

from .auth import Unauthorized, User, user_from_authorization
from .config import Settings
from .db import Database
from .embedding import Embedder
from .evidence import ToolFailure, error

SERVERS = ("servicenow", "jira", "sharepoint", "history")

log = logging.getLogger("sources.tools")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + "Z",
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info and record.levelno >= logging.ERROR:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger("sources")
    if any(getattr(h, "_sources_json", False) for h in root.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler._sources_json = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


class Runtime:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.db = Database(settings.database_url, settings.pool_min, settings.pool_max,
                           settings.statement_timeout_ms, pooler=settings.db_pooler)
        self.embedder = Embedder(settings.embed_model)
        self._down: dict[str, bool] = {s: False for s in SERVERS}
        self._lock = threading.Lock()

    # --- demo controls ----------------------------------------------------------------------
    def is_down(self, server: str) -> bool:
        return self._down.get(server, False)

    def set_down(self, changes: dict[str, bool]) -> None:
        with self._lock:
            for name, value in changes.items():
                if name in self._down:
                    self._down[name] = bool(value)

    def state(self) -> dict[str, str]:
        return {s: ("down" if d else "up") for s, d in self._down.items()}


_RUNTIME: Runtime | None = None


def set_runtime(rt: Runtime) -> None:
    global _RUNTIME
    _RUNTIME = rt


def rt() -> Runtime:
    if _RUNTIME is None:
        raise RuntimeError("runtime not initialised")
    return _RUNTIME


def current_user() -> User:
    """The user behind the MCP HTTP request that carries this tool call."""
    try:
        request = get_http_request()
    except RuntimeError:
        raise Unauthorized("no HTTP request context") from None
    return user_from_authorization(request.headers.get("authorization"), rt().settings.jwt_secret)


def _count(result: dict[str, Any]) -> int | None:
    for key in ("items", "rows", "accessible"):
        if isinstance(result.get(key), list):
            return len(result[key])
    return None


async def run_tool(
    server: str,
    tool: str,
    body: Callable[[Connection], dict[str, Any]],
    *,
    pre: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Run `body(conn)` as the calling user. `pre` runs first in the same worker thread
    (outside the transaction) for non-DB work such as embedding the query."""
    started = time.perf_counter()
    fields: dict[str, Any] = {"server": server, "tool": tool}
    runtime = rt()
    try:
        if runtime.is_down(server):
            raise ToolFailure("source_unavailable", f"{server} is currently unavailable")
        user = current_user()
        fields["user"] = user.sub

        def work() -> dict[str, Any]:
            if pre is not None:
                pre()
            return runtime.db.as_user(user, body)

        result = await anyio.to_thread.run_sync(work)
        fields.update(status="ok", items=_count(result))
        return result
    except ToolFailure as exc:
        fields["status"] = exc.code
        return error(exc.code, exc.message)
    except Unauthorized as exc:
        fields["status"] = "unauthorized"
        return error("not_found_or_denied", f"not authorised: {exc}")
    except psycopg.errors.QueryCanceled:
        fields["status"] = "timeout"
        return error("source_unavailable", f"{server} query timed out; narrow the request")
    except (psycopg_pool.PoolTimeout, psycopg.OperationalError) as exc:
        fields.update(status="source_unavailable", exc_type=type(exc).__name__)
        log.warning("database unavailable", extra={"fields": fields})
        return error("source_unavailable", f"{server} is temporarily unavailable")
    except psycopg.DataError as exc:
        fields.update(status="bad_request", exc_type=type(exc).__name__)
        return error("bad_request", "invalid argument value")
    except Exception as exc:  # never leak a stack trace to the caller
        fields.update(status="internal_error", exc_type=type(exc).__name__)
        log.exception("tool failed", extra={"fields": fields})
        return error("source_unavailable", f"{server} failed to process the request")
    finally:
        fields["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
        if fields.get("status") != "internal_error":
            log.info("tool_call", extra={"fields": fields})


def guard(fn):
    """Turns argument-validation ToolFailures raised before run_tool into contract errors."""
    import functools

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except ToolFailure as exc:
            log.info("tool_call", extra={"fields": {"tool": fn.__name__, "status": exc.code}})
            return error(exc.code, exc.message)

    return wrapper
