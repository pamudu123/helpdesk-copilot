"""Causes the user ruled out ("not PORT-4821, what else?") — private per-thread state.

- `parse_rule_out(text)` deterministically picks ruled-out causes out of the user's message:
  record keys (PORT-4821, DOC-0042) named after a negation ("not", "isn't", "rule out",
  "exclude", ...), and a short free-text cause in "not the load balancer, what else?".
- `rule_out_cause` lets the model record a cause the parser missed.
- `ExclusionMiddleware` records them in `excluded_causes` (PrivateStateAttr: never in the input
  or output schema, never streamed), tells the model on every call of the turn which causes are
  out, and the A2UI check (a2ui.py) lists them in `Hypothesis.ruled_out`.
"""
from __future__ import annotations

import re
from typing import Annotated, Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.types import Command

from .router import last_user_text
from .state import CaseIntelState, merge_causes

RULE_OUT = "rule_out_cause"
_FRONTEND_RESULT = {"show_answer", "ask_scope", "render_ui"}

_KEY = r"(?:PORT|BILL|REP|SEC)-\d+|DOC-\d+"
_NEG = r"(?:not|isn'?t|is\s+not|wasn'?t|no\b|rule[sd]?\s+out|ruled\s+out|exclud\w*|eliminat\w*|other\s+than|besides|except|apart\s+from)"
# a negation followed, within the same clause, by one or more record keys
_NEG_KEYS = re.compile(rf"\b{_NEG}\s+(?:(?:it|that|the|issue|bug|ticket|cause|case|doc(?:ument)?|is|was|be|as|a|:)\s+)*((?:{_KEY})(?:\s*(?:,|and|or|/|nor)\s*(?:{_KEY}))*)", re.I)
_KEY_RE = re.compile(_KEY, re.I)
# "<cause> is ruled out" / "<KEY> is not it"
_KEYS_THEN_NEG = re.compile(rf"\b((?:{_KEY})(?:\s*(?:,|and)\s*(?:{_KEY}))*)\s+(?:is|was|has\s+been|can\s+be)\s+(?:ruled\s+out|excluded|not\s+(?:it|the\s+cause))", re.I)
# free text: "not the load balancer, what else?" / "it's not a network issue — anything else?"
_FREE = re.compile(r"^\s*(?:ok(?:ay)?[,.]?\s+)?(?:it'?s\s+|it\s+is\s+)?not\s+(?:the\s+|a\s+|an\s+)?([a-z][\w .'/-]{2,60}?)\s*[,.;:!?—–-]+\s*(?:so\s+)?(?:what\s+else|anything\s+else|what\s+other|other\s+causes?|what\s+now)", re.I)


def parse_rule_out(text: str) -> list[str]:
    """Ruled-out causes named in a user message, in order, deduplicated (case-insensitive)."""
    if not text:
        return []
    found: list[str] = []
    for m in [*_NEG_KEYS.finditer(text), *_KEYS_THEN_NEG.finditer(text)]:
        found.extend(k.upper() for k in _KEY_RE.findall(m.group(1)))
    if not found:
        m = _FREE.search(text)
        if m and not _KEY_RE.search(m.group(1)):
            found.append(m.group(1).strip())
    return merge_causes([], found)


@tool(RULE_OUT)
def rule_out_cause(cause: str, tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """Record a cause the user has ruled out for this conversation (e.g. "PORT-4821" or "the load
    balancer"), when the application did not already list it under 'Ruled out by the user'.
    Read-only: it only changes what this conversation investigates."""
    cause = " ".join(str(cause or "").split())[:80]
    return Command(update={
        "excluded_causes": [cause] if cause else [],
        "messages": [ToolMessage(content=f"Recorded: {cause or '(empty)'} is ruled out for this conversation.",
                                 tool_call_id=tool_call_id, name=RULE_OUT)],
    })


def exclusion_note(causes: list[str]) -> str:
    listed = ", ".join(causes)
    return ("## Ruled out by the user (this conversation)\n"
            f"{listed}\n"
            "The user has ruled these out as the cause. Do not present any of them as the likely cause again. "
            "Re-investigate the case for OTHER causes (case-investigation skill: re-read the case and notes, search "
            "Jira / documents / similar cases with keywords that do not target the ruled-out cause; similar cases "
            "that were resolved by the ruled-out fix are weaker evidence now). Answer with `Hypothesis` components for "
            "the remaining candidates, each with `ruled_out` listing the excluded causes (shown struck through), plus "
            "NextSteps, Gaps (say if no other cause is supported by the evidence) and FollowUp.")


class ExclusionMiddleware(AgentMiddleware):
    state_schema = CaseIntelState
    tools = [rule_out_cause]

    @property
    def name(self) -> str:
        return "ExclusionMiddleware"

    async def abefore_agent(self, state: dict[str, Any], runtime: Any) -> dict[str, Any] | None:
        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        if getattr(last, "type", None) == "tool" and getattr(last, "name", None) in _FRONTEND_RESULT:
            return None  # a frontend tool result continues the previous turn
        causes = parse_rule_out(last_user_text(messages))
        return {"excluded_causes": causes} if causes else None

    async def awrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]):
        causes = (request.state or {}).get("excluded_causes") or []
        if not causes:
            return await handler(request)
        note = exclusion_note(causes)
        sm = request.system_message
        if sm is None:
            new = SystemMessage(content=note)
        elif isinstance(sm.content, str):
            new = SystemMessage(content=f"{sm.content}\n\n{note}")
        else:
            new = SystemMessage(content=[*sm.content, {"type": "text", "text": note}])
        return await handler(request.override(system_message=new))
