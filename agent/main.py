"""FastAPI app: AG-UI endpoint `POST /agent` (agent `case_intel`) and `GET /health`.

Run: `uv run --project agent python -m agent.main` (port 8000).
"""
from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Union

from ag_ui.core import EventType, RunAgentInput, RunErrorEvent, RunStartedEvent
from ag_ui.encoder import EventEncoder
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_core.language_models import BaseChatModel
from pydantic import ValidationError

from .agui import CaseIntelAGUIAgent
from .auth import authenticate
from .config import Settings
from .context import RunStats, set_request_context
from .graph import AGENT_NAME, build_agent
from .llm_calls import CALL_NAMES, SUPERVISOR, describe
from .mcp_tools import ToolRegistry
from .models import ModelUnavailable, make_model, model_route
from .persistence import open_checkpointer, write_run_log

log = logging.getLogger("agent")

RECURSION_LIMIT = 200
_VISIBLE_EVENTS = (EventType.TEXT_MESSAGE_START, EventType.TEXT_MESSAGE_CONTENT, EventType.TOOL_CALL_START)

Models = dict[str, BaseChatModel]  # one chat model per LLM call (llm_calls.CALL_NAMES)
# A factory returns one model per call, or (main, fast): main for the supervisor, fast for the rest.
ModelFactory = Callable[[Settings], Union[Mapping[str, BaseChatModel], tuple[BaseChatModel, BaseChatModel]]]


def default_models(settings: Settings) -> Models:
    return {name: make_model(call.model, settings.temperature, reasoning_effort=call.reasoning_effort)
            for name, call in settings.llm.items()}


def _per_call(models: Mapping[str, BaseChatModel] | tuple[BaseChatModel, BaseChatModel]) -> Models:
    if isinstance(models, tuple):
        main, fast = models
        return {name: main if name == SUPERVISOR else fast for name in CALL_NAMES}
    return dict(models)


def _llm_summary(stats: RunStats, settings: Settings) -> list[dict[str, Any]]:
    """The LLM calls one run made: model, reasoning effort, call count and tokens per call."""
    out = []
    for name, row in stats.llm_calls.items():
        call = settings.llm.get(name)
        out.append({"name": name, "model": call.model if call else None,
                    "reasoning_effort": call.reasoning_effort if call else None, **row})
    return out


@dataclass
class AppState:
    settings: Settings
    registry: ToolRegistry
    model_factory: ModelFactory
    checkpointer: Any = None
    pool: Any = None
    models: Models | None = None
    model_error: str | None = None
    graph: Any = None
    graph_version: int = -1
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def ensure_models(self) -> Models:
        if self.models is None:
            try:
                self.models = _per_call(self.model_factory(self.settings))
                self.model_error = None
            except ModelUnavailable as exc:
                self.model_error = str(exc)
                raise
        return self.models

    async def get_graph(self):
        async with self.lock:
            if self.graph is None or self.graph_version != self.registry.version:
                models = self.ensure_models()
                self.graph = build_agent(self.settings, self.registry.all_tools(), models, checkpointer=self.checkpointer)
                self.graph_version = self.registry.version
            return self.graph


def _question(body: RunAgentInput) -> str | None:
    for m in reversed(body.messages or []):
        if getattr(m, "role", None) == "user":
            content = getattr(m, "content", None)
            if isinstance(content, str):
                return content[:2000]
            return str(content)[:2000]
    return None


def _error_stream(request: Request, body: RunAgentInput, message: str, code: str) -> StreamingResponse:
    """A well-formed AG-UI run that fails with a readable RUN_ERROR (the UI shows a banner)."""
    encoder = EventEncoder(accept=request.headers.get("accept"))

    async def events():
        yield encoder.encode(RunStartedEvent(type=EventType.RUN_STARTED, thread_id=body.thread_id, run_id=body.run_id))
        yield encoder.encode(RunErrorEvent(type=EventType.RUN_ERROR, message=message, code=code))

    return StreamingResponse(events(), media_type=encoder.get_content_type())


