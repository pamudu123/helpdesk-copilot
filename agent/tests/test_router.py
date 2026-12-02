"""Quick answering path (router.py): rules, classifier, quick turn on the fast model,
escalation and the quick budget. The deep path is the unchanged full agent."""
from __future__ import annotations

from langchain_core.messages import AIMessage

from agent.router import DEEP, QUICK, parse_decision, rule_route
from tests.fakes import ai, tool_call
from tests.test_a2ui import surface
from tests.test_flow import make_client
from tests.test_thread_snapshot import answer_render_ui, run, user

GAPS_FOLLOW = [{"id": "gaps", "component": "Gaps", "items": []},
               {"id": "follow", "component": "FollowUp", "items": [{"label": "x", "message": "y"}]}]


def test_rules():
    assert rule_route("CS0012345") == (DEEP, "case investigation")
    assert rule_route("  case cs0012345? ")[0] == DEEP
    assert rule_route("Why do users get signed out?")[0] == DEEP
    assert rule_route("Find similar cases")[0] == DEEP
    assert rule_route("hi")[0] == QUICK
    assert rule_route("Thanks!")[0] == QUICK
    assert rule_route("When does the PORT-4821 fix ship?") == (QUICK, "named record lookup")
    assert rule_route("And PORT-4821?") is None  # classifier decides
    assert rule_route("")[0] == DEEP


# Routing evaluation: (question, earlier turns exist, expected route; None = the classifier decides).
ROUTE_EVAL = [
    # analytics with a stated scope: one aggregate call, chart + table -> quick
    ("How many Portal cases opened in Q3 2026 breached SLA, by priority?", False, QUICK),
    ("Count of P1 cases opened in 2026 by product", False, QUICK),
    ("How many Billing cases were opened last quarter?", False, QUICK),
    ("Break down cases opened in Q2 2026 by assignment group", False, QUICK),
    ("SLA breaches for Portal Support in November 2026", False, QUICK),
    # analytics that need a scope form or the history index -> deep
    ("What breached SLA last quarter?", False, DEEP),
    ("How many cases do we have?", False, DEEP),
    ("How many cases are linked to each Jira issue in Q3 2026?", False, DEEP),
    ("Cases by fix version for Portal in 2026", False, DEEP),
    # follow-ups whose scope lives in the conversation -> classifier
    ("Same for Billing, how many?", True, None),
    ("Break it down by priority", True, None),
    # named records with a field question -> quick
    ("When does the PORT-4821 fix ship?", True, QUICK),
    ("Has PORT-4821's fix date changed?", True, QUICK),
    ("Who is assigned to CS0013001?", False, QUICK),
    ("What is the SLA on CS0012345 now?", True, QUICK),
    # investigations, reasoning, search, drafts -> deep
    ("CS0012345", False, DEEP),
    ("Why do Portal users get signed out?", False, DEEP),
    ("Draft L3 summary for CS0012345", True, DEEP),
    ("Show other open cases with this error", True, DEEP),
    ("How do we troubleshoot SSO timeouts on Portal 8?", False, DEEP),
    ("Find cases about invoice runs failing", False, DEEP),
    # small talk -> quick; vague -> classifier
    ("thanks!", True, QUICK),
    ("Tell me about the Billing outage", False, None),
]


def test_route_evaluation_list():
    wrong = []
    for question, history, expected in ROUTE_EVAL:
        got = rule_route(question, history)
        if (got[0] if got else None) != expected:
            wrong.append((question, expected, got))
    assert not wrong, wrong
    assert len(ROUTE_EVAL) >= 20


def test_parse_decision():
    assert parse_decision("QUICK") == QUICK
    assert parse_decision("deep.") == DEEP
    assert parse_decision("**QUICK** because…") == QUICK
    assert parse_decision("maybe") is None
    assert parse_decision("") is None


def _texts(events):
    return "".join(e.get("delta", "") for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


def _progress_labels(events):
    snaps = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]
    return [p["label"] for p in (snaps[-1].get("progress") or [])] if snaps else []


def _system(call):
    if not call.get("messages"):
        return ""
    c = call["messages"][0]["content"]
    return c if isinstance(c, str) else "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in c)


