"""Per-request context that must never reach the model, the graph state or the UI.

The bearer token lives ONLY in `_TOKEN` (a ContextVar set by the `/agent` endpoint for the
duration of one request). The MCP HTTP client reads it at send time through `BearerFromContext`
(see mcp_tools.py). LangGraph copies the context into every node/tool task, so tools running
for this request see this request's token and no other.
"""
from __future__ import annotations

import asyncio
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Hashable, Iterator


class ReadCache:
    """Identical direct reads within one run (one user turn, one user) are fetched once.

    Lives on the run's RunStats, so it is never shared across users, threads or turns: a new
    user turn is a new request with an empty cache, which keeps "re-read current facts (status,
    SLA) each turn" true. Within the run an entry lives `ttl_s` seconds. Concurrent identical
    calls (parallel subagents) share one in-flight request. Only successful results are kept
    (`keep(result)`); errors such as source_unavailable are never cached."""

    def __init__(self, ttl_s: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.ttl_s = ttl_s
        self.clock = clock
        self.hits = 0
        self.misses = 0
        self._entries: dict[Hashable, tuple[float, asyncio.Future]] = {}

    async def get_or_call(self, key: Hashable, call: Callable[[], Awaitable[Any]],
                          keep: Callable[[Any], bool] = lambda _r: True) -> tuple[Any, bool]:
        """(result, hit). The same result object is returned to every caller: do not mutate it."""
        now = self.clock()
        entry = self._entries.get(key)
        if entry is not None and entry[0] > now:
            self.hits += 1
            return await asyncio.shield(entry[1]), True
        self.misses += 1
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._entries[key] = (now + self.ttl_s, fut)
        try:
            result = await call()
        except BaseException as exc:
            self._entries.pop(key, None)
            fut.set_exception(exc)
            fut.exception()  # mark retrieved: nobody may be waiting
            raise
        if not keep(result):
            self._entries.pop(key, None)
        fut.set_result(result)
        return result, False


@dataclass
class RunStats:
    """Mutable per-run counters (shared by reference across copied contexts)."""

    started: float = field(default_factory=time.perf_counter)
    first_event_ms: int | None = None
    first_answer_ms: int | None = None  # first checked answer component sent (render_ui)
    tool_calls: int = 0
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tool_errors: int = 0
    citations_removed: int = 0
    reads: ReadCache = field(default_factory=ReadCache)
    llm_calls: dict[str, dict[str, int]] = field(default_factory=dict)  # per call name (llm_calls.py)

    def record_llm(self, name: str, usage: dict | None) -> None:
        """Count one model call: run totals and the per-call breakdown."""
        tin = int((usage or {}).get("input_tokens") or 0)
        tout = int((usage or {}).get("output_tokens") or 0)
        self.model_calls += 1
        self.tokens_in += tin
        self.tokens_out += tout
        row = self.llm_calls.setdefault(name, {"calls": 0, "tokens_in": 0, "tokens_out": 0})
        row["calls"] += 1
        row["tokens_in"] += tin
        row["tokens_out"] += tout

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)


@dataclass(frozen=True)
class RequestUser:
    sub: str
    email: str | None

    def __repr__(self) -> str:  # never carries the token
        return f"RequestUser(sub={self.sub!r}, email={self.email!r})"


_TOKEN: ContextVar[str | None] = ContextVar("ci_bearer_token", default=None)
_USER: ContextVar[RequestUser | None] = ContextVar("ci_user", default=None)
_STATS: ContextVar[RunStats | None] = ContextVar("ci_run_stats", default=None)


def current_token() -> str | None:
    return _TOKEN.get()


def current_user() -> RequestUser | None:
    return _USER.get()


def current_stats() -> RunStats | None:
    return _STATS.get()


@contextmanager
def request_context(token: str, user: RequestUser, stats: RunStats) -> Iterator[None]:
    t1, t2, t3 = _TOKEN.set(token), _USER.set(user), _STATS.set(stats)
    try:
        yield
    finally:
        _TOKEN.reset(t1)
        _USER.reset(t2)
        _STATS.reset(t3)


def set_request_context(token: str, user: RequestUser, stats: RunStats) -> None:
    """Non-scoped variant for async generators (the context is discarded with the task)."""
    _TOKEN.set(token)
    _USER.set(user)
    _STATS.set(stats)
