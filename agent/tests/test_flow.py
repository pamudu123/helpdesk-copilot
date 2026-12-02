"""Full graph through the AG-UI endpoint with a scripted model and the fake MCP server."""
from __future__ import annotations

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from agent.config import Settings
from agent.main import create_app
from tests.conftest import ALICE, BOB, mint, parse_sse, run_input
from tests.fakes import ScriptedChatModel, ai, tool_call


def make_settings(url: str, **kw) -> Settings:
    base = Settings.from_env()
    kw.setdefault("quick_path", False)  # scripted tests drive the deep path unless they opt in
    return dataclasses.replace(base, sources_url=url, checkpointer="memory", secondary_path=True,
                               jwt_secret="dev-secret-change-me-at-least-32-characters-long", **kw)


def make_client(url: str, main_script: list, fast_script: list | None = None, saver=None, postgres_url: str | None = None, **kw):
    main = ScriptedChatModel(script=main_script, label="main")
    fast = ScriptedChatModel(script=fast_script or [], label="fast")
    if postgres_url:  # the app opens the Postgres checkpointer itself (in its own event loop)
        settings = dataclasses.replace(make_settings(url, **kw), checkpointer="postgres", database_url=postgres_url)
        app = create_app(settings, model_factory=lambda s: (main, fast))
    else:
        app = create_app(make_settings(url, **kw), model_factory=lambda s: (main, fast), checkpointer=saver or InMemorySaver())
    return TestClient(app), main, fast


def case_script(bad_cite: int = 99):
    return [
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"}),
           tool_call("servicenow_get_case_notes", {"number": "CS0012345"})),
        ai(tool_call("jira_get_issue", {"key": "PORT-4821"}),
           tool_call("sharepoint_search_documents", {"query": "idle timeout sign in", "product": "Portal"}),
           tool_call("history_find_similar_cases", {"case_number": "CS0012345"}),
           tool_call("history_get_links", {"source": "servicenow", "id": "CS0012345"})),
        ai(tool_call("servicenow_check_access", {"numbers": ["CS0011001", "CS0012477"]})),
        ai(tool_call("show_answer", {"answer": {
            "kind": "case", "title": "CS0012345 · P2 · In Progress [1]",
            "summary": {"number": "CS0012345", "priority": "P2", "state": "In Progress", "product": "Portal",
                        "version": "8.2.1", "problem": "Users signed out after session expiry [1]", "cites": [1, bad_cite]},
            "engineering": [{"key": "PORT-4821", "title": "Refresh token rejected", "status": "In Review",
                             "fix_version": "8.2.3", "link": "verified", "cites": [3]}],
            "similar": [{"id": "CS0099999", "summary": "other customer", "redacted": True, "cites": []},
                        {"id": "CS0011001", "summary": "Session timeout", "redacted": False, "cites": [5]}],
            "gaps": []}}, cid="call_show")),
    ]


def test_case_investigation_end_to_end(fake_sources):
    client, main, _ = make_client(fake_sources.url, case_script())
    token = mint(ALICE)
    with client:
        r = client.post("/agent", json=run_input("CS0012345", thread_id="t-case-1"),
                        headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"})
        assert r.status_code == 200, r.text
        events = parse_sse(r.text)
        types = [e["type"] for e in events]
        assert "RUN_ERROR" not in types, [e for e in events if e["type"] == "RUN_ERROR"]
        assert types[0] == "RUN_STARTED" and types[-1] == "RUN_FINISHED"

        # show_answer reaches the UI exactly once, already checked
        starts = [e for e in events if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "show_answer"]
        assert len(starts) == 1
        tid = starts[0]["toolCallId"]
        args = json.loads("".join(e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS" and e["toolCallId"] == tid))
        answer = args["answer"]
        assert answer["summary"]["cites"] == [1]
        assert any("[99]" in g for g in answer["gaps"])
        assert "id" not in answer["similar"][0]  # redacted item never carries an id

        # evidence register in the last state snapshot
        snaps = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]
        final = snaps[-1]
        ev = {(e["source"], e["id"]): e["n"] for e in final["evidence"]}
        assert ev[("servicenow", "CS0012345")] == 1
        assert ev[("jira", "PORT-4821")] == 3
        assert ("servicenow", "CS0011001") in ev            # confirmed candidate
        assert ("servicenow", "CS0012477") not in ev        # denied candidate never registered
        assert [e["n"] for e in final["evidence"]] == list(range(1, len(final["evidence"]) + 1))
        port = next(e for e in final["evidence"] if e["id"] == "PORT-4821")
        assert port.get("link_status") == "verified" and port.get("link_id") == 7
        assert final["sources_status"] == {"servicenow": "ok", "jira": "ok", "sharepoint": "ok", "history": "ok"}
        labels = {p["label"]: p["status"] for p in final["progress"]}
        assert labels["Case CS0012345 read"] == "done"
        assert labels["Citations checked"] == "done"
        assert set(final) <= {"use_history", "progress", "sources_status", "evidence", "todos"}

        # token never leaves the request context
        assert token not in r.text
        assert token not in json.dumps(main.calls, default=str)
        assert fake_sources.seen_auth and all(a == f"Bearer {token}" for a in fake_sources.seen_auth[-6:])
