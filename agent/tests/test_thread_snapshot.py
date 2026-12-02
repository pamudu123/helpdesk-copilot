"""Regression: the final MESSAGES_SNAPSHOT must contain the whole thread — also after a run that
delegates to a subagent and a run that starts from an A2UI form-submit message.

Live bug (lead's browser test): case → follow-up → SLA question (scope Form) → form submit →
data-analyst delegation; after RUN_FINISHED the UI dropped the last turns."""
from __future__ import annotations

import json
import uuid

from langchain_core.messages import AIMessage

from tests.conftest import ALICE, FRONTEND_TOOLS, mint, parse_sse
from tests.fakes import ai, tool_call
from tests.test_a2ui import GUIDE, RENDER_UI_TOOL, surface
from tests.test_flow import make_client

TOKEN = mint(ALICE)


def body(thread, messages, forwarded=None):
    return {"threadId": thread, "runId": f"r-{uuid.uuid4().hex[:8]}", "state": {}, "messages": messages,
            "tools": [*FRONTEND_TOOLS, RENDER_UI_TOOL], "context": [GUIDE], "forwardedProps": forwarded or {}}


def user(text):
    return {"id": f"u-{uuid.uuid4().hex[:8]}", "role": "user", "content": text}


def run(client, thread, messages, forwarded=None):
    r = client.post("/agent", json=body(thread, messages, forwarded), headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200, r.text
    events = parse_sse(r.text)
    assert not [e for e in events if e["type"] == "RUN_ERROR"], [e for e in events if e["type"] == "RUN_ERROR"]
    snaps = [e for e in events if e["type"] == "MESSAGES_SNAPSHOT"]
    assert snaps, "no MESSAGES_SNAPSHOT"
    return events, snaps[-1]["messages"]


def answer_render_ui(messages):
    """What the CopilotKit runtime/client adds: a tool result for every render_ui call."""
    out = list(messages)
    answered = {m.get("toolCallId") for m in out if m.get("role") == "tool"}
    for m in messages:
        for tc in m.get("toolCalls") or []:
            if tc["function"]["name"] == "render_ui" and tc["id"] not in answered:
                out.append({"id": f"tr-{uuid.uuid4().hex[:8]}", "role": "tool", "toolCallId": tc["id"],
                            "content": json.dumps({"status": "rendered", "applied": 2, "calls": 0, "rejected": []})})
    return out


def render_ids(messages):
    return [tc["id"] for m in messages for tc in (m.get("toolCalls") or []) if tc["function"]["name"] == "render_ui"]


def test_full_thread_survives_subagent_run_and_form_submit(fake_sources):
    gaps_follow = [{"id": "gaps", "component": "Gaps", "items": []},
                   {"id": "follow", "component": "FollowUp", "items": [{"label": "x", "message": "y"}]}]
    form = {"target": "chat", "operations": [
        {"version": "1.0", "createSurface": {"surfaceId": "scope-1", "dataModel": {"form": {"product": "All products"}},
                                             "components": [{"id": "root", "component": "Form", "children": ["product", "go"],
                                                             "onSubmit": {"event": {"name": "scope", "userMessage": "SLA in scope",
                                                                                    "context": {"product": {"@path": "/form/product"}}}}}]}},
        {"version": "1.0", "updateComponents": {"surfaceId": "scope-1", "components": [
            {"id": "product", "component": "Select", "label": "Product", "options": ["All products", "Portal"], "value": {"@path": "/form/product"}},
            {"id": "go", "component": "Button", "label": "Continue", "submit": True}]}}]}
    main_script = [
        # turn 1: case
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"})),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "Case [1]"}, *gaps_follow, sid="case-1"))),
        # turn 2: follow-up
        ai(tool_call("jira_get_issue", {"key": "PORT-4821"})),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "8.2.3 [2]"}, *gaps_follow, sid="fix-1"))),
        # turn 3: SLA question -> scope form
        ai(tool_call("render_ui", form)),
        # turn 4: form submit -> data-analyst -> analytics surface
        ai(tool_call("task", {"subagent_type": "data-analyst", "description": "Count breached Portal cases Q3 2026"})),
        ai(tool_call("render_ui", surface({"id": "h", "component": "Title", "text": "Q3 2026: 10 breached"}, *gaps_follow, sid="sla-1"))),
    ]
    fast_script = [ai(tool_call("servicenow_aggregate_cases", {"group_by": ["product"], "filters": {"sla_breached": True}})),
                   AIMessage(content="Portal: 10")]
    client, main, fast = make_client(fake_sources.url, main_script, fast_script)
    thread = f"t-snap-{uuid.uuid4().hex[:6]}"
    with client:
        _, msgs = run(client, thread, [user("CS0012345")])
        _, msgs = run(client, thread, answer_render_ui(msgs) + [user("When is the fix for PORT-4821 expected to ship?")])
        _, msgs = run(client, thread, answer_render_ui(msgs) + [user("What breached SLA last quarter?")])
        assert len(render_ids(msgs)) == 3
        submit = user("What breached SLA for cases opened in Q3 2026 in the selected scope?\n\nproduct: Portal")
        before = answer_render_ui(msgs) + [submit]
        events, final = run(client, thread, before, forwarded={"copilotkit_action": {"name": "scope", "context": {"product": "Portal"}}})

    final_ids = [m["id"] for m in final]
    missing = [m for m in before if m["id"] not in final_ids]
    assert not missing, f"snapshot dropped {[(m['role'], m.get('content', '')[:40]) for m in missing]}"
    texts = [m.get("content") for m in final if m.get("role") == "user"]
    assert texts == ["CS0012345", "When is the fix for PORT-4821 expected to ship?", "What breached SLA last quarter?",
                     submit["content"]]
    assert len(render_ids(final)) == 4  # every surface, including the analytics answer after delegation
    # the analytics render_ui reached the UI as a tool call in this run
    starts = [e for e in events if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "render_ui"]
    assert len(starts) == 1 and starts[0]["toolCallId"] == render_ids(final)[-1]
    # order is preserved: user messages appear in thread order
    order = [final_ids.index(m["id"]) for m in before if m["role"] == "user"]
    assert order == sorted(order)


def test_snapshot_is_complete_even_if_client_sends_partial_history(fake_sources):
    """A client that resends only part of the thread (e.g. a stale message list on a form-submit run)
    still gets the whole thread back, in order, from the checkpoint."""
    gf = [{"id": "gaps", "component": "Gaps", "items": []}]
    main_script = [
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "one"}, *gf, sid="s1"))),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "two"}, *gf, sid="s2"))),
        ai(tool_call("task", {"subagent_type": "data-analyst", "description": "count"})),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "three"}, *gf, sid="s3"))),
    ]
    fast_script = [AIMessage(content="Portal: 10")]
    client, _, _ = make_client(fake_sources.url, main_script, fast_script)
    thread = f"t-partial-{uuid.uuid4().hex[:6]}"
    with client:
        _, m1 = run(client, thread, [user("first")])
        first_turn = answer_render_ui(m1)
        _, m2 = run(client, thread, first_turn + [user("second")])
        # stale client: resends only the first turn plus the form-submit message
        submit = user("third (form submit)\n\nproduct: Portal")
        _, final = run(client, thread, first_turn + [submit],
                       forwarded={"copilotkit_action": {"name": "scope", "context": {"product": "Portal"}}})
    users = [m["content"] for m in final if m["role"] == "user"]
    assert users == ["first", "second", submit["content"]]
    assert len(render_ids(final)) == 3
