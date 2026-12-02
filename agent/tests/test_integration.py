"""Integration: scripted model, REAL sources MCP servers (port 8100) on the seeded `app` DB.

Skipped unless `GET {SOURCES_URL}/health` answers. Proves the token flow end to end: the same
scripted conversation gives different, RLS-filtered evidence for alice and bob.
"""
from __future__ import annotations

import json
import os

import httpx
import pytest
from langchain_core.messages import AIMessage

from tests.conftest import ALICE, BOB, mint, parse_sse, run_input
from tests.fakes import ai, tool_call
from tests.test_flow import make_client

SOURCES = os.environ.get("INTEGRATION_SOURCES_URL", "http://127.0.0.1:8100")


def _up() -> bool:
    try:
        return httpx.get(f"{SOURCES}/health", timeout=3).json().get("status") == "ok"
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _up(), reason="sources server not running on 8100")

USERS = {ALICE: mint(ALICE), BOB: mint(BOB, "bob@aurelion.example")}


def run(script, text, sub, state=None):
    client, main, _ = make_client(SOURCES, script)
    with client:
        r = client.post("/agent", json=run_input(text, state=state), headers={"Authorization": f"Bearer {USERS[sub]}"})
    assert r.status_code == 200, r.text
    events = parse_sse(r.text)
    assert not [e for e in events if e["type"] == "RUN_ERROR"], [e for e in events if e["type"] == "RUN_ERROR"]
    state = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"][-1]
    tools = [m for m in [e for e in events if e["type"] == "MESSAGES_SNAPSHOT"][-1]["messages"] if m.get("role") == "tool"]
    return state, tools, r.text, main


def payload(tool_msg) -> dict:
    content = tool_msg["content"]
    text = content if isinstance(content, str) else "".join(b.get("text", "") for b in content)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def test_case_investigation_against_real_sources():
    script = [
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"}),
           tool_call("servicenow_get_case_notes", {"number": "CS0012345"})),
        ai(tool_call("jira_get_issue", {"key": "PORT-4821"}),
           tool_call("sharepoint_get_document", {"id": "DOC-0042"}),
           tool_call("history_find_similar_cases", {"case_number": "CS0012345", "k": 10}),
           tool_call("history_get_links", {"source": "servicenow", "id": "CS0012345"})),
        ai(tool_call("servicenow_check_access", {"numbers": ["CS0012398", "CS0012410", "CS0012455", "CS0012477"]})),
        AIMessage(content="done [1]"),
    ]
    results = {sub: run(list(script), "CS0012345", sub) for sub in USERS}
    for sub, (state, tools, text, main) in results.items():
        ev = {(e["source"], e["id"]): e for e in state["evidence"]}
        assert ("servicenow", "CS0012345") in ev and ev[("servicenow", "CS0012345")]["n"] == 1
        assert ev[("servicenow", "CS0012345")]["record_type"] == "case"
        assert ("jira", "PORT-4821") in ev and ("sharepoint", "DOC-0042") in ev
        assert all(e["url"] == f"/records/{e['source']}/{e['id']}" for e in state["evidence"])
        assert [e["n"] for e in state["evidence"]] == list(range(1, len(state["evidence"]) + 1))
        assert state["sources_status"] == {"servicenow": "ok", "jira": "ok", "sharepoint": "ok", "history": "ok"}
        assert USERS[sub] not in text
    alice_ev = {e["id"] for e in results[ALICE][0]["evidence"]}
    bob_ev = {e["id"] for e in results[BOB][0]["evidence"]}
    assert "CS0012477" not in alice_ev          # CUST-006: alice cannot see it, never registered
    # check_access only promotes index candidates; numbers that were never candidates stay unregistered
    assert bob_ev >= {"CS0012345", "PORT-4821", "DOC-0042"}
    access = {sub: payload(next(t for t in res[1] if "accessible" in str(t["content"]))) for sub, res in results.items()}
    assert "CS0012477" in access[ALICE]["denied"] and "CS0012477" in access[BOB]["accessible"]


def test_restricted_jira_reference_differs_by_user():
    script = [ai(tool_call("servicenow_get_case", {"number": "CS0013001"}),
                 tool_call("jira_get_issue", {"key": "SEC-207"})),
              AIMessage(content="done")]
    alice_state, alice_tools, _, _ = run(list(script), "CS0013001", ALICE)
    bob_state, bob_tools, _, _ = run(list(script), "CS0013001", BOB)
    alice_sec = payload(next(t for t in alice_tools if "SEC-207" in str(t["content"]) or "not_found" in str(t["content"])))
    assert alice_sec.get("error", {}).get("code") == "not_found_or_denied"
    assert "SEC-207" not in {e["id"] for e in alice_state["evidence"]}
    assert "SEC-207" in {e["id"] for e in bob_state["evidence"]}
    assert alice_state["sources_status"]["jira"] == "ok"  # a denial is not an outage


def test_history_off_against_real_sources():
    script = [ai(tool_call("servicenow_search_cases", {"query": "session expired signed out", "product": "Portal"})),
              AIMessage(content="done")]
    state, tools, _, main = run(script, "similar to CS0012345?", ALICE, state={"use_history": False})
    assert "history" not in state["sources_status"] and state["use_history"] is False
    bound = [c["bound_tools"] for c in main.calls if "bound_tools" in c][0]
    assert not any(n.startswith("history_") for n in bound)
