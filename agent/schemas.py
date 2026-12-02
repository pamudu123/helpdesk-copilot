"""Canonical JSON schemas for the two frontend tools (CONTRACTS §9).

The web app registers `show_answer` and `ask_scope` with CopilotKit (`useFrontendTool` /
`useHumanInTheLoop`). Whatever parameter schema the browser sends, the agent replaces it with
these canonical definitions before the model sees it, so the model always gets the full
`Answer` shape. Only the definitions change; the tool calls still go to the frontend.
"""
from __future__ import annotations

from typing import Any

CITES = {"type": "array", "items": {"type": "integer"}, "description": "Evidence numbers n from the evidence register"}


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required}


ANSWER_SCHEMA: dict[str, Any] = _obj(
    {
        "kind": {"type": "string", "enum": ["case", "topic", "analytics", "similar", "draft"]},
        "title": {"type": "string"},
        "summary": _obj(
            {
                "number": {"type": "string"}, "priority": {"type": "string"}, "state": {"type": "string"},
                "customer": {"type": "string"}, "product": {"type": "string"}, "version": {"type": "string"},
                "sla": {"type": "string", "description": "SLA position, e.g. 'due 2026-12-02 14:00 UTC (3 h left)'"},
                "problem": {"type": "string"}, "cites": CITES,
            },
            ["number", "priority", "state", "product", "version", "problem", "cites"],
        ),
        "timeline": {"type": "array", "items": _obj(
            {"date": {"type": "string"}, "event": {"type": "string"}, "cites": CITES}, ["date", "event", "cites"])},
        "engineering": {"type": "array", "items": _obj(
            {
                "key": {"type": "string"}, "title": {"type": "string"}, "status": {"type": "string"},
                "fix_version": {"type": "string"},
                "link": {"type": "string", "enum": ["verified", "inferred", "candidate"]},
                "link_id": {"type": "integer"}, "cites": CITES,
            },
            ["key", "title", "status", "link", "cites"])},
        "knowledge": {"type": "array", "items": _obj(
            {"id": {"type": "string"}, "title": {"type": "string"}, "applies_to": {"type": "string"},
             "note": {"type": "string"}, "cites": CITES},
            ["id", "title", "cites"])},
        "similar": {"type": "array", "items": _obj(
            {"id": {"type": "string", "description": "Omit when redacted"}, "summary": {"type": "string"},
             "resolution": {"type": "string"}, "redacted": {"type": "boolean"},
             "similarity": {"type": "number"}, "cites": CITES},
            ["summary", "redacted", "cites"])},
        "hypotheses": {"type": "array", "items": _obj(
            {"statement": {"type": "string"}, "support": {"type": "array", "items": {"type": "string"}},
             "against": {"type": "array", "items": {"type": "string"}}, "cites": CITES},
            ["statement", "support", "against", "cites"])},
        "next_steps": {"type": "array", "items": _obj({"action": {"type": "string"}, "cites": CITES}, ["action", "cites"])},
        "table": _obj(
            {"columns": {"type": "array", "items": {"type": "string"}},
             "rows": {"type": "array", "items": {"type": "array", "items": {"type": ["string", "number"]}}},
             "note": {"type": "string"}},
            ["columns", "rows"]),
        "chart": _obj(
            {"type": {"type": "string", "enum": ["bar", "line"]}, "x": {"type": "string"},
             "series": {"type": "array", "items": _obj(
                 {"name": {"type": "string"}, "values": {"type": "array", "items": {"type": "number"}}}, ["name", "values"])},
             "labels": {"type": "array", "items": {"type": "string"}}},
            ["type", "x", "series", "labels"]),
        "draft": _obj({"audience": {"type": "string"}, "text": {"type": "string"}}, ["audience", "text"]),
        "gaps": {"type": "array", "items": {"type": "string"},
                 "description": "Always present. Sources not reached, access denied, truncation. [] when nothing is missing."},
    },
    ["kind", "title", "gaps"],
)

SHOW_ANSWER_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "show_answer",
        "description": (
            "Render a structured answer card in the user's UI. Use for case investigations, topic "
            "searches, similar-case lists, analytics results and drafts. Citations are evidence numbers n "
            "from the evidence register. Call it once, as the last step of the turn."
        ),
        "parameters": _obj({"answer": ANSWER_SCHEMA}, ["answer"]),
    },
}

ASK_SCOPE_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "ask_scope",
        "description": (
            "Ask the user to choose the scope of an analytics question with a small form (human in the loop). "
            "Use only when the scope changes the answer (period, product, assignment group). The tool result "
            "is the user's choice as {field_name: value}."
        ),
        "parameters": _obj(
            {
                "question": {"type": "string"},
                "fields": {"type": "array", "items": _obj(
                    {"name": {"type": "string"}, "label": {"type": "string"},
                     "options": {"type": "array", "items": {"type": "string"}}, "default": {"type": "string"}},
                    ["name", "label", "options"])},
            },
            ["question", "fields"],
        ),
    },
}

FRONTEND_TOOLS = {"show_answer": SHOW_ANSWER_TOOL, "ask_scope": ASK_SCOPE_TOOL}


def tool_name(tool: Any) -> str | None:
    if isinstance(tool, dict):
        return (tool.get("function") or {}).get("name") or tool.get("name")
    return getattr(tool, "name", None)
