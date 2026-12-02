"""SLA risk tool wiring (CONTRACTS.md §8b): allowed on the quick path, labelled in progress, and its
case items become citable evidence like any other ServiceNow case."""
from __future__ import annotations

from agent.evidence import payload_items, to_register_item
from agent.middleware import progress_label
from agent.router import QUICK_TOOLS

SLA_RISK_RESULT = {
    "items": [{
        "source": "servicenow", "record_type": "case", "id": "CS0012345",
        "title": "Users signed out and cannot sign back in after session expiry",
        "url": "/records/servicenow/CS0012345", "updated_at": "2026-12-01T08:30:00Z",
        "excerpt": "2h left; Waiting on PORT-4821",
        "fields": {"priority": "P2", "risk": {"score": 80, "level": "high", "hours_left": 2.3,
                                              "reasons": [{"kind": "sla_due", "label": "2h left", "tone": "red"}]}},
    }],
    "total": 1, "truncated": False, "next_cursor": None, "coverage_note": "…", "by_level": {"high": 1}, "scope": "queue",
}


def test_sla_risk_on_quick_path_with_label():
    assert "servicenow_sla_risk" in QUICK_TOOLS
    assert progress_label("servicenow_sla_risk", {"scope": "queue"}) == "SLA risk checked"


def test_sla_risk_items_register_as_case_evidence():
    regs = [to_register_item(i) for i in payload_items(SLA_RISK_RESULT)]
    assert regs[0] is not None
    assert regs[0]["id"] == "CS0012345" and regs[0]["record_type"] == "case"
    assert regs[0]["url"] == "/records/servicenow/CS0012345"
