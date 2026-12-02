"""Test doubles: a scripted chat model (with streamed tool calls) and an in-process fake MCP
server on a real HTTP port (four mounted servers, contract tool names, bearer recording)."""
from __future__ import annotations

import json
import socket
import threading
import time
import uuid
from typing import Any, Callable, Iterator

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

Step = AIMessage | Callable[[list[BaseMessage]], AIMessage]


class ScriptedChatModel(BaseChatModel):
    """Returns scripted AIMessages in order (a step may be a function of the input messages).
    Tool calls are streamed as tool_call_chunks so AG-UI emits TOOL_CALL_* events."""

    script: list[Any]
    calls: list[dict[str, Any]] = []
    label: str = "scripted"

    model_config = {"arbitrary_types_allowed": True}

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    def _get_ls_params(self, stop=None, **kwargs):
        return {"ls_provider": "fakeprov", "ls_model_name": self.label, "ls_model_type": "chat"}

    def bind_tools(self, tools, **kwargs):
        self.calls.append({"bound_tools": [getattr(t, "name", None) or (t.get("function") or {}).get("name") or t.get("name") for t in tools]})
        return self

    def _next(self, messages: list[BaseMessage]) -> AIMessage:
        self.calls.append({"messages": [m.model_dump() for m in messages]})
        if not self.script:
            return AIMessage(content="(script exhausted)", id=f"ai-{uuid.uuid4().hex[:8]}")
        step = self.script.pop(0)
        msg = step(messages) if callable(step) else step
        if not msg.id:
            msg = msg.model_copy(update={"id": f"ai-{uuid.uuid4().hex[:8]}"})
        return msg

    def _generate(self, messages, stop=None, run_manager: CallbackManagerForLLMRun | None = None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs) -> Iterator[ChatGenerationChunk]:
        msg = self._next(messages)
        if msg.content:
            chunk = ChatGenerationChunk(message=AIMessageChunk(content=msg.content, id=msg.id))
            if run_manager:
                run_manager.on_llm_new_token(str(msg.content), chunk=chunk)
            yield chunk
        for i, tc in enumerate(msg.tool_calls):
            args = json.dumps(tc["args"])
            half = len(args) // 2
            for j, piece in enumerate((args[:half], args[half:])):
                chunk = ChatGenerationChunk(message=AIMessageChunk(
                    content="", id=msg.id,
                    tool_call_chunks=[{"name": tc["name"] if j == 0 else None, "args": piece,
                                       "id": tc["id"] if j == 0 else None, "index": i, "type": "tool_call_chunk"}]))
                if run_manager:
                    run_manager.on_llm_new_token("", chunk=chunk)
                yield chunk
        final = ChatGenerationChunk(message=AIMessageChunk(
            content="", id=msg.id, response_metadata={"finish_reason": "stop"},
            usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}))
        yield final


def tool_call(name: str, args: dict[str, Any], cid: str | None = None) -> dict[str, Any]:
    return {"name": name, "args": args, "id": cid or f"call_{uuid.uuid4().hex[:10]}", "type": "tool_call"}


def ai(*calls: dict[str, Any], content: str = "") -> AIMessage:
    return AIMessage(content=content, tool_calls=list(calls))


# ---------------------------------------------------------------------------------------------
# Fake MCP server
# ---------------------------------------------------------------------------------------------

def _ev(source: str, rtype: str, rid: str, title: str, **fields: Any) -> dict[str, Any]:
    return {"source": source, "record_type": rtype, "id": rid, "title": title,
            "url": f"/records/{source}/{rid}", "updated_at": "2026-11-13T09:12:00Z",
            "excerpt": title, "fields": fields}


def _lst(items: list[dict], **kw: Any) -> dict[str, Any]:
    return {"items": items, "total": len(items), "truncated": False, "next_cursor": None, "coverage_note": None, **kw}


