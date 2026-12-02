"""Endpoint behaviour: auth, missing model credentials, health, thread ownership."""
from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent.auth import AuthError, verify_token
from agent.config import Settings
from agent.main import create_app
from tests.conftest import ALICE, BOB, SECRET, mint, parse_sse, run_input
from tests.fakes import ScriptedChatModel


def _settings(**kw):
    return dataclasses.replace(Settings.from_env(), checkpointer="memory", jwt_secret=SECRET,
                               sources_url="http://127.0.0.1:9", **kw)


def test_verify_token():
    assert verify_token(mint(ALICE), SECRET).sub == ALICE
    for bad in (mint(ALICE, secret="x" * 40), mint(ALICE, exp=-10), mint(ALICE, aud="anon"), "garbage"):
        with pytest.raises(AuthError):
            verify_token(bad, SECRET)


@pytest.mark.parametrize("header", [None, "Bearer", "Basic abc", "Bearer not-a-jwt", f"Bearer {mint(ALICE, exp=-5)}"])
def test_agent_requires_valid_bearer(header):
    model = ScriptedChatModel(script=[])
    app = create_app(_settings(), model_factory=lambda s: (model, model), checkpointer=InMemorySaver())
    headers = {"Authorization": header} if header else {}
    with TestClient(app) as client:
        r = client.post("/agent", json=run_input("hi"), headers=headers)
        assert r.status_code == 401
        assert model.calls == []
        # 401 also for an invalid body: auth is checked first
        r = client.post("/agent", content=b"{not json", headers=headers)
        assert r.status_code == 401


def test_health_and_no_model_key_gives_readable_run_error():
    app = create_app(_settings())  # default model factory, no API keys in the test env
    with TestClient(app) as client:
        h = client.get("/health").json()
        assert h["status"] == "ok" and h["agent"] == "case_intel"
        assert h["model"]["credentials"] == "none" and h["model"]["ready"] is False
        r = client.post("/agent", json=run_input("CS0012345"), headers={"Authorization": f"Bearer {mint(ALICE)}"})
        assert r.status_code == 200
        events = parse_sse(r.text)
        assert [e["type"] for e in events] == ["RUN_STARTED", "RUN_ERROR"]
        assert events[1]["code"] == "model_not_configured"
        assert events[1]["message"].startswith("Model not configured") and "OPENAI_API_KEY" in events[1]["message"]


def test_thread_belongs_to_its_creator():
    model = ScriptedChatModel(script=[AIMessage(content="Hello.")])
    app = create_app(_settings(), model_factory=lambda s: (model, model), checkpointer=InMemorySaver())
    with TestClient(app) as client:
        r = client.post("/agent", json=run_input("hi", thread_id="t-own"), headers={"Authorization": f"Bearer {mint(ALICE)}"})
        assert r.status_code == 200 and "RUN_FINISHED" in r.text
        r = client.post("/agent", json=run_input("hi", thread_id="t-own"),
                        headers={"Authorization": f"Bearer {mint(BOB, email='bob@aurelion.example')}"})
        assert r.status_code == 403
