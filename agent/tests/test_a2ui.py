"""Unit + flow tests for the A2UI (`render_ui`) trust check — CONTRACTS §11."""
from __future__ import annotations

import copy
import json

from agent.a2ui import check_render_ui
from tests.conftest import ALICE, FRONTEND_TOOLS, mint, parse_sse, run_input
from tests.fakes import ai, tool_call
from tests.test_flow import make_client

EVIDENCE = [
    {"n": 1, "source": "servicenow", "record_type": "case", "id": "CS0012345", "title": "t", "url": "/records/servicenow/CS0012345"},
    {"n": 2, "source": "jira", "record_type": "issue", "id": "PORT-4821", "title": "t", "url": "/records/jira/PORT-4821",
     "link_status": "verified", "link_id": 7},
]


def surface(*children: dict, root_children: list[str] | None = None, sid: str = "case-1") -> dict:
    ids = root_children if root_children is not None else [c["id"] for c in children]
    return {"target": "chat", "operations": [
        {"version": "1.0", "createSurface": {"surfaceId": sid, "components": [
            {"id": "root", "component": "Column", "children": ids}]}},
        {"version": "1.0", "updateComponents": {"surfaceId": sid, "components": list(children)}},
    ]}


def comps(args: dict) -> dict[str, dict]:
    out = {}
    for op in args["operations"]:
        for kind in ("createSurface", "updateComponents"):
            for c in (op.get(kind) or {}).get("components", []):
                out[c["id"]] = c
    return out


SUMMARY = {"id": "summary", "component": "CaseSummary", "number": "CS0012345", "priority": "P2", "state": "In Progress",
           "product": "Portal", "version": "8.2.1", "problem": "Signed out after expiry [1]", "cites": [1]}
ISSUE = {"id": "eng", "component": "IssueCard", "issue_key": "PORT-4821", "title": "Refresh token", "status": "In Review",
         "fix_version": "8.2.3", "link": "verified", "link_id": 7, "cites": [2]}
GAPS = {"id": "gaps", "component": "Gaps", "items": []}
FOLLOW = {"id": "follow", "component": "FollowUp", "items": [{"label": "Draft L3", "message": "Draft the L3 summary for CS0012345"}]}


def test_valid_surface_is_unchanged():
    args = surface(SUMMARY, ISSUE, GAPS, FOLLOW)
    checked, removed = check_render_ui(args, EVIDENCE)
    assert removed == [] and checked == args


def test_invalid_cites_removed_and_reported_in_gaps():
    bad = {**SUMMARY, "problem": "Signed out [1] [9]", "cites": [1, 9]}
    timeline = {"id": "tl", "component": "Timeline", "items": [{"date": "2026-11-12", "event": "opened [4]", "cites": [4, 1]}]}
    md = {"id": "md", "component": "Markdown", "content": "Apply workaround [2][12]."}
    checked, removed = check_render_ui(surface(bad, timeline, md, GAPS, FOLLOW), EVIDENCE)
    c = comps(checked)
    assert removed == [4, 9, 12]
    assert c["summary"]["cites"] == [1] and c["summary"]["problem"] == "Signed out [1] "
    assert c["tl"]["items"][0]["cites"] == [1] and "[4]" not in c["tl"]["items"][0]["event"]
    assert c["md"]["content"] == "Apply workaround [2]."
    assert any("[4], [9], [12]" in line for line in c["gaps"]["items"])


def test_redacted_similar_item_loses_id_and_unknown_link_id_dropped():
    similar = {"id": "similar", "component": "SimilarCases", "items": [
        {"id": "CS0099999", "summary": "other customer", "redacted": True, "cites": []},
        {"id": "CS0012345", "summary": "ours", "redacted": False, "cites": [1]}]}
    issue = {**ISSUE, "link_id": 99}
    checked, _ = check_render_ui(surface(similar, issue, GAPS, FOLLOW), EVIDENCE)
    c = comps(checked)
    assert "id" not in c["similar"]["items"][0] and c["similar"]["items"][1]["id"] == "CS0012345"
    assert "link_id" not in c["eng"] and c["eng"]["id"] == "eng"