class FakeSources:
    """Four FastMCP servers mounted like the real `sources` app. Records every Authorization header."""

    def __init__(self, token_owner: dict[str, str] | None = None):
        self.seen_auth: list[str | None] = []
        self.reads: list[tuple[str, str]] = []  # (tool, record id) of every get_case / get_issue served
        self.down: set[str] = set()
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self._server = None
        self._thread: threading.Thread | None = None

    def _app(self):
        import contextlib

        from mcp.server.fastmcp import FastMCP
        from starlette.applications import Starlette
        from starlette.middleware import Middleware
        from starlette.middleware.base import BaseHTTPMiddleware
        from starlette.routing import Mount

        outer = self

        def guard(server: str):
            if server in outer.down:
                return {"error": {"code": "source_unavailable", "message": f"{server} is currently unavailable"}}
            return None

        sn = FastMCP("servicenow", streamable_http_path="/mcp", stateless_http=True, json_response=True)
        jr = FastMCP("jira", streamable_http_path="/mcp", stateless_http=True, json_response=True)
        sp = FastMCP("sharepoint", streamable_http_path="/mcp", stateless_http=True, json_response=True)
        hi = FastMCP("history", streamable_http_path="/mcp", stateless_http=True, json_response=True)

        @sn.tool()
        def get_case(number: str) -> dict:
            outer.reads.append(("get_case", number))
            if (g := guard("servicenow")):
                return g
            if number != "CS0012345":
                return {"error": {"code": "not_found_or_denied", "message": "record not found or not accessible"}}
            return _ev("servicenow", "case", "CS0012345", "Users signed out after session expiry",
                       customer_id="CUST-001", product="Portal", version="8.2.1", priority="P2", state="In Progress",
                       sla_due_at="2026-12-02T15:00:00Z", journal_counts={"comment": 2, "work_note": 1})

        @sn.tool()
        def get_case_notes(number: str, include_work_notes: bool = True, limit: int = 50, cursor: str | None = None) -> dict:
            if (g := guard("servicenow")):
                return g
            return _lst([_ev("servicenow", "journal", "J-1", "Work note: see PORT-4821", kind="work_note")])

        @sn.tool()
        def search_cases(query: str, customer_id: str | None = None, product: str | None = None, limit: int = 10) -> dict:
            if (g := guard("servicenow")):
                return g
            return _lst([_ev("servicenow", "case", "CS0012398", "Sign-in loop after idle")])

        @sn.tool()
        def aggregate_cases(group_by: list[str], filters: dict | None = None) -> dict:
            if (g := guard("servicenow")):
                return g
            return {"rows": [{"group": {"product": "Portal"}, "count": 10}], "total": 10, "filters": filters or {}}

        @sn.tool()
        def check_access(numbers: list[str]) -> dict:
            if (g := guard("servicenow")):
                return g
            ok = [n for n in numbers if n != "CS0012477"]
            return {"accessible": ok, "denied": [n for n in numbers if n not in ok]}

        @jr.tool()
        def get_issue(key: str) -> dict:
            outer.reads.append(("get_issue", key))
            if (g := guard("jira")):
                return g
            if key.startswith("SEC-"):
                return {"error": {"code": "not_found_or_denied", "message": "record not found or not accessible"}}
            return _ev("jira", "issue", key, "Refresh token rejected after idle timeout", status="In Review", fix_versions=["8.2.3"])

        @jr.tool()
        def search_issues(text: str | None = None, project: str | None = None, limit: int = 10) -> dict:
            if (g := guard("jira")):
                return g
            return _lst([_ev("jira", "issue", "PORT-4821", "Refresh token rejected after idle timeout")])

        @jr.tool(name="check_access")
        def jira_check_access(keys: list[str]) -> dict:
            return {"accessible": [k for k in keys if not k.startswith("SEC-")], "denied": [k for k in keys if k.startswith("SEC-")]}

        @sp.tool()
        def search_documents(query: str, doc_type: str | None = None, product: str | None = None, limit: int = 10) -> dict:
            if (g := guard("sharepoint")):
                return g
            return _lst([_ev("sharepoint", "document", "DOC-0042", "Authentication Runbook v3")])

        @sp.tool(name="check_access")
        def sp_check_access(ids: list[str]) -> dict:
            if (g := guard("sharepoint")):
                return g
            return {"accessible": ids, "denied": []}

        @hi.tool()
        def find_similar_cases(case_number: str, k: int = 10, include_other_customers: bool = True) -> dict:
            if (g := guard("history")):
                return g
            return _lst([
                _ev("servicenow", "case", "CS0011001", "Session timeout forces re-login", similarity=0.91),
                _ev("servicenow", "case", "CS0012477", "Logged out after inactivity", similarity=0.88),
                {"source": "servicenow", "record_type": "case", "id": None, "title": "Redacted similar case",
                 "url": None, "excerpt": "users logged out after idle", "fields": {"redacted": True, "similarity": 0.8}},
            ])

        @hi.tool()
        def get_links(source: str, id: str) -> dict:
            return _lst([_ev("jira", "link", "PORT-4821", "CS0012345 -> PORT-4821", status="verified", confidence=1.0, link_id=7)])

        servers = {"servicenow": sn, "jira": jr, "sharepoint": sp, "history": hi}

        class RecordAuth(BaseHTTPMiddleware):
            async def dispatch(self, request, call_next):
                outer.seen_auth.append(request.headers.get("authorization"))
                return await call_next(request)

        @contextlib.asynccontextmanager
        async def lifespan(app):
            async with contextlib.AsyncExitStack() as stack:
                for s in servers.values():
                    await stack.enter_async_context(s.session_manager.run())
                yield

        return Starlette(
            routes=[Mount(f"/{name}", app=s.streamable_http_app()) for name, s in servers.items()],
            middleware=[Middleware(RecordAuth)],
            lifespan=lifespan,
        )

    def start(self) -> "FakeSources":
        import uvicorn

        config = uvicorn.Config(self._app(), host="127.0.0.1", port=self.port, log_level="warning", lifespan="on")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.time() + 15
        while time.time() < deadline:
            if self._server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("fake sources did not start")

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