def test_quick_follow_up_runs_on_the_fast_model(fake_sources):
    main_script = [  # turn 1: case ID -> deep by rule (no classifier call)
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"})),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "Case [1]"}, *GAPS_FOLLOW, sid="case-1"))),
    ]
    fast_script = [
        AIMessage(content="QUICK"),  # turn 2 classifier
        ai(tool_call("jira_get_issue", {"key": "PORT-4821"})),
        ai(tool_call("render_ui", surface(
            {"id": "eng", "component": "IssueCard", "issue_key": "PORT-4821", "title": "Refresh token", "status": "In Review",
             "fix_version": "8.2.3", "link": "verified", "cites": [2]},
            {"id": "t", "component": "Text", "text": "Fix ships in 8.2.3 [2] [99]"}, *GAPS_FOLLOW, sid="fix-1"))),
    ]
    client, main, fast = make_client(fake_sources.url, main_script, fast_script, quick_path=True)
    with client:
        events, msgs = run(client, "t-quick", [user("CS0012345")])
        assert "Full investigation" in _progress_labels(events)
        main_calls_after_turn1 = len([c for c in main.calls if "messages" in c])

        events, msgs = run(client, "t-quick", [*answer_render_ui(msgs), user("And PORT-4821?")])

    # the main model was not used in turn 2
    assert len([c for c in main.calls if "messages" in c]) == main_calls_after_turn1
    model_calls = [c for c in fast.calls if "messages" in c]
    assert len(model_calls) == 3  # classifier + two quick steps
    assert "QUICK or DEEP" in _system(model_calls[0])
    assert "quick answer mode" in _system(model_calls[1])
    assert "Generative UI guide" not in _system(model_calls[1])  # the 35 KB guide is not sent
    assert "Evidence register" in _system(model_calls[1])  # CaseIntelMiddleware note still added
    assert "Skills" not in _system(model_calls[1]) and "write_todos" not in _system(model_calls[1])
    bound = [c["bound_tools"] for c in fast.calls if "bound_tools" in c][-1]
    assert "jira_get_issue" in bound and "render_ui" in bound and "escalate_to_investigation" in bound
    assert not {"task", "read_file", "servicenow_search_cases", "history_find_similar_cases"} & set(bound)
    # the classifier's word never reaches the chat
    assert "QUICK" not in _texts(events)
    assert "Quick answer" in _progress_labels(events)
    # the citation check still runs on quick answers: [99] is not in the register
    args = [e for e in events if e["type"] == "TOOL_CALL_ARGS"]
    rendered = "".join(e["delta"] for e in args)
    assert "8.2.3 [2] [99]" not in rendered and "8.2.3 [2]" in rendered
    assert "removed [99]" in rendered  # and the removal is reported in Gaps


def test_quick_model_can_escalate_to_the_deep_path(fake_sources):
    main_script = [
        ai(tool_call("servicenow_search_cases", {"query": "SAML login"})),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "Found"}, *GAPS_FOLLOW, sid="s-1"))),
    ]
    fast_script = [AIMessage(content="QUICK"),
                   ai(tool_call("escalate_to_investigation", {"reason": "needs a topic search"}))]
    client, main, fast = make_client(fake_sources.url, main_script, fast_script, quick_path=True)
    with client:
        events, _ = run(client, "t-esc", [user("Any open SAML cases?")])
    main_calls = [c for c in main.calls if "messages" in c]
    assert len(main_calls) == 2
    assert "quick answer mode" not in _system(main_calls[0])
    labels = _progress_labels(events)
    assert "Quick answer" in labels and "Full investigation" in labels
    main_bound = [c["bound_tools"] for c in main.calls if "bound_tools" in c][-1]
    assert "escalate_to_investigation" not in main_bound and "task" in main_bound


def test_classifier_failure_uses_the_deep_path(fake_sources):
    def boom(_messages):
        raise RuntimeError("model down")

    main_script = [ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "ok"}, *GAPS_FOLLOW, sid="s-1")))]
    client, main, fast = make_client(fake_sources.url, main_script, [boom], quick_path=True)
    with client:
        events, _ = run(client, "t-fail", [user("And PORT-4821?")])
    assert len([c for c in main.calls if "messages" in c]) == 1
    assert "Full investigation" in _progress_labels(events)


def test_quick_budget_hands_over_to_the_deep_path(fake_sources):
    main_script = [ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "done"}, *GAPS_FOLLOW, sid="s-1")))]
    fast_script = [AIMessage(content="QUICK"), ai(tool_call("jira_get_issue", {"key": "PORT-4821"}))]
    client, main, fast = make_client(fake_sources.url, main_script, fast_script, quick_path=True, quick_max_model_calls=1)
    with client:
        events, _ = run(client, "t-budget", [user("And PORT-4821?")])
    assert len([c for c in fast.calls if "messages" in c]) == 2  # classifier + one quick step
    assert len([c for c in main.calls if "messages" in c]) == 1  # then the deep path finished
    assert "Full investigation" in _progress_labels(events)


def test_small_talk_skips_the_classifier(fake_sources):
    fast_script = [ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "Hi!"},
                                                     GAPS_FOLLOW[1], sid="hi-1")))]
    client, main, fast = make_client(fake_sources.url, [], fast_script, quick_path=True)
    with client:
        run(client, "t-hi", [user("hi")])
    calls = [c for c in fast.calls if "messages" in c]
    assert len(calls) == 1 and "quick answer mode" in _system(calls[0])
    assert not [c for c in main.calls if "messages" in c]


def test_scoped_analytics_goes_straight_to_the_quick_path(fake_sources):
    # was: classifier QUICK -> quick model escalated -> deep path (29 s live). Now: rule -> quick, one aggregate call.
    fast_script = [
        ai(tool_call("servicenow_aggregate_cases", {"group_by": ["priority"], "filters": {
            "product": "Portal", "sla_breached": True, "opened_after": "2026-07-01", "opened_before": "2026-10-01"}})),
        ai(tool_call("render_ui", surface({"id": "h", "component": "Title", "text": "10 Portal cases breached SLA in Q3 2026"},
                                          {"id": "tbl", "component": "Table", "columns": ["Priority", "Cases"], "rows": [["P2", 10]]},
                                          *GAPS_FOLLOW, sid="sla-1"))),
    ]
    client, main, fast = make_client(fake_sources.url, [], fast_script, quick_path=True)
    with client:
        events, _ = run(client, "t-sla", [user("How many Portal cases opened in Q3 2026 breached SLA, by priority?")])
    calls = [c for c in fast.calls if "messages" in c]
    assert len(calls) == 2 and all("quick answer mode" in _system(c) for c in calls)  # no classifier call
    assert not [c for c in main.calls if "messages" in c]
    labels = _progress_labels(events)
    assert "Quick answer" in labels and "Full investigation" not in labels