def test_missing_gaps_is_added_before_followup():
    checked, removed = check_render_ui(surface({**SUMMARY, "cites": [1, 5]}, FOLLOW), EVIDENCE)
    c = comps(checked)
    assert c["gaps"]["component"] == "Gaps" and any("[5]" in x for x in c["gaps"]["items"])
    assert c["root"]["children"] == ["summary", "gaps", "follow"]


def test_missing_gaps_with_nothing_removed_gets_empty_gaps():
    checked, _ = check_render_ui(surface(SUMMARY), EVIDENCE)
    c = comps(checked)
    assert c["gaps"]["items"] == [] and c["root"]["children"] == ["summary", "gaps"]


def test_text_only_surface_gets_no_gaps():
    # a greeting: no records or numbers shown, nothing removed -> no "No gaps" card
    hello = {"id": "t", "component": "Text", "text": "Hi! Ask about a case."}
    checked, _ = check_render_ui(surface(hello, FOLLOW), EVIDENCE)
    c = comps(checked)
    assert "gaps" not in c and c["root"]["children"] == ["t", "follow"]
    # ...but a removed citation is still reported
    checked, removed = check_render_ui(surface({**hello, "text": "See [9]"}, FOLLOW), EVIDENCE)
    assert removed and any("[9]" in x for x in comps(checked)["gaps"]["items"])


def test_links_are_relative_records_only():
    btn = {"id": "open", "component": "Button", "label": "Open",
           "onClick": {"functionCall": {"@call": "openUrl", "args": {"url": "http://localhost:3000/records/jira/PORT-4821"}}}}
    ext = {"id": "ext", "component": "Button", "label": "Evil",
           "onClick": {"functionCall": {"@call": "openUrl", "args": {"url": "https://evil.example/steal"}}}}
    checked, _ = check_render_ui(surface(btn, ext, GAPS), EVIDENCE)
    c = comps(checked)
    assert c["open"]["onClick"]["functionCall"]["args"]["url"] == "/records/jira/PORT-4821"
    assert "onClick" not in c["ext"]


def test_envelope_variants_string_operations_and_bindings():
    args = surface({"id": "similar", "component": "SimilarCases", "items": {"@path": "/similar"}},
                   {"id": "gaps", "component": "Gaps", "items": {"@path": "/gaps"}})
    args["operations"][0]["createSurface"]["dataModel"] = {
        "similar": [{"id": "CS0099999", "summary": "x [8]", "redacted": True, "cites": [8, 1]}], "gaps": ["SharePoint down"]}
    args["operations"].append({"version": "1.0", "updateDataModel": {"surfaceId": "case-1", "path": "/note", "value": "see [3]"}})
    raw = {"target": "chat", "operations": json.dumps(args["operations"])}
    checked, removed = check_render_ui(raw, EVIDENCE)
    assert isinstance(checked["operations"], list) and removed == [3, 8]
    dm = checked["operations"][0]["createSurface"]["dataModel"]
    assert dm["similar"][0] == {"summary": "x ", "redacted": True, "cites": [1]}
    assert dm["gaps"][0] == "SharePoint down" and "[3], [8]" in dm["gaps"][1]
    assert checked["operations"][2]["updateDataModel"]["value"] == "see "


def test_garbage_input_does_not_raise():
    for bad in (None, "not json", {"operations": "nope"}, {"operations": [1, "x", {"weird": {}}]}):
        checked, removed = check_render_ui(bad, EVIDENCE)
        assert checked["target"] == "chat" and isinstance(checked["operations"], list)


# --------------------------------------------------------------------------------------------
# Flow: render_ui through the AG-UI endpoint (as the CopilotKit runtime injects it)
# --------------------------------------------------------------------------------------------

RENDER_UI_TOOL = {
    "name": "render_ui",
    "description": "Render or update generative UI surfaces, or call app functions, with A2UI v1.0 operations. Follow the generative UI guide in context.",
    "parameters": {"type": "object", "properties": {
        "target": {"type": "string", "enum": ["chat"]},
        "operations": {"type": "array", "items": {"type": "object"}}}, "required": ["target", "operations"]},
}
GUIDE = {"description": "Generative UI guide: available components, functions, targets, and how to call render_ui.",
         "value": "## Generative UI\nCall `render_ui` to show UI. (test guide)"}


def genui_input(text: str, state: dict | None = None) -> dict:
    body = run_input(text, tools=[*FRONTEND_TOOLS, RENDER_UI_TOOL], state=state)
    body["context"] = [GUIDE]
    return body


