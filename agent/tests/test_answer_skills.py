"""Answer features: CaseCompare trust check, customer-facing DraftNote check, ruled-out causes
(private `excluded_causes` state, Hypothesis.ruled_out) and their routing to the deep path."""
from __future__ import annotations

import json

from langchain_core.messages import AIMessage

from agent.a2ui import check_render_ui
from agent.exclusions import parse_rule_out
from agent.router import DEEP, rule_route
from agent.state import merge_causes
from tests.fakes import ai, tool_call
from tests.test_a2ui import EVIDENCE, FOLLOW, GAPS, comps, surface
from tests.test_flow import make_client
from tests.test_thread_snapshot import answer_render_ui, run, user

EV = [*EVIDENCE,
      {"n": 3, "source": "servicenow", "record_type": "case", "id": "CS0011902", "title": "t", "url": "/records/servicenow/CS0011902"}]


def side(number: str, **kw) -> dict:
    return {"number": number, "product": "Portal", "version": "8.2.1", "priority": "P2", "state": "In Progress",
            "symptoms": ["Signed out after idle [1]"], "linked_issues": ["PORT-4821"], "cites": [1], **kw}


def compare(left: dict, right: dict) -> dict:
    return {"id": "cmp", "component": "CaseCompare", "left": left, "right": right,
            "shared": ["Same refresh-token error [1][3]"], "different": ["Different customer [3]"]}


# -- CaseCompare -----------------------------------------------------------------------------------

def test_compare_of_two_retrieved_cases_passes_unchanged():
    args = surface(compare(side("CS0012345"), side("CS0011902", cites=[3], resolution="Runbook workaround [3]")), GAPS, FOLLOW)
    checked, removed = check_render_ui(args, EV)
    assert removed == [] and comps(checked) == comps(args)  # same components (output is split per component)


def test_compare_hides_a_case_that_was_not_retrieved_or_is_denied():
    args = surface(compare(side("CS0012345"), side("CS0012477", symptoms=["secret symptom"], resolution="secret fix")), GAPS, FOLLOW)
    checked, _ = check_render_ui(args, EV)
    c = comps(checked)["cmp"]
    assert c["right"] == {"number": "CS0012477", "unavailable": True}
    assert c["shared"] == [] and c["different"] == []  # would describe the hidden case
    assert c["left"]["number"] == "CS0012345" and c["left"]["symptoms"]
    gaps = comps(checked)["gaps"]["items"]
    assert any("CS0012477: not found or you do not have access" in g for g in gaps)
    assert "secret" not in json.dumps(checked)


def test_compare_access_note_is_not_repeated_when_the_model_said_it():
    gaps = {**GAPS, "items": ["CS0012477 was not found or you do not have access."]}
    checked, _ = check_render_ui(surface(compare(side("CS0012345"), side("CS0012477")), gaps, FOLLOW), EV)
    assert comps(checked)["gaps"]["items"] == ["CS0012477 was not found or you do not have access."]
    assert comps(checked)["cmp"]["right"] == {"number": "CS0012477", "unavailable": True}


def test_compare_redacted_side_and_unknown_issue_and_bad_cites():
    left = side("CS0012345", linked_issues=["PORT-4821", "SEC-207"], cites=[1, 8])
    right = side("CS0011902", redacted=True)
    checked, removed = check_render_ui(surface(compare(left, right), FOLLOW), EV)
    c = comps(checked)
    assert c["cmp"]["right"] == {"number": "CS0011902", "unavailable": True}
    assert c["cmp"]["left"]["linked_issues"] == ["PORT-4821"] and c["cmp"]["left"]["cites"] == [1]
    assert removed == [8]
    gaps = c["gaps"]["items"]  # added because CaseCompare shows records
    assert any("SEC-207" in g for g in gaps) and any("[8]" in g for g in gaps)
    assert c["root"]["children"] == ["cmp", "gaps", "follow"]


def test_compare_with_a_made_up_number_does_not_echo_it():
    checked, _ = check_render_ui(surface(compare(side("CS0012345"), side("Halcyon's other case")), GAPS), EV)
    assert comps(checked)["cmp"]["right"] == {"number": "A case", "unavailable": True}


