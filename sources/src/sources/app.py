"""ASGI app: four MCP servers (streamable HTTP) + REST endpoints behind bearer-token auth."""
from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from starlette.applications import Starlette
from starlette.routing import Mount

from .auth import BearerAuthMiddleware
from .config import Settings
from .rest import routes as rest_routes
from .runtime import Runtime, configure_logging, set_runtime
from .servers import history, jira, servicenow, sharepoint

MCP_SERVERS = {
    "servicenow": servicenow.mcp,
    "jira": jira.mcp,
    "sharepoint": sharepoint.mcp,
    "history": history.mcp,
}


def create_app(settings: Settings | None = None):
    configure_logging()
    settings = settings or Settings.from_env()
    runtime = Runtime(settings)
    set_runtime(runtime)

    # Stateless streamable HTTP: every POST is self-contained, so the bearer token of that
    # request is the one tool handlers see (no session can outlive or swap a token).
    mcp_apps = {name: srv.http_app(path="/mcp", stateless_http=True, json_response=True)
                for name, srv in MCP_SERVERS.items()}

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        runtime.db.open()
        async with contextlib.AsyncExitStack() as stack:
            for sub in mcp_apps.values():
                await stack.enter_async_context(sub.router.lifespan_context(sub))
            try:
                yield
            finally:
                runtime.db.close()

    app = Starlette(
        routes=[*rest_routes, *[Mount(f"/{name}", app=sub) for name, sub in mcp_apps.items()]],
        lifespan=lifespan,
    )
    return BearerAuthMiddleware(app, settings.jwt_secret)