def render_args(events):
    starts = [e for e in events if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "render_ui"]
    assert len(starts) == 1, starts
    tid = starts[0]["toolCallId"]
    deltas = [e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS" and e["toolCallId"] == tid]
    ends = [e for e in events if e["type"] == "TOOL_CALL_END" and e["toolCallId"] == tid]
    assert len(ends) == 1
    return json.loads("".join(deltas))


def test_render_ui_flow_held_checked_and_passed_unchanged(fake_sources):
    ui = surface({**SUMMARY, "cites": [1, 77]},
                 {"id": "similar", "component": "SimilarCases", "items": [{"id": "CS0099999", "summary": "x", "redacted": True, "cites": []}]},
                 FOLLOW, sid="case-CS0012345-1")
    script = [ai(tool_call("servicenow_get_case", {"number": "CS0012345"})),
              ai(tool_call("render_ui", copy.deepcopy(ui), cid="call_ui"))]
    client, main, _ = make_client(fake_sources.url, script)
    with client:
        r = client.post("/agent", json=genui_input("CS0012345"), headers={"Authorization": f"Bearer {mint(ALICE)}"})
    events = parse_sse(r.text)
    assert not [e for e in events if e["type"] == "RUN_ERROR"]
    args = render_args(events)  # exactly one START/ARGS.../END, emitted after the check
    c = comps(args)
    assert c["summary"]["cites"] == [1]
    assert "id" not in c["similar"]["items"][0]
    assert c["root"]["children"][-2:] == ["gaps", "follow"] and any("[77]" in x for x in c["gaps"]["items"])
    # render_ui reached the model unchanged, and the guide arrived through the app context
    bound = [b["bound_tools"] for b in main.calls if "bound_tools" in b][0]
    assert "render_ui" in bound
    system = str([m["messages"] for m in main.calls if "messages" in m][0][0]["content"])
    assert "Generative UI guide" in system and "End the turn with exactly ONE `render_ui` call" in system
    state = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"][-1]
    assert {"label": "Citations checked", "status": "done"} in state["progress"]
    assert events[-1]["type"] == "RUN_FINISHED"
    # no backend result was produced for render_ui: the CopilotKit runtime answers it
    assert not [e for e in events if e["type"] == "TOOL_CALL_RESULT" and e["toolCallId"] == "call_ui"]


def test_render_ui_tool_passes_through_unchanged_in_model_request(fake_sources):
    from agent.middleware import CaseIntelMiddleware

    seen = {}

    async def handler(req):
        seen["tools"] = req.tools
        from langchain.agents.middleware.types import ModelResponse
        from langchain_core.messages import AIMessage
        return ModelResponse(result=[AIMessage(content="x")])

    class Req:
        def __init__(self, tools):
            self.tools, self.state, self.system_message = tools, {}, None

        def override(self, **kw):
            r = Req(kw.get("tools", self.tools))
            r.system_message = kw.get("system_message", self.system_message)
            return r

    import asyncio
    tool = {"type": "function", "function": {"name": "render_ui", "description": "d", "parameters": {"type": "object"}}}
    asyncio.run(CaseIntelMiddleware(True).awrap_model_call(Req([tool]), handler))
    assert seen["tools"] == [tool] and seen["tools"][0] is tool


def test_render_ui_history_off(fake_sources):
    ui = surface({"id": "t", "component": "Text", "text": "Keyword search only [1]."}, GAPS, FOLLOW, sid="sim-1")
    script = [ai(tool_call("servicenow_search_cases", {"query": "signed out idle"})),
              ai(tool_call("render_ui", ui))]
    client, main, _ = make_client(fake_sources.url, script)
    with client:
        r = client.post("/agent", json=genui_input("similar to CS0012345?", state={"use_history": False}),
                        headers={"Authorization": f"Bearer {mint(ALICE)}"})
    events = parse_sse(r.text)
    bound = [b["bound_tools"] for b in main.calls if "bound_tools" in b][0]
    assert "render_ui" in bound and not any(n.startswith("history_") for n in bound)
    args = render_args(events)
    assert comps(args)["t"]["text"] == "Keyword search only [1]."  # CS0012398 registered as [1]
    state = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"][-1]
    assert state["use_history"] is False and "history" not in state["sources_status"]
