from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

import jwt
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Tests never read the developer's .env (keys) unless the live test opts in explicitly.
if os.environ.get("LIVE_MODEL_TEST") != "1":
    os.environ["AGENT_SKIP_DOTENV"] = "1"
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AI_GATEWAY_API_KEY"):
        os.environ.pop(k, None)

if sys.platform == "win32":  # psycopg async needs a selector loop
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

SECRET = "dev-secret-change-me-at-least-32-characters-long"
ALICE = "11111111-1111-4111-8111-111111111111"
BOB = "22222222-2222-4222-8222-222222222222"


def mint(sub: str = ALICE, email: str = "alice@aurelion.example", secret: str = SECRET, exp: int = 3600, aud: str = "authenticated") -> str:
    return jwt.encode({"sub": sub, "email": email, "role": "authenticated", "aud": aud,
                       "exp": int(time.time()) + exp}, secret, algorithm="HS256")


def run_input(text: str, thread_id: str | None = None, tools: list | None = None, state: dict | None = None,
              messages: list | None = None) -> dict:
    msgs = messages if messages is not None else []
    msgs = [*msgs, {"id": f"u-{uuid.uuid4().hex[:8]}", "role": "user", "content": text}]
    return {
        "threadId": thread_id or f"t-{uuid.uuid4().hex[:8]}",
        "runId": f"r-{uuid.uuid4().hex[:8]}",
        "state": state or {},
        "messages": msgs,
        "tools": tools if tools is not None else FRONTEND_TOOLS,
        "context": [],
        "forwardedProps": {},
    }


# What the web app registers (deliberately loose schemas; the agent swaps in canonical ones).
FRONTEND_TOOLS = [
    {"name": "show_answer", "description": "Render a structured answer", "parameters": {"type": "object", "properties": {"answer": {"type": "object"}}, "required": ["answer"]}},
    {"name": "ask_scope", "description": "Ask for scope", "parameters": {"type": "object", "properties": {"question": {"type": "string"}, "fields": {"type": "array"}}}},
]


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data:"):
                try:
                    events.append(json.loads(line[5:].strip()))
                except ValueError:
                    pass
    return events


@pytest.fixture(scope="session")
def fake_sources():
    from tests.fakes import FakeSources  # noqa: E402

    fs = FakeSources().start()
    yield fs
    fs.stop()