def create_app(
    settings: Settings | None = None,
    *,
    model_factory: ModelFactory | None = None,
    checkpointer: Any = None,
    run_log_pool: Any = None,
) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        st: AppState = app.state.ci
        opened_pool = None
        if st.checkpointer is None:
            if settings.checkpointer == "postgres":
                try:
                    st.checkpointer, opened_pool = await open_checkpointer(settings.database_url, settings.db_pooler)
                    st.pool = st.pool or opened_pool
                except Exception as exc:
                    log.error("Postgres checkpointer unavailable (%s); refusing to start without persistence", type(exc).__name__)
                    raise
            else:
                from langgraph.checkpoint.memory import InMemorySaver
                st.checkpointer = InMemorySaver()
        try:
            st.ensure_models()
        except ModelUnavailable:
            log.warning("model not configured: %s", st.model_error)
        yield
        if opened_pool is not None:
            await opened_pool.close()

    app = FastAPI(title="Case Intelligence agent", lifespan=lifespan)
    app.state.ci = AppState(
        settings=settings,
        registry=ToolRegistry(settings),
        model_factory=model_factory or default_models,
        checkpointer=checkpointer,
        pool=run_log_pool,
    )
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"],
                           allow_headers=["Authorization", "Content-Type", "Accept"])

    @app.get("/health")
    async def health():
        st: AppState = app.state.ci
        return {
            "status": "ok",
            "agent": AGENT_NAME,
            "model": {"main": settings.model, "credentials": model_route(settings.model),
                      "ready": st.models is not None},
            "llm": describe(settings.llm),
            "tools": {s: len(st.registry.tools.get(s, [])) for s in st.registry.servers},
            "secondary_path": settings.secondary_path,
            "checkpointer": type(st.checkpointer).__name__ if st.checkpointer is not None else None,
        }

    @app.get("/llm-calls")
    async def llm_calls():
        """Every LLM call the agent makes, with its model and reasoning effort (llm_calls.py)."""
        return {"calls": describe(settings.llm)}

    @app.post("/agent")
    async def agent_endpoint(request: Request):
        st: AppState = app.state.ci
        token, user = authenticate(request, settings.jwt_secret)  # 401 before anything else
        try:
            body = RunAgentInput.model_validate(await request.json())
        except (ValidationError, ValueError):
            raise HTTPException(status_code=422, detail="invalid AG-UI RunAgentInput") from None
        try:
            st.ensure_models()
        except ModelUnavailable as exc:
            return _error_stream(request, body, f"Model not configured: {exc}", "model_not_configured")

        stats = RunStats()
        set_request_context(token, user, stats)
        await st.registry.ensure_loaded()
        graph = await st.get_graph()

        config = {"configurable": {"thread_id": body.thread_id}}
        snapshot = await graph.aget_state(config)
        owner = (snapshot.values or {}).get("owner_sub") if snapshot else None
        if owner and owner != user.sub:
            raise HTTPException(status_code=403, detail="thread belongs to another user")

        agent = CaseIntelAGUIAgent(name=AGENT_NAME, description="Case Intelligence agent", graph=graph,
                                   config={"recursion_limit": RECURSION_LIMIT})
        encoder = EventEncoder(accept=request.headers.get("accept"))
        question = _question(body)
        use_history = (body.state or {}).get("use_history", True) is not False if isinstance(body.state, dict) else True

        async def events():
            set_request_context(token, user, stats)  # this generator may run in a copied context
            status = "ok"
            detail: dict[str, Any] = {}
            try:
                async for event in agent.run(body):
                    etype = getattr(event, "type", None)
                    if stats.first_event_ms is None and etype in _VISIBLE_EVENTS:  # first visible output
                        stats.first_event_ms = stats.elapsed_ms()
                    if etype == EventType.RUN_ERROR:
                        status = "error"
                        detail["error"] = str(getattr(event, "message", ""))[:300]
                    yield encoder.encode(event)
            except Exception as exc:  # noqa: BLE001
                status = "error"
                detail["error"] = type(exc).__name__
                log.exception("agent run failed")
                raise
            finally:
                detail.update(model_calls=stats.model_calls, tool_errors=stats.tool_errors,
                              citations_removed=stats.citations_removed, model=settings.model,
                              llm_calls=_llm_summary(stats, settings),
                              first_answer_ms=stats.first_answer_ms, read_cache_hits=stats.reads.hits)
                await write_run_log(st.pool, {
                    "user_id": user.sub,
                    "thread_id": body.thread_id,
                    "question": question,
                    "duration_ms": stats.elapsed_ms(),
                    "first_event_ms": stats.first_event_ms,
                    "tool_calls": stats.tool_calls,
                    "tokens_in": stats.tokens_in or None,
                    "tokens_out": stats.tokens_out or None,
                    "secondary_path": bool(settings.secondary_path and use_history),
                    "status": status,
                    "detail": detail,
                })

        return StreamingResponse(events(), media_type=encoder.get_content_type())

    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    config = uvicorn.Config(create_app(settings), host=settings.host, port=settings.port, log_level="info")
    server = uvicorn.Server(config)
    if sys.platform == "win32":
        # psycopg's async driver cannot run on the Proactor loop uvicorn picks on Windows.
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
