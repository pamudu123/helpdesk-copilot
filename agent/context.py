"""Per-request context that must never reach the model, the graph state or the UI.

The bearer token lives ONLY in `_TOKEN` (a ContextVar set by the `/agent` endpoint for the
duration of one request). The MCP HTTP client reads it at send time through `BearerFromContext`
(see mcp_tools.py). LangGraph copies the context into every node/tool task, so tools running
for this request see this request's token and no other.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterator


@dataclass
class RunStats:
    """Mutable per-run counters (shared by reference across copied contexts)."""

    started: float = field(default_factory=time.perf_counter)
    first_event_ms: int | None = None
    tool_calls: int = 0
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tool_errors: int = 0
    citations_removed: int = 0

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
