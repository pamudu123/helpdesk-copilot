"""Quick answering path: route simple turns to a short, cheap procedure; keep the deep path for the rest.

Every turn used to run the full Deep Agents procedure on the main model (skills, subagents and
the ~35 KB generative-UI guide), so a one-fact follow-up cost almost as much as a case
investigation. This middleware decides, once per user turn, between two modes:

- quick: the "quick" model (llm_calls.py), a short system prompt with a compact component guide, and only direct
  record reads (get / check_access / one aggregation) plus the answer tools. No skills, no
  subagents, no search, no history index. For follow-ups answerable from records already in
  the conversation, single-record lookups, exact counts with a clear scope, and small talk.
- deep: unchanged (the "supervisor" model, full prompt, skills, subagents).

Routing: cheap rules first (`rule_route`), then a one-word decision from the "router" model.
Rules: bare case ID, why / root cause / similar / draft, how-to, topic search, cross-source counts
and (on a first message) counts without a stated period+scope -> deep; greetings, counts with a
stated period and product/priority/group or a group-by (one aggregate call: chart + table) and
field questions about a named record -> quick. Anything unclear -> classifier -> else deep.
Every decision is logged (`agent.router`: route, rule or classifier, reason, time).

Safety does not change with the mode: the same evidence register, untrusted-data wrapping,
live access checks and citation check (CaseIntelMiddleware / EvidenceMiddleware) apply.
The quick model can hand over with `escalate_to_investigation`, and a quick turn that needs
more than `quick_max_model_calls` model calls is switched to the deep path automatically.

Order in the main agent: CopilotKitMiddleware -> RouterMiddleware -> CaseIntelMiddleware -> ...
so this middleware replaces the system prompt (incl. the App Context guide) and the tool list
before CaseIntelMiddleware adds the evidence register note and checks the answer.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Annotated, Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from deepagents.middleware.skills import SkillsMiddleware
from langgraph.types import Command

from .context import current_stats
from .evidence import register_digest
from .llm_calls import ROUTER as ROUTER_CALL
from .prompts import QUICK_PROMPT, ROUTER_PROMPT
from .schemas import tool_name
from .state import CaseIntelState

log = logging.getLogger("agent.router")

ESCALATE = "escalate_to_investigation"
QUICK, DEEP = "quick", "deep"
QUICK_LABEL = "Quick answer"
DEEP_LABEL = "Full investigation"

# Direct reads of named records, access checks and exact counts. No keyword search: finding
# records by topic needs several phrasings, which is the deep path's job.
QUICK_TOOLS = frozenset({
    "servicenow_get_case", "servicenow_get_case_notes", "servicenow_check_access", "servicenow_aggregate_cases",
    "servicenow_sla_risk",
    "servicenow_case_trend", "servicenow_list_cases",
    "jira_get_issue", "jira_get_issue_links", "jira_check_access",
    "sharepoint_get_document", "sharepoint_check_access",
})
ANSWER_TOOLS = frozenset({"render_ui", "show_answer", "ask_scope"})

_CASE_ONLY = re.compile(r"^\s*(?:case\s+)?CS\d{5,}\s*[?.!]*\s*$", re.I)
_DEEP_WORDS = re.compile(r"\b(why|root[- ]cause|cause[sd]?|similar|draft|escalat\w*|investigat\w*|hypothes\w*)\b", re.I)
# comparing two cases, and ruling out a cause ("not PORT-4821, what else?") -> re-investigation
_DEEP_PHRASES = re.compile(r"\b(compar\w*|versus|vs\.?|rule[sd]? out|ruled out|what else|anything else|other causes?|rewrite)\b"
                           r"|\bnot\s+(?:PORT|BILL|REP|SEC|DOC)-\d+", re.I)
_SMALL_TALK = re.compile(r"^\s*(hi|hello|hey|thanks|thank you|ok|okay|cool|great|good (morning|afternoon|evening))\b[\s!.?]*$", re.I)
# How-to questions need documents found by keyword search (deep).
_HOW_TO = re.compile(r"\b(how (?:do|can|should) (?:we|i|you)|how to|troubleshoot\w*|workarounds?|best way to)\b", re.I)
# Finding records by topic needs several search phrasings (deep).
_TOPIC = re.compile(r"\b(?:other|similar|related|more) (?:open |resolved |closed )?cases\b|\bcases (?:with|about|like|mentioning|where)\b"
                    r"|\b(?:find|search(?: for)?|look for|anything about)\b", re.I)
# Analytics: exact counts. One servicenow_aggregate_cases call answers them when the scope is stated.
_ANALYTICS = re.compile(r"\b(how many|count|counts|number of|break ?downs?|break(?:ing)? (?:it |them )?down|distribution|trend|rate"
                        r"|percent(?:age)?|share|totals?)\b", re.I)
_SLA_QUESTION = re.compile(r"\b(breach\w*|sla)\b", re.I)
_GROUP_BY = re.compile(r"\b(?:by|per|split by|grouped by) (?:priority|product|state|status|(?:assignment )?group|customer|category|month)\b", re.I)
_CROSS_GROUP_BY = re.compile(r"\b(?:by|per) (?:fix versions?|linked (?:jira )?issues?|jira issues?)\b", re.I)
_PERIOD = re.compile(r"\b(q[1-4](?:\s*20\d\d)?|20\d\d|(?:last|this|previous|past) (?:\d+ )?(?:quarters?|months?|years?|weeks?|days?)"
                     r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? 20\d\d|year to date|ytd|since \w+)\b", re.I)
_SCOPE = re.compile(r"\b(portal|billing|reporting|p[1-4]|all products|portal support|billing support|engineering"
                    r"|my (?:group|team|cases|queue)|cust-\d{3})\b", re.I)
# Counts that join cases to Jira issues / fix versions / documents use the history index (deep).
_CROSS_SOURCE = re.compile(r"\b(linked (?:jira )?issues?|jira|fix versions?|documents?|runbooks?)\b", re.I)
_RECORD_ID = re.compile(r"\b(CS\d{5,}|(?:PORT|BILL|REP|SEC)-\d+|DOC-\d+)\b", re.I)
_FIELD_QUESTION = re.compile(r"\b(status|state|sla|priority|assigned|assignee|owner|who|when|date|fix(?:ed)?|release[sd]?|ship(?:s|ping)?"
                             r"|due|updated|customer|version|done|resolved|closed|still open)\b", re.I)
_FRONTEND_RESULT = {"show_answer", "ask_scope", "render_ui"}


@tool(ESCALATE)
def escalate_to_investigation(reason: str, tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """Hand this question over to the full investigation (skills, subagents, search across sources).
    Call it, and nothing else, when the question cannot be answered with direct record reads."""
    return Command(update={
        "route": {"mode": DEEP, "reason": f"escalated: {reason}"[:200], "announced": False},
        "messages": [ToolMessage(content="Escalated. Continue with the full investigation procedure.",
                                 tool_call_id=tool_call_id, name=ESCALATE)],
    })


def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b if isinstance(b, str) else str(b.get("text", "")) for b in content
                        if isinstance(b, str) or (isinstance(b, dict) and b.get("type") == "text"))
    return ""


def last_user_text(messages: list[Any]) -> str:
    for m in reversed(messages):
        if isinstance(m, HumanMessage) or getattr(m, "type", None) == "human":
            return text_of(m.content).strip()
    return ""


def rule_route(text: str, has_history: bool = False) -> tuple[str, str] | None:
    """Routing that needs no model call; None = ask the classifier (which sees the conversation).

    `has_history`: earlier turns exist, so a short follow-up may take its scope from them."""
    if not text:
        return DEEP, "empty message"
    if _SMALL_TALK.match(text):
        return QUICK, "small talk"
    if _CASE_ONLY.match(text):
        return DEEP, "case investigation"
    if _DEEP_WORDS.search(text):
        return DEEP, "reasoning question"
    if _DEEP_PHRASES.search(text):
        return DEEP, "comparison or ruled-out cause"
    if _HOW_TO.search(text):
        return DEEP, "how-to needs document search"
    has_record = bool(_RECORD_ID.search(text))
    if (_ANALYTICS.search(text) or _GROUP_BY.search(text) or _CROSS_GROUP_BY.search(text)
            or (_SLA_QUESTION.search(text) and not has_record)):
        if _CROSS_SOURCE.search(text):
            return DEEP, "cross-source analytics"
        if _PERIOD.search(text) and (_SCOPE.search(text) or _GROUP_BY.search(text)):
            return QUICK, "analytics with stated scope"
        if not has_history:
            return DEEP, "analytics scope unclear"
        return None  # e.g. "same for Billing": the classifier sees the earlier scope
    if _TOPIC.search(text):
        return DEEP, "topic search"
    if has_record and _FIELD_QUESTION.search(text):
        return QUICK, "named record lookup"
    return None


def parse_decision(reply: str) -> str | None:
    word = reply.strip().split()[0].strip(".:*`\"'").upper() if reply.strip() else ""
    return {"QUICK": QUICK, "DEEP": DEEP}.get(word)


def _transcript(messages: list[Any], limit: int = 6) -> str:
    lines: list[str] = []
    for m in messages:
        kind = getattr(m, "type", None)
        if kind == "human":
            lines.append("User: " + text_of(m.content)[:400])
        elif kind == "ai":
            t = text_of(m.content).strip()
            calls = [c.get("name") for c in (getattr(m, "tool_calls", None) or []) if c.get("name") not in ANSWER_TOOLS]
            if t or calls:
                lines.append("Assistant: " + (t[:300] or "") + (f" (called {', '.join(calls)})" if calls else ""))
    return "\n".join(lines[-limit:])


class RouterMiddleware(AgentMiddleware):
    state_schema = CaseIntelState
    tools = [escalate_to_investigation]

    def __init__(self, router_model: BaseChatModel, quick_model: BaseChatModel | None = None, *,
                 enabled: bool = True, max_quick_calls: int = 4):
        super().__init__()
        self.router_model = router_model  # QUICK/DEEP classifier (llm_calls "router")
        self.quick_model = quick_model or router_model  # quick-path answers (llm_calls "quick")
        self.enabled = enabled
        self.max_quick_calls = max(1, max_quick_calls)

    @property
    def name(self) -> str:
        return "RouterMiddleware"

    # -- once per run ---------------------------------------------------------------------------
    async def abefore_agent(self, state: dict[str, Any], runtime: Any) -> dict[str, Any] | None:
        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        if getattr(last, "type", None) == "tool" and getattr(last, "name", None) in _FRONTEND_RESULT and state.get("route"):
            return None  # a frontend tool result continues the previous turn in the same mode
        if not self.enabled:
            return {"route": {"mode": DEEP, "reason": "quick path off", "announced": False}}
        text = last_user_text(messages)
        has_history = sum(1 for m in messages if getattr(m, "type", None) == "human") > 1
        started = time.perf_counter()
        decided = rule_route(text, has_history)
        via = "rule"
        if decided is None:
            via = "classifier"
            decided = await self._classify(text, state)
        mode, reason = decided
        log.info("route=%s via=%s reason=%r ms=%d question=%r", mode, via, reason,
                 int((time.perf_counter() - started) * 1000), text[:120])
        return {"route": {"mode": mode, "reason": f"{via}: {reason}", "announced": False}}

    async def _classify(self, text: str, state: dict[str, Any]) -> tuple[str, str]:
        prompt = (f"Conversation so far:\n{_transcript(state.get('messages') or [])}\n\n"
                  f"Records already retrieved (evidence register):\n{register_digest(state.get('evidence') or [], limit=40)}\n\n"
                  f"Latest user message:\n{text[:1500]}\n\nAnswer QUICK or DEEP.")
        # Hidden from the chat: CopilotKit / AG-UI skip message events with these metadata flags.
        config = {"metadata": {"copilotkit:emit-messages": False, "emit-messages": False,
                               "copilotkit:emit-tool-calls": False}, "tags": ["router", "langsmith:nostream"]}
        try:
            reply = await self.router_model.ainvoke([SystemMessage(content=ROUTER_PROMPT), HumanMessage(content=prompt)], config=config)
        except Exception as exc:  # noqa: BLE001 - routing must never fail a run
            log.warning("router classifier failed (%s); using the deep path", type(exc).__name__)
            return DEEP, "classifier unavailable"
        stats = current_stats()
        if stats is not None:
            stats.record_llm(ROUTER_CALL, getattr(reply, "usage_metadata", None))
        decision = parse_decision(text_of(reply.content))
        return (decision, "classifier") if decision else (DEEP, "classifier unclear")

    # -- before each model call: announce the mode once; enforce the quick budget ---------------
    async def abefore_model(self, state: dict[str, Any], runtime: Any) -> dict[str, Any] | None:
        route = dict(state.get("route") or {"mode": DEEP, "reason": "no route"})
        update: dict[str, Any] = {}
        if route.get("mode") == QUICK and _model_calls_this_turn(state.get("messages") or []) >= self.max_quick_calls:
            route = {"mode": DEEP, "reason": "quick budget used", "announced": False}
            update["route"] = route
        if not route.get("announced"):
            label = QUICK_LABEL if route.get("mode") == QUICK else DEEP_LABEL
            update["route"] = {**route, "announced": True}
            update["progress"] = [{"label": label, "status": "done"}]
        return update or None

    # -- model call -----------------------------------------------------------------------------
    async def awrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]):
        route = (request.state or {}).get("route") or {}
        if route.get("mode") != QUICK:
            return await handler(request.override(tools=[t for t in request.tools if tool_name(t) != ESCALATE]))
        tools = [t for t in request.tools if (tool_name(t) or "") in QUICK_TOOLS | ANSWER_TOOLS | {ESCALATE}]
        return await handler(request.override(model=self.quick_model, tools=tools,
                                              system_message=SystemMessage(content=QUICK_PROMPT)))


def _model_calls_this_turn(messages: list[Any]) -> int:
    n = 0
    for m in reversed(messages):
        kind = getattr(m, "type", None)
        if kind == "human":
            break
        if isinstance(m, AIMessage) or kind == "ai":
            n += 1
    return n


class QuickAwareSkillsMiddleware(SkillsMiddleware):
    """Deep Agents' skills middleware, silent on quick turns.

    Deep Agents places its own SkillsMiddleware inside user middleware, where it would append the
    skills section after the quick prompt. The agent is built without `skills=` and gets this one
    in its user middleware (after RouterMiddleware) instead; deep turns behave as before."""

    @property
    def name(self) -> str:
        return "QuickAwareSkillsMiddleware"

    async def awrap_model_call(self, request, handler):
        if ((request.state or {}).get("route") or {}).get("mode") == QUICK:
            return await handler(request)
        return await super().awrap_model_call(request, handler)

    def wrap_model_call(self, request, handler):
        if ((request.state or {}).get("route") or {}).get("mode") == QUICK:
            return handler(request)
        return super().wrap_model_call(request, handler)
