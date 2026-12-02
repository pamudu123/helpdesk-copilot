"""Scenario tests (scripted model + fake MCP): Postgres persistence and follow-ups, run_log,
token isolation, history switch, source down, subagents, ask_scope human-in-the-loop."""
from __future__ import annotations

import asyncio
import json
import os
import uuid

import psycopg
import pytest
from langchain_core.messages import AIMessage

from tests.conftest import ALICE, mint, parse_sse, run_input
from tests.fakes import ScriptedChatModel, ai, tool_call
from tests.test_flow import case_script, make_client

TEST_DB = os.environ.get("AGENT_TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:54329/agent_test")


def _db_available() -> bool:
    try:
        with psycopg.connect(TEST_DB, connect_timeout=3):
            return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_available(), reason="agent_test database not available")


def post(client, body, token):
    r = client.post("/agent", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    events = parse_sse(r.text)
    errors = [e for e in events if e["type"] == "RUN_ERROR"]
    assert not errors, errors
    return r, events


def last_state(events):
    return [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"][-1]


def show_answer_args(events):
    starts = [e for e in events if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "show_answer"]
    assert len(starts) == 1
    tid = starts[0]["toolCallId"]
    return json.loads("".join(e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS" and e["toolCallId"] == tid))["answer"]


def messages_snapshot(events):
    return [e for e in events if e["type"] == "MESSAGES_SNAPSHOT"][-1]["messages"]


@needs_db
def test_postgres_checkpoint_follow_up_and_run_log(fake_sources):
    """Turn 1 investigates; a NEW app instance (restart) on the same thread answers a follow-up
    using the persisted evidence register; run_log rows are written; no token persisted."""
    thread = f"t-pg-{uuid.uuid4().hex[:8]}"
    token = mint(ALICE)

    # turn 1
    client, main, _ = make_client(fake_sources.url, case_script(), postgres_url=TEST_DB)
    with client:
        r1, ev1 = post(client, run_input("CS0012345", thread_id=thread), token)
    msgs = messages_snapshot(ev1)
    n_port = next(e["n"] for e in last_state(ev1)["evidence"] if e["id"] == "PORT-4821")

    # turn 2 on a fresh app + fresh pool: the follow-up resolves "that fix" from persisted state
    def follow_up(messages):
        system = str(messages[0].content)
        assert f"[{n_port}] jira issue PORT-4821" in system  # register came back from Postgres
        assert any(getattr(m, "content", None) == "CS0012345" for m in messages)  # earlier turn present
        return ai(tool_call("jira_get_issue", {"key": "PORT-4821"}))

    script2 = [follow_up,
               AIMessage(content=f"PORT-4821 is targeted at 8.2.3 and is In Review [{n_port}] (also [42]).")]
    client2, main2, _ = make_client(fake_sources.url, script2, postgres_url=TEST_DB)
    with client2:
        r2, ev2 = post(client2, run_input("when does that fix ship?", thread_id=thread, messages=msgs), token)
    final_text = [m for m in messages_snapshot(ev2) if m.get("role") == "assistant"][-1]["content"]
    assert f"[{n_port}]" in final_text and "[42]" not in final_text.split("_Citation check")[0]
    assert "Citation check: removed [42]" in final_text

    with psycopg.connect(TEST_DB) as conn:
        rows = conn.execute("select user_id::text, question, tool_calls, status, secondary_path, duration_ms, first_event_ms, tokens_in "
                            "from app.run_log where thread_id = %s order by id", [thread]).fetchall()
        assert [r[1] for r in rows] == ["CS0012345", "when does that fix ship?"]
        assert rows[0][0] == ALICE and rows[0][2] == 7 and rows[0][3] == "ok" and rows[0][4] is True
        assert rows[0][5] > 0 and rows[0][6] is not None and rows[0][7] > 0
        # checkpoints live in the langgraph schema and never contain the token
        tables = {r[0] for r in conn.execute("select table_name from information_schema.tables where table_schema='langgraph'")}
        assert {"checkpoints", "checkpoint_blobs", "checkpoint_writes"} <= tables
        dump = conn.execute(
            "select coalesce(string_agg(encode(blob, 'escape'), ''), '') from langgraph.checkpoint_writes where thread_id = %s",
            [thread]).fetchone()[0]
        dump += conn.execute("select coalesce(string_agg(checkpoint::text || metadata::text, ''), '') from langgraph.checkpoints where thread_id = %s",
                             [thread]).fetchone()[0]
        dump += conn.execute("select coalesce(string_agg(encode(blob, 'escape'), ''), '') from langgraph.checkpoint_blobs where thread_id = %s",
                             [thread]).fetchone()[0]
        assert "PORT-4821" in dump      # sanity: the dump does contain the conversation
        assert token not in dump and token.split(".")[2] not in dump


def test_token_isolation_in_memory_checkpoint(fake_sources):
    from langgraph.checkpoint.memory import InMemorySaver

    saver = InMemorySaver()
    token = mint(ALICE)
    client, main, _ = make_client(fake_sources.url, case_script(), saver=saver)
    start = len(fake_sources.seen_auth)
    with client:
        r, events = post(client, run_input("CS0012345"), token)
    blob = repr(saver.storage) + repr(saver.writes) + repr(getattr(saver, "blobs", ""))
    assert "CS0012345" in blob
    assert token not in blob and token not in r.text and token not in json.dumps(main.calls, default=str)
    # every MCP HTTP request carried this user's token
    seen = fake_sources.seen_auth[start:]
    assert seen and set(seen) == {f"Bearer {token}"}
    # tool arguments streamed to the UI never contain it either
    args = "".join(e.get("delta", "") for e in events if e["type"] == "TOOL_CALL_ARGS")
    assert token not in args


def test_concurrent_users_get_their_own_token(fake_sources):
    """Two runs at the same time: each MCP request carries the token of its own request."""
    import threading

    tokens = {ALICE: mint(ALICE), "33333333-3333-4333-8333-333333333333": mint("33333333-3333-4333-8333-333333333333", "carol@aurelion.example")}
    results = {}

    def run(sub):
        script = [ai(tool_call("servicenow_get_case", {"number": "CS0012345"})), AIMessage(content="done")]
        client, _, _ = make_client(fake_sources.url, script)
        with client:
            results[sub] = post(client, run_input("CS0012345"), tokens[sub])

    start = len(fake_sources.seen_auth)
    threads = [threading.Thread(target=run, args=(s,)) for s in tokens]
    [t.start() for t in threads]
    [t.join() for t in threads]
    seen = set(fake_sources.seen_auth[start:])
    assert seen == {f"Bearer {t}" for t in tokens.values()}


def test_history_switch_off_hides_and_blocks_history_tools(fake_sources):
    script = [
        ai(tool_call("history_find_similar_cases", {"case_number": "CS0012345"}),
           tool_call("servicenow_search_cases", {"query": "signed out idle"})),
        AIMessage(content="Keyword search only."),
    ]
    client, main, _ = make_client(fake_sources.url, script)
    with client:
        r, events = post(client, run_input("similar to CS0012345?", state={"use_history": False}), mint(ALICE))
    bound = [c["bound_tools"] for c in main.calls if "bound_tools" in c]
    assert bound and not any(n.startswith("history_") for n in bound[0])
    tool_msgs = [m for m in messages_snapshot(events) if m.get("role") == "tool"]
    blocked = next(m for m in tool_msgs if "history index is switched off" in str(m.get("content")))
    assert blocked
    state = last_state(events)
    assert state["use_history"] is False and "history" not in state["sources_status"]
    system = str([c["messages"] for c in main.calls if "messages" in c][0][0]["content"])
    assert "History index (secondary path): OFF" in system


def test_source_down_is_reported(fake_sources):
    script = [
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"}),
           tool_call("sharepoint_search_documents", {"query": "idle timeout"})),
        ai(tool_call("show_answer", {"answer": {"kind": "case", "title": "CS0012345", "gaps": ["SharePoint did not respond."],
                                                "summary": {"number": "CS0012345", "priority": "P2", "state": "In Progress",
                                                            "product": "Portal", "version": "8.2.1", "problem": "x", "cites": [1]}}})),
    ]
    client, _, _ = make_client(fake_sources.url, script)
    fake_sources.down.add("sharepoint")
    try:
        with client:
            r, events = post(client, run_input("CS0012345"), mint(ALICE))
    finally:
        fake_sources.down.discard("sharepoint")
    state = last_state(events)
    assert state["sources_status"]["sharepoint"] == "down"
    assert state["sources_status"]["servicenow"] == "ok"
    assert {"label": "Documents searched", "status": "error"} in state["progress"]
    assert show_answer_args(events)["summary"]["cites"] == [1]


def test_subagents_register_evidence_in_parent(fake_sources):
    main_script = [
        ai(tool_call("task", {"subagent_type": "researcher", "description": "Find Jira issues about refresh token idle timeout"}),
           tool_call("task", {"subagent_type": "data-analyst", "description": "Count Portal cases by product"})),
        lambda msgs: ai(tool_call("show_answer", {"answer": {"kind": "topic", "title": "Findings", "gaps": [],
                                                              "engineering": [{"key": "PORT-4821", "title": "t", "status": "In Review",
                                                                               "link": "inferred", "cites": [1, 2]}]}})),
    ]

    def fast_step(messages):
        task = str(messages[-1].content)
        bound = None
        if "Count" in task:
            return ai(tool_call("servicenow_aggregate_cases", {"group_by": ["product"], "filters": {}}))
        return ai(tool_call("jira_search_issues", {"text": "refresh token idle"}))

    fast_script = [fast_step, fast_step,
                   AIMessage(content="FINDINGS: PORT-4821 matches."), AIMessage(content="Portal: 10")]
    client, main, fast = make_client(fake_sources.url, main_script, fast_script)
    with client:
        r, events = post(client, run_input("what do we know about idle sign-outs?"), mint(ALICE))
    state = last_state(events)
    ids = [(e["id"], e["n"]) for e in state["evidence"]]
    assert ids == [("PORT-4821", 1)]
    answer = show_answer_args(events)
    assert answer["engineering"][0]["cites"] == [1]  # [2] did not exist
    # data-analyst only gets aggregation tools; researcher gets no aggregation and no task tool
    bound = [c["bound_tools"] for c in fast.calls if "bound_tools" in c]
    analyst = next(b for b in bound if "servicenow_aggregate_cases" in b)
    assert not any(n.startswith(("jira_", "sharepoint_")) or n == "servicenow_get_case" for n in analyst)
    assert all("task" not in b for b in bound)
    researcher = next(b for b in bound if "jira_search_issues" in b)
    assert "servicenow_aggregate_cases" not in researcher
    # subagent internals are hidden from the chat stream
    texts = "".join(e.get("delta", "") for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert "FINDINGS" not in texts


def test_ask_scope_human_in_the_loop(fake_sources):
    thread = f"t-hitl-{uuid.uuid4().hex[:6]}"
    main_script = [
        ai(tool_call("ask_scope", {"question": "Which scope?", "fields": [
            {"name": "period", "label": "Period", "options": ["Q3 2026", "Q2 2026"], "default": "Q3 2026"}]}, cid="call_scope")),
        ai(tool_call("servicenow_aggregate_cases", {"group_by": ["product"], "filters": {"sla_breached": True,
                                                                                       "opened_after": "2026-07-01", "opened_before": "2026-10-01"}})),
        ai(tool_call("show_answer", {"answer": {"kind": "analytics", "title": "Q3 2026: 10 breached",
                                                "table": {"columns": ["Product", "Breached"], "rows": [["Portal", 10]]}, "gaps": []}})),
    ]
    client, main, _ = make_client(fake_sources.url, main_script)
    token = mint(ALICE)
    with client:
        r1, ev1 = post(client, run_input("what breached SLA last quarter?", thread_id=thread), token)
        starts = [e for e in ev1 if e["type"] == "TOOL_CALL_START"]
        assert [s["toolCallName"] for s in starts] == ["ask_scope"]
        assert ev1[-1]["type"] == "RUN_FINISHED"
        # the UI renders the form and sends the user's choice back as the tool result
        history = messages_snapshot(ev1)
        history.append({"id": "tool-scope-1", "role": "tool", "toolCallId": "call_scope", "content": json.dumps({"period": "Q3 2026"})})
        body = run_input("", thread_id=thread, messages=history)
        body["messages"] = history  # no new user message: resume after the tool result
        r2, ev2 = post(client, body, token)
    answer = show_answer_args(ev2)
    assert answer["kind"] == "analytics" and answer["table"]["rows"] == [["Portal", 10]]
    seen_by_model = json.dumps([c["messages"] for c in main.calls if "messages" in c][1], default=str)
    assert "Q3 2026" in seen_by_model