# -- DraftNote -------------------------------------------------------------------------------------

def draft(text: str, **kw) -> dict:
    return {"id": "draft", "component": "DraftNote", "audience": "Customer (Halcyon Health)", "kind": "customer_update",
            "tone": "formal", "case_number": "CS0012345", "text": text, **kw}


def test_customer_draft_never_names_other_cases_and_flags_jira_keys():
    text = "Regarding CS0012345: the same issue was seen in CS0012398 and CS0012410. PORT-4821 will fix it."
    checked, _ = check_render_ui(surface(draft(text), GAPS, FOLLOW), EV)
    c = comps(checked)
    assert c["draft"]["text"] == "Regarding CS0012345: the same issue was seen in another case and another case. PORT-4821 will fix it."
    gaps = " ".join(c["gaps"]["items"])
    assert "CS0012398, CS0012410" in gaps and "PORT-4821" in gaps


def test_customer_draft_detected_from_audience_and_first_case():
    text = "Update on CS0012345. Similar to CS0011902."
    d = {"id": "draft", "component": "DraftNote", "audience": "customer", "text": text}
    checked, _ = check_render_ui(surface(d, GAPS), EV)
    assert comps(checked)["draft"]["text"] == "Update on CS0012345. Similar to another case."


def test_internal_drafts_keep_case_numbers_and_keys():
    text = "L3: CS0012345 matches CS0012398; PORT-4821 [2]."
    args = surface(draft(text, audience="L3", kind="l3_escalation"), GAPS, FOLLOW)
    checked, _ = check_render_ui(args, EV)
    assert comps(checked) == comps(args)  # same components (output is split per component)


# -- ruled-out causes ------------------------------------------------------------------------------

HYP = {"id": "hyp", "component": "Hypothesis", "statement": "Clock skew on the IdP [1]", "support": ["Logs [1]"],
       "against": [], "cites": [1]}


def test_hypothesis_lists_the_causes_the_user_ruled_out():
    checked, _ = check_render_ui(surface(HYP, {**HYP, "id": "hyp2"}, GAPS, FOLLOW), EV, ["PORT-4821", "load balancer"])
    c = comps(checked)
    assert c["hyp"]["ruled_out"] == ["PORT-4821 (ruled out by you)", "load balancer (ruled out by you)"]
    assert "ruled_out" not in c["hyp2"]  # listed once per surface


def test_hypothesis_ruled_out_already_listed_is_not_duplicated():
    hyp = {**HYP, "ruled_out": ["PORT-4821 — user confirmed the fix is deployed [2]"]}
    checked, _ = check_render_ui(surface(hyp, GAPS), EV, ["PORT-4821"])
    assert comps(checked)["hyp"]["ruled_out"] == ["PORT-4821 — user confirmed the fix is deployed [2]"]


def test_parse_rule_out():
    assert parse_rule_out("not PORT-4821, what else?") == ["PORT-4821"]
    assert parse_rule_out("It's not PORT-4821 or BILL-12. Anything else?") == ["PORT-4821", "BILL-12"]
    assert parse_rule_out("Rule out DOC-0042 please") == ["DOC-0042"]
    assert parse_rule_out("PORT-4821 is ruled out — other causes?") == ["PORT-4821"]
    assert parse_rule_out("not the load balancer, what else?") == ["load balancer"]
    assert parse_rule_out("When does PORT-4821 ship?") == []
    assert parse_rule_out("CS0012345") == []
    assert merge_causes(["PORT-4821"], ["port-4821", "load balancer", 3]) == ["PORT-4821", "load balancer"]


def test_router_sends_compare_rule_out_and_rewrite_to_the_deep_path():
    for text in ["Compare CS0012345 with CS0011902", "CS0012345 vs CS0011902", "not PORT-4821, what else?",
                 "What else could it be?", "Rewrite it more briefly", "Rewrite the draft more briefly"]:
        assert rule_route(text)[0] == DEEP, text


