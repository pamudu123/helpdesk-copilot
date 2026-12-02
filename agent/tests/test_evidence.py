"""Unit tests: reducers, tool-result parsing and the deterministic citation check."""
from __future__ import annotations

import json

from agent.evidence import (RESET, check_answer, check_text, evidence_reducer, parse_tool_payload,
                            progress_reducer, sources_status_reducer, to_register_item)


def ev(source, rid, **kw):
    return {"source": source, "record_type": "case", "id": rid, "title": rid, "url": f"/records/{source}/{rid}", **kw}


def test_evidence_reducer_numbers_dedupes_and_ignores_incoming_n():
    reg = evidence_reducer([], [ev("servicenow", "CS1"), ev("jira", "PORT-1")])
    assert [(e["id"], e["n"]) for e in reg] == [("CS1", 1), ("PORT-1", 2)]
    # a subagent's register numbered from 1 again: duplicates dropped, new ones appended
    reg = evidence_reducer(reg, [ev("jira", "PORT-1", n=1), ev("sharepoint", "DOC-1", n=2)])
    assert [(e["id"], e["n"]) for e in reg] == [("CS1", 1), ("PORT-1", 2), ("DOC-1", 3)]
    # link annotation of an existing item, never a renumber
    reg = evidence_reducer(reg, [{"source": "jira", "id": "PORT-1", "link_status": "verified", "link_id": 7}])
    assert reg[1]["link_status"] == "verified" and reg[1]["n"] == 2 and len(reg) == 3
    # invalid items are ignored
    assert len(evidence_reducer(reg, [{"source": "x", "id": "1"}, ev("servicenow", None)])) == 3


def test_progress_and_status_reducers():
    p = progress_reducer([], [{"label": "Case read", "status": "running"}])
    p = progress_reducer(p, [{"label": "Case read", "status": "done"}, {"label": "Jira searched", "status": "running"}])
    assert p == [{"label": "Case read", "status": "done"}, {"label": "Jira searched", "status": "running"}]
    assert progress_reducer(p, {RESET: []}) == []
    s = sources_status_reducer({}, {RESET: {"servicenow": "unused", "jira": "unused"}})
    s = sources_status_reducer(s, {"servicenow": "ok"})
    s = sources_status_reducer(s, {"servicenow": "down", "jira": "down"})
    assert s == {"servicenow": "partial", "jira": "down"}


def test_parse_payload_and_register_item():
    content = [{"type": "text", "text": json.dumps({"items": [], "total": 0})}]
    assert parse_tool_payload(content) == {"items": [], "total": 0}
    assert parse_tool_payload("x", {"structured_content": {"result": {"a": 1}}}) == {"a": 1}
    item = {"source": "jira", "record_type": "link", "id": "PORT-1", "title": "t", "url": "/records/jira/PORT-1",
            "excerpt": "x" * 900, "fields": {"status": "inferred", "link_id": 3}}
    reg = to_register_item(item)
    assert reg["link_status"] == "inferred" and reg["link_id"] == 3 and len(reg["excerpt"]) <= 400
    assert to_register_item({**item, "id": None}) is None
    assert to_register_item({**item, "fields": {"redacted": True}}) is None


EVIDENCE = [ev("servicenow", "CS1", n=1), ev("jira", "PORT-1", n=2)]


def test_check_answer_drops_unknown_cites_and_records_gap():
    answer = {
        "kind": "case", "title": "CS1 [1] [7]",
        "summary": {"number": "CS1", "priority": "P2", "state": "Open", "product": "Portal", "version": "8.2",
                    "problem": "signed out [1][9]", "cites": [1, 9, "2", "x"]},
        "timeline": [{"date": "12 Nov", "event": "opened [3]", "cites": [3]}],
        "similar": [{"id": "CS9", "summary": "s", "redacted": True, "cites": [2]}],
        "next_steps": [{"action": "apply workaround", "cites": [2, 2]}],
    }
    checked, removed = check_answer(answer, EVIDENCE)
    assert removed == [3, 7, 9]
    assert checked["summary"]["cites"] == [1, 2]
    assert checked["summary"]["problem"] == "signed out [1]"
    assert checked["title"] == "CS1 [1] "
    assert checked["timeline"][0]["cites"] == [] and checked["timeline"][0]["event"] == "opened "
    assert checked["next_steps"][0]["cites"] == [2]
    assert "id" not in checked["similar"][0]
    assert checked["gaps"] and "[3], [7], [9]" in checked["gaps"][-1]
    assert answer["summary"]["cites"] == [1, 9, "2", "x"]  # input not mutated


def test_check_answer_always_has_gaps_and_handles_garbage():
    checked, removed = check_answer({"kind": "topic", "title": "t"}, EVIDENCE)
    assert checked["gaps"] == [] and removed == []
    checked, _ = check_answer("not json", EVIDENCE)
    assert isinstance(checked["gaps"], list) and checked["gaps"]
    checked, removed = check_answer({"title": "t", "knowledge": "oops", "gaps": "x"}, [])
    assert checked["knowledge"] == [] and checked["gaps"] == []


def test_check_answer_with_empty_register_removes_everything():
    checked, removed = check_answer({"kind": "case", "title": "x", "summary": {"cites": [1]}, "gaps": ["SharePoint down"]}, [])
    assert removed == [1] and checked["summary"]["cites"] == []
    assert checked["gaps"][0] == "SharePoint down" and len(checked["gaps"]) == 2


def test_check_text():
    text, removed = check_text("Fix in 8.2.3 [2]; see [5].", EVIDENCE)
    assert removed == [5] and "[2]" in text and "[5]" not in text.split("\n")[0]


def test_check_answer_drops_invented_link_ids():
    evidence = [ev("jira", "PORT-1", n=1, link_status="verified", link_id=7)]
    checked, _ = check_answer({"kind": "case", "title": "t", "gaps": [], "engineering": [
        {"key": "PORT-1", "title": "a", "status": "x", "link": "verified", "link_id": 7, "cites": [1]},
        {"key": "PORT-2", "title": "b", "status": "x", "link": "inferred", "link_id": 0, "cites": []}]}, evidence)
    assert checked["engineering"][0]["link_id"] == 7 and "link_id" not in checked["engineering"][1]
