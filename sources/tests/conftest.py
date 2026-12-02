"""Starts the real ASGI app (uvicorn, background thread) against the private sources_test DB."""
from __future__ import annotations

import os
import socket
import threading
import time
from typing import Any

import httpx
import jwt
import pytest
import uvicorn

os.environ["SOURCES_FAKE_EMBEDDINGS"] = "1"   # no live embedding API calls in tests

from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402

from sources.app import create_app  # noqa: E402
from sources.config import Settings  # noqa: E402

from fixture_data import ALICE, BOB, CAROL, TEST_DB_URL, load  # noqa: E402

SECRET = "test-secret-at-least-32-characters-long-xxxxxxxx"
ADMIN = "test-admin-token"
USERS = {"alice": (ALICE, "alice@aurelion.example"), "bob": (BOB, "bob@aurelion.example"),
         "carol": (CAROL, "carol@aurelion.example")}


def mint(user: str, secret: str = SECRET, **overrides: Any) -> str:
    sub, email = USERS[user]
    claims = {"sub": sub, "email": email, "role": "authenticated", "aud": "authenticated",
              "exp": int(time.time()) + 3600, **overrides}
    return jwt.encode(claims, secret, algorithm="HS256")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def base_url():
    load(TEST_DB_URL)
    port = _free_port()
    settings = Settings(database_url=TEST_DB_URL, jwt_secret=SECRET, admin_token=ADMIN,
                        embed_model="text-embedding-3-small", port=port)
    app = create_app(settings)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        raise RuntimeError("server did not start")
    yield url
    server.should_exit = True
    thread.join(timeout=10)


class Caller:
    def __init__(self, base_url: str, token: str):
        self.base_url = base_url
        self.token = token

    def client(self, server: str) -> Client:
        return Client(StreamableHttpTransport(f"{self.base_url}/{server}/mcp",
                                              headers={"Authorization": f"Bearer {self.token}"}))

    async def call(self, server: str, tool: str, **args: Any) -> dict[str, Any]:
        async with self.client(server) as c:
            res = await c.call_tool(tool, args)
            assert res.structured_content is not None
            return res.structured_content

    def get(self, path: str) -> httpx.Response:
        return httpx.get(self.base_url + path, headers={"Authorization": f"Bearer {self.token}"}, timeout=10)

    def post(self, path: str, body: Any) -> httpx.Response:
        return httpx.post(self.base_url + path, json=body, headers={"Authorization": f"Bearer {self.token}"}, timeout=10)


@pytest.fixture(scope="session")
def alice(base_url) -> Caller:
    return Caller(base_url, mint("alice"))


@pytest.fixture(scope="session")
def bob(base_url) -> Caller:
    return Caller(base_url, mint("bob"))


@pytest.fixture(scope="session")
def carol(base_url) -> Caller:
    return Caller(base_url, mint("carol"))
