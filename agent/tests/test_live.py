"""Optional live smoke test: real model + real sources + seeded app DB.

Run:  LIVE_MODEL_TEST=1 uv run --project agent pytest agent/tests/test_live.py -s
Skipped unless LIVE_MODEL_TEST=1, a model key is configured (env or repo-root .env) and sources is up.
One conversation turn ("CS0012345" as alice). Prints a summary; never prints credentials.
"""
from __future__ import annotations

import dataclasses
import json
import os
import time

import httpx
import pytest

from agent.config import Settings, load_env
from tests.conftest import ALICE, mint, parse_sse, run_input

load_env() if os.environ.get("LIVE_MODEL_TEST") == "1" else None


def _ready() -> str | None:
    if os.environ.get("LIVE_MODEL_TEST") != "1":
        return "LIVE_MODEL_TEST != 1"
    if not (os.environ.get("OPENAI_API_KEY") or os.environ.get("AI_GATEWAY_API_KEY")):
        return "no model key"
    try:
        httpx.get("http://127.0.0.1:8100/health", timeout=3).raise_for_status()
    except Exception:
        return "sources not running"
    return None


@pytest.mark.skipif(_ready() is not None, reason=str(_ready()))
def test_live_case_investigation():
    from fastapi.testclient import TestClient
    from langgraph.checkpoint.memory import InMemorySaver

    from agent.main import create_app

    settings = dataclasses.replace(Settings.from_env(), checkpointer="memory")
    app = create_app(settings, checkpointer=InMemorySaver())
    token = mint(ALICE, secret=settings.jwt_secret)
    started = time.time()
    with TestClient(app) as client:
        r = client.post("/agent", json=run_input("CS0012345"), headers={"Authorization": f"Bearer {token}"}, timeout=600)
    events = parse_sse(r.text)
    errors = [e for e in events if e["type"] == "RUN_ERROR"]
    tool_calls = [e["toolCallName"] for e in events if e["type"] == "TOOL_CALL_START"]
    snaps = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]
    finished = [e for e in events if e["type"] == "RUN_FINISHED"]
    usage = finished[-1].get("usage") if finished else None
    answer = None
    starts = [e for e in events if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "show_answer"]
    if starts:
        tid = starts[-1]["toolCallId"]
        answer = json.loads("".join(e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS" and e["toolCallId"] == tid))["answer"]
    print("\n=== LIVE SMOKE ===")
    print("models:", {n: (c.model, c.reasoning_effort) for n, c in settings.llm.items()}, "| seconds:", round(time.time() - started, 1))
    print("errors:", [e.get("message", "")[:300] for e in errors])
    print("tool calls:", tool_calls)
    print("usage:", usage)
    if snaps:
        print("evidence:", [(e["n"], e["id"]) for e in snaps[-1].get("evidence", [])])
        print("sources:", snaps[-1].get("sources_status"))
    if answer:
        print("answer:", json.dumps(answer, indent=1)[:4000])
    assert token not in r.text
    assert not errors, errors
    assert answer is not None and isinstance(answer.get("gaps"), list)