# -- flow: excluded_causes is recorded, used, and never streamed -------------------------------------

def _system(call):
    c = call["messages"][0]["content"]
    return c if isinstance(c, str) else "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in c)


def test_rule_out_is_private_thread_state_and_reaches_the_answer(fake_sources):
    first = [ai(tool_call("servicenow_get_case", {"number": "CS0012345"})),
             ai(tool_call("render_ui", surface({**HYP, "statement": "PORT-4821 [1]"}, GAPS, FOLLOW, sid="case-1")))]
    second = [ai(tool_call("rule_out_cause", {"cause": "the load balancer"})),
              ai(tool_call("render_ui", surface(HYP, GAPS, FOLLOW, sid="case-2")))]
    third = [ai(tool_call("render_ui", surface(HYP, GAPS, FOLLOW, sid="case-3")))]
    client, main, fast = make_client(fake_sources.url, first + second + third)
    with client:
        events1, msgs = run(client, "t-ruleout", [user("CS0012345")])
        events2, msgs = run(client, "t-ruleout", [*answer_render_ui(msgs), user("not PORT-4821, what else?")])
        events3, msgs = run(client, "t-ruleout", [*answer_render_ui(msgs), user("Any other ideas?")])

    calls = [c for c in main.calls if "messages" in c]
    assert "Ruled out by the user" not in _system(calls[0])
    assert "PORT-4821" in _system(calls[2]).split("Ruled out by the user")[1]
    # turn 3: the parsed cause and the tool-recorded one persist for the thread
    note3 = _system(calls[4]).split("Ruled out by the user")[1]
    assert "PORT-4821" in note3 and "the load balancer" in note3
    rendered = "".join(e["delta"] for e in events3 if e["type"] == "TOOL_CALL_ARGS")
    assert "PORT-4821 (ruled out by you)" in rendered and "the load balancer (ruled out by you)" in rendered
    # never streamed to the UI
    for events in (events1, events2, events3):
        for snap in [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]:
            assert "excluded_causes" not in snap
    assert "rule_out_cause" in [c["bound_tools"] for c in main.calls if "bound_tools" in c][-1]


def test_compare_flow_hides_the_inaccessible_case(fake_sources):
    script = [
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"}), tool_call("servicenow_get_case", {"number": "CS0011902"})),
        ai(tool_call("render_ui", surface(compare(side("CS0012345"), side("CS0011902", symptoms=["guessed symptom"])),
                                          GAPS, FOLLOW, sid="cmp-1"))),
    ]
    fast = [AIMessage(content="QUICK")]  # never consulted: "compare" routes by rule
    client, main, fastm = make_client(fake_sources.url, script, fast, quick_path=True)
    with client:
        events, _ = run(client, "t-cmp", [user("Compare CS0012345 with CS0011902")])
    assert not [c for c in fastm.calls if "messages" in c]
    rendered = "".join(e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS")
    assert "guessed symptom" not in rendered
    assert "CS0011902: not found or you do not have access" in rendered


def test_streamed_check_applies_skills_rules_like_the_whole_call():
    """agui.py streams render_ui through RenderStream: drafts, compare and ruled-out causes must be
    checked there exactly as in check_render_ui (the checkpointed message)."""
    from agent.a2ui import RenderStream

    text = "Regarding CS0012345: also seen in CS0012398. PORT-4821 will fix it."
    args = surface(HYP, draft(text), compare(side("CS0012345"), side("CS0099999")), GAPS, FOLLOW)
    excluded = ["load balancer"]
    whole, removed = check_render_ui(args, EV, excluded)
    raw = json.dumps(args)
    stream = RenderStream(EV, excluded)
    out = "".join(stream.push(raw[i:i + 37]) for i in range(0, len(raw), 37))
    rest, streamed, streamed_removed = stream.finish()
    assert json.loads(out + rest) == whole == streamed and streamed_removed == removed
    c = comps(whole)
    assert c["hyp"]["ruled_out"] == ["load balancer (ruled out by you)"]
    assert "another case" in c["draft"]["text"]
    assert any("CS0099999" in g for g in c["gaps"]["items"])
