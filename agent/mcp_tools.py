"""MCP client: tools from the four source servers, used as exposed.

Infrastructure only (no per-tool wrappers):
- `BearerFromContext` (httpx.Auth) adds the current request's bearer token to every HTTP
  request the MCP client sends (list_tools and call_tool). The token is read from a ContextVar
  at send time; it is never part of a connection config, tool argument, message or state.
- `error_mapping_interceptor` turns transport failures into the contract error shape so the
  agent sees `source_unavailable` instead of a crash, and refuses to call without a token.
- `read_cache_interceptor` serves identical direct reads (get case / notes / issue / links /
  document) within one run from the run's ReadCache (60 s, per user and turn; never errors).
Tool names are prefixed with the server name (`servicenow_get_case`) because three servers
expose a tool called `check_access`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable

import httpx
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.interceptors import MCPToolCallRequest
from mcp.types import CallToolResult, TextContent

from .config import HISTORY_SERVER, SOURCE_SERVERS, Settings
from .context import current_stats, current_token, current_user

log = logging.getLogger("agent.mcp")


class BearerFromContext(httpx.Auth):
    """Adds `Authorization: Bearer <token of the current request>`; adds nothing without one."""

    requires_request_body = False

    def auth_flow(self, request: httpx.Request):
        token = current_token()
        if token:
            request.headers["Authorization"] = f"Bearer {token}"
        yield request

    def __repr__(self) -> str:
        return "BearerFromContext()"


def _error_result(code: str, message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=json.dumps({"error": {"code": code, "message": message}}))])


async def error_mapping_interceptor(
    request: MCPToolCallRequest,
    handler: Callable[[MCPToolCallRequest], Awaitable[Any]],
) -> Any:
    if not current_token():
        # Fail closed: never call a source without the user's identity.
        return _error_result("not_found_or_denied", "no user identity for this request")
    try:
        return await handler(request)
    except Exception as exc:  # transport / protocol failure: report, never leak a trace
        log.warning("mcp call failed server=%s tool=%s exc=%s", request.server_name, request.name, type(exc).__name__)
        return _error_result("source_unavailable", f"{request.server_name} did not respond")


# Direct reads of one record: identical calls within a run are served from the run's ReadCache.
# Searches and aggregations are not cached (cheap to repeat, and their answers are the point).
CACHEABLE_READS = frozenset({
    ("servicenow", "get_case"), ("servicenow", "get_case_notes"),
    ("jira", "get_issue"), ("jira", "get_issue_links"),
    ("sharepoint", "get_document"),
    ("history", "get_links"),
})


def _cacheable_result(result: Any) -> bool:
    if not isinstance(result, CallToolResult) or result.isError:
        return False
    for block in result.content or []:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text.lstrip().startswith("{") and '"error"' in text[:40]:
            try:
                if isinstance(json.loads(text).get("error"), dict):
                    return False
            except (ValueError, AttributeError):
                pass
    return True


async def read_cache_interceptor(
    request: MCPToolCallRequest,
    handler: Callable[[MCPToolCallRequest], Awaitable[Any]],
) -> Any:
    """Serve identical direct reads within one run from the run's cache (context.ReadCache).
    Keyed by user + server + tool + arguments; the cache itself is per run, so a new user turn
    always reads live."""
    stats = current_stats()
    if stats is None or (request.server_name, request.name) not in CACHEABLE_READS:
        return await handler(request)
    user = current_user()
    key = (user.sub if user else None, request.server_name, request.name,
           json.dumps(request.args or {}, sort_keys=True, default=str))
    result, hit = await stats.reads.get_or_call(key, lambda: handler(request), keep=_cacheable_result)
    if hit:
        log.info("read cache hit server=%s tool=%s", request.server_name, request.name)
    return result.model_copy(deep=True) if isinstance(result, CallToolResult) else result


def server_of(tool_name: str) -> str | None:
    for s in (*SOURCE_SERVERS, HISTORY_SERVER):
        if tool_name.startswith(s + "_"):
            return s
    return None


def connections(settings: Settings, servers: list[str]) -> dict[str, dict[str, Any]]:
    return {
        s: {
            "transport": "streamable_http",
            "url": f"{settings.sources_url}/{s}/mcp",
            "auth": BearerFromContext(),
            "timeout": settings.mcp_timeout_s,
        }
        for s in servers
    }


class ToolRegistry:
    """Loads tool definitions once per server (schemas are not user specific) and retries
    servers that were unreachable. `version` changes whenever the tool set changes."""

    RETRY_S = 15.0

    def __init__(self, settings: Settings):
        self.settings = settings
        self.servers = list(SOURCE_SERVERS) + ([HISTORY_SERVER] if settings.secondary_path else [])
        self.tools: dict[str, list[BaseTool]] = {}
        self.version = 0
        self._last_attempt: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self.client = MultiServerMCPClient(
            connections(settings, self.servers),
            tool_interceptors=[error_mapping_interceptor, read_cache_interceptor],
            tool_name_prefix=True,
        )

    def missing(self) -> list[str]:
        return [s for s in self.servers if s not in self.tools]

    async def ensure_loaded(self) -> None:
        if not self.missing():
            return
        async with self._lock:
            now = time.monotonic()
            due = [s for s in self.missing() if now - self._last_attempt.get(s, -1e9) >= self.RETRY_S]
            if not due:
                return
            results = await asyncio.gather(*(self._load(s) for s in due), return_exceptions=True)
            changed = False
            for server, result in zip(due, results):
                self._last_attempt[server] = time.monotonic()
                if isinstance(result, BaseException) or not result:
                    log.warning("could not load tools from %s: %s", server, type(result).__name__ if isinstance(result, BaseException) else "no tools")
                    continue
                self.tools[server] = result
                changed = True
            if changed:
                self.version += 1

    async def _load(self, server: str) -> list[BaseTool]:
        return await asyncio.wait_for(self.client.get_tools(server_name=server), timeout=self.settings.mcp_timeout_s)

    def all_tools(self) -> list[BaseTool]:
        return [t for s in self.servers for t in self.tools.get(s, [])]
