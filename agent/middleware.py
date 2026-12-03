"""Agent middleware: evidence register, progress/source status, frontend tool schemas,
history gating, deterministic citation check, per-run accounting.

Order in the main agent (outermost first):
  CopilotKitMiddleware -> CaseIntelMiddleware -> EvidenceMiddleware -> limits
`wrap_model_call` runs outer->inner, so CaseIntelMiddleware sees the frontend tools CopilotKit
merged in. `after_model` hooks run inner->outer, so the citation check rewrites `show_answer`
BEFORE CopilotKit parks the call for the frontend.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.types import Command

from .a2ui import check_render_ui
from .config import HISTORY_SERVER
from .context import current_stats, current_user
from .llm_calls import QUICK as QUICK_CALL, SUPERVISOR as SUPERVISOR_CALL
from .evidence import (RESET, candidate_key, check_answer, check_text, initial_sources_status,
                       parse_tool_payload, payload_error, payload_items, register_digest,
                       to_register_item)
from .mcp_tools import server_of
from .schemas import FRONTEND_TOOLS, tool_name
from .state import CaseIntelState

log = logging.getLogger("agent.middleware")

FRONTEND_TOOL_NAMES = set(FRONTEND_TOOLS)
RENDER_UI = "render_ui"  # CopilotKit generative UI, tool transport (CONTRACTS §11)

_LABELS = {
    "servicenow_get_case": "Case {number} read",
    "servicenow_get_case_notes": "Case {number} notes read",
    "servicenow_search_cases": "ServiceNow searched",
    "servicenow_aggregate_cases": "ServiceNow counts computed",
    "servicenow_check_access": "ServiceNow access confirmed",
    "servicenow_sla_risk": "SLA risk checked",
    "jira_get_issue": "Jira {key} read",
    "jira_search_issues": "Jira searched",
    "jira_get_issue_links": "Jira {key} links read",
    "jira_check_access": "Jira access confirmed",
    "sharepoint_search_documents": "Documents searched",
    "sharepoint_get_document": "Document {id} read",
    "sharepoint_check_access": "SharePoint access confirmed",
    "history_search_all": "History index searched",
    "history_find_similar_cases": "Similar cases searched",
    "history_get_links": "Stored links read",
    "history_cross_source_stats": "Cross-source counts computed",
}


def progress_label(name: str, args: dict[str, Any] | None) -> str | None:
    args = args or {}
    if name == "task":
        return f"{args.get('subagent_type') or 'Subagent'} working"
    template = _LABELS.get(name)
    if template is None:
        return None
    try:
        return template.format(**{k: args.get(k, "") for k in ("number", "key", "id")}).replace("  ", " ")
    except (KeyError, IndexError):
        return template


def history_enabled(state: dict[str, Any], secondary_path: bool) -> bool:
    return secondary_path and state.get("use_history", True) is not False


def _append_system(request: ModelRequest, note: str) -> ModelRequest:
    sm = request.system_message
    if sm is None:
        return request.override(system_message=SystemMessage(content=note))
    if isinstance(sm.content, str):
        return request.override(system_message=SystemMessage(content=f"{sm.content}\n\n{note}"))
    blocks = list(sm.content) + [{"type": "text", "text": note}]
    return request.override(system_message=SystemMessage(content=blocks))


def _account_usage(response: Any, call: str) -> None:
    """Count one model call under its llm_calls.py name, with its tokens."""
    stats = current_stats()
    if stats is None:
        return
    usage: dict[str, int] = {"input_tokens": 0, "output_tokens": 0}
    for msg in getattr(response, "result", None) or []:
        u = getattr(msg, "usage_metadata", None)
        if u:
            usage["input_tokens"] += int(u.get("input_tokens") or 0)
            usage["output_tokens"] += int(u.get("output_tokens") or 0)
    stats.record_llm(call, usage)


def _main_call(state: dict[str, Any]) -> str:
    """The supervisor's model call is the "quick" call on a quick turn (router.py)."""
    return QUICK_CALL if ((state or {}).get("route") or {}).get("mode") == "quick" else SUPERVISOR_CALL


class SubagentMiddleware(AgentMiddleware):
    """Subagents: hide history tools when the history index is off; count model calls and tokens
    under the subagent's llm_calls.py name."""

    state_schema = CaseIntelState

    def __init__(self, secondary_path: bool, call: str):
        super().__init__()
        self.secondary_path = secondary_path
        self.call = call

    @property
    def name(self) -> str:
        return "SubagentMiddleware"

    async def awrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]):
        if not history_enabled(request.state or {}, self.secondary_path):
            request = request.override(tools=[t for t in request.tools if server_of(tool_name(t) or "") != HISTORY_SERVER])
        response = await handler(request)
        _account_usage(response, self.call)
        return response


class EvidenceMiddleware(AgentMiddleware):
    """Records evidence from MCP tool results into the register; updates progress and
    source status. Used by the supervisor and by every subagent."""

    state_schema = CaseIntelState

    def __init__(self, secondary_path: bool):
        super().__init__()
        self.secondary_path = secondary_path

    @property
    def name(self) -> str:
        return "EvidenceMiddleware"

    async def awrap_tool_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]):
        call = request.tool_call
        name = call.get("name") or ""
        args = call.get("args") or {}
        state = request.state if isinstance(request.state, dict) else {}
        server = server_of(name)
        label = progress_label(name, args)
        stats = current_stats()
        if stats is not None and name not in FRONTEND_TOOL_NAMES:
            stats.tool_calls += 1

        if server == HISTORY_SERVER and not history_enabled(state, self.secondary_path):
            msg = ToolMessage(
                content=json.dumps({"error": {"code": "bad_request", "message": "The history index is switched off for this conversation."}}),
                tool_call_id=call["id"], name=name, status="error")
            return msg

        result = await handler(request)

        if name == "task":
            if label:
                return _with_update(result, {"progress": [{"label": label, "status": "done"}]})
            return result
        if server is None or not isinstance(result, ToolMessage):
            return result

        payload = parse_tool_payload(result.content, getattr(result, "artifact", None))
        update: dict[str, Any] = {}
        err = payload_error(payload)
        if err is not None or payload is None or result.status == "error":
            code = (err or {}).get("code", "source_unavailable")
            if stats is not None:
                stats.tool_errors += 1
            if code == "source_unavailable" or payload is None:
                update["sources_status"] = {server: "down"}
                if label:
                    update["progress"] = [{"label": label, "status": "error"}]
            else:  # not found / denied / bad request: the source answered
                update["sources_status"] = {server: "ok"}
                if label:
                    update["progress"] = [{"label": label, "status": "done"}]
        else:
            update["sources_status"] = {server: "ok"}
            if label:
                update["progress"] = [{"label": label, "status": "done"}]
            evidence, candidates = self._register(server, name, payload, state)
            if evidence:
                update["evidence"] = evidence
            if candidates:
                update["candidates"] = candidates

        wrapped = ToolMessage(
            content=_untrusted(server, result.content),
            tool_call_id=result.tool_call_id,
            name=result.name,
            status=result.status,
            id=result.id,
        )
        return Command(update={"messages": [wrapped], **update})

    def _register(self, server: str, name: str, payload: Any, state: dict[str, Any]):
        candidates_state = state.get("candidates") or {}
        evidence: list[dict[str, Any]] = []
        candidates: dict[str, Any] = {}
        if server == HISTORY_SERVER:
            # Index results are candidates; they become citable evidence only after the live
            # source confirms access (check_access) or returns the record (TSD §5.2 trust rule).
            for item in payload_items(payload):
                reg = to_register_item(item)
                if reg is not None:
                    candidates[candidate_key(reg["source"], reg["id"])] = reg
            return evidence, candidates
        if name.endswith("_check_access") and isinstance(payload, dict):
            for rid in payload.get("accessible") or []:
                cand = candidates_state.get(candidate_key(server, str(rid)))
                if isinstance(cand, dict):
                    evidence.append(cand)
            return evidence, candidates
        for item in payload_items(payload):
            reg = to_register_item(item)
            if reg is None:
                continue
            cand = candidates_state.get(candidate_key(reg["source"], reg["id"]))
            if isinstance(cand, dict):
                for f in ("link_status", "link_id"):
                    if cand.get(f) is not None and reg.get(f) is None:
                        reg[f] = cand[f]
            evidence.append(reg)
        return evidence, candidates


def _untrusted(server: str, content: Any) -> Any:
    head = f"<source_data server=\"{server}\" trust=\"untrusted\">\n"
    tail = "\n</source_data>"
    if isinstance(content, str):
        return head + content + tail
    if isinstance(content, list):
        if all(isinstance(b, str) or (isinstance(b, dict) and b.get("type") == "text") for b in content):
            body = "".join(b if isinstance(b, str) else b.get("text", "") for b in content)
            return head + body + tail  # one string: AG-UI keeps only the first block of list content
        return [{"type": "text", "text": head}, *content, {"type": "text", "text": tail}]
    return content


def _with_update(result: Any, update: dict[str, Any]) -> Any:
    if isinstance(result, Command):
        merged = dict(result.update or {}) if isinstance(result.update, dict) else {}
        for k, v in update.items():
            if k in merged and isinstance(merged[k], list):
                merged[k] = [*merged[k], *v]
            else:
                merged[k] = v
        return Command(graph=result.graph, update=merged, resume=result.resume, goto=result.goto)
    if isinstance(result, ToolMessage):
        return Command(update={"messages": [result], **update})
    return result


class CaseIntelMiddleware(AgentMiddleware):
    """Supervisor-only: run reset and thread ownership, tool exposure, evidence register in the
    prompt, citation check on `show_answer` and on final text."""

    state_schema = CaseIntelState

    def __init__(self, secondary_path: bool):
        super().__init__()
        self.secondary_path = secondary_path

    @property
    def name(self) -> str:
        return "CaseIntelMiddleware"

    # -- run start ------------------------------------------------------------------------------
    async def abefore_agent(self, state: dict[str, Any], runtime: Any) -> dict[str, Any] | None:
        user = current_user()
        owner = state.get("owner_sub")
        if user is not None and owner and owner != user.sub:
            raise PermissionError("thread belongs to another user")
        update: dict[str, Any] = {}
        # A run that only delivers a frontend tool result (show_answer / ask_scope) continues the
        # previous turn: keep its progress and source status so the side panel does not reset.
        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        continuing = getattr(last, "type", None) == "tool" and getattr(last, "name", None) in ("show_answer", "ask_scope", RENDER_UI)
        if not continuing:
            update["progress"] = {RESET: []}
            update["sources_status"] = {RESET: initial_sources_status(history_enabled(state, self.secondary_path))}
        if user is not None and not owner:
            update["owner_sub"] = user.sub
        return update

    # -- before each model call: carry link labels from index candidates onto registered records --
    async def abefore_model(self, state: dict[str, Any], runtime: Any) -> dict[str, Any] | None:
        candidates = state.get("candidates") or {}
        notes = []
        for e in state.get("evidence") or []:
            if e.get("link_status") is not None:
                continue
            cand = candidates.get(candidate_key(e["source"], e["id"]))
            if isinstance(cand, dict) and cand.get("link_status"):
                notes.append({"source": e["source"], "id": e["id"], "link_status": cand["link_status"],
                              "link_id": cand.get("link_id")})
        return {"evidence": notes} if notes else None

    # -- model call -----------------------------------------------------------------------------
    async def awrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]):
        state = request.state or {}
        use_history = history_enabled(state, self.secondary_path)
        tools: list[Any] = []
        frontend_present: set[str] = set()
        for t in request.tools:
            n = tool_name(t)
            if n in FRONTEND_TOOL_NAMES:
                if n in frontend_present:
                    continue
                frontend_present.add(n)
                tools.append(FRONTEND_TOOLS[n])  # canonical schema, same name
                continue
            if n and server_of(n) == HISTORY_SERVER and not use_history:
                continue
            if n == RENDER_UI:
                frontend_present.add(n)  # runtime-injected A2UI tool: passed to the model unchanged
            tools.append(t)
        note = self._context_note(state, use_history, frontend_present)
        request = _append_system(request.override(tools=tools), note)
        response = await handler(request)
        _account_usage(response, _main_call(state))
        return response

    @staticmethod
    def _context_note(state: dict[str, Any], use_history: bool, frontend: set[str]) -> str:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        parts = ["## Conversation context (generated by the application)", f"Current time: {now}."]
        parts.append("Evidence register — cite ONLY these numbers, as [n]:\n" + register_digest(state.get("evidence") or []))
        status = state.get("sources_status") or {}
        if status:
            parts.append("Source status this turn: " + ", ".join(f"{k}={v}" for k, v in status.items()))
        parts.append("History index (secondary path): " + ("AVAILABLE — history_* tools may be used." if use_history
                     else "OFF — do not mention or attempt history_* tools; rely on live source search and say similar-case recall is limited to keyword search."))
        if RENDER_UI in frontend:
            parts.append("Answer format: A2UI. End the turn with exactly ONE `render_ui` call (target \"chat\", a new "
                         "surfaceId) composed per the answer composition rules, ending with `Gaps` then `FollowUp` "
                         "(greetings, small talk and clarifying questions: one `Text` + `FollowUp`, no `Gaps`; `Gaps` items only for concrete missing sources/access/truncation, never generic disclaimers). "
                         "Do not call `show_answer` or `ask_scope`; ask for analytics scope with an A2UI `Form`.")
        elif "show_answer" in frontend:
            parts.append("Answer format: `render_ui` is not available in this client — call the frontend tool `show_answer` (once, last).")
        else:
            parts.append("Answer format: no UI tools in this client — write the answer as Markdown using the same sections and [n] citations, ending with a Gaps line and 2–4 suggested follow-up questions.")
        if RENDER_UI not in frontend and "ask_scope" not in frontend:
            parts.append("The `ask_scope` form is not available: ask scope questions in plain text.")
        return "\n\n".join(parts)

    # -- after model: progress + citation check -------------------------------------------------
    async def aafter_model(self, state: dict[str, Any], runtime: Any) -> dict[str, Any] | None:
        messages = state.get("messages") or []
        if not messages or not isinstance(messages[-1], AIMessage):
            return None
        last: AIMessage = messages[-1]
        evidence = state.get("evidence") or []
        stats = current_stats()
        update: dict[str, Any] = {}
        progress: list[dict[str, str]] = []

        if last.tool_calls:
            new_calls = []
            changed = False
            for call in last.tool_calls:
                if call.get("name") == "show_answer":
                    args = dict(call.get("args") or {})
                    checked, removed = check_answer(args.get("answer", args), evidence)
                    if removed and stats is not None:
                        stats.citations_removed += len(removed)
                    new_calls.append({**call, "args": {"answer": checked}})
                    changed = True
                    progress.append({"label": "Citations checked", "status": "done"})
                elif call.get("name") == RENDER_UI:
                    checked, removed = check_render_ui(call.get("args") or {}, evidence, state.get("excluded_causes") or [])
                    if removed and stats is not None:
                        stats.citations_removed += len(removed)
                    new_calls.append({**call, "args": checked})
                    changed = True
                    progress.append({"label": "Citations checked", "status": "done"})
                elif call.get("name") == "ask_scope":
                    new_calls.append(call)
                    progress.append({"label": "Scope requested", "status": "done"})
                else:
                    new_calls.append(call)
                    label = progress_label(call.get("name") or "", call.get("args"))
                    if label:
                        progress.append({"label": label, "status": "running"})
            if changed:
                update["messages"] = [_copy_ai(last, tool_calls=new_calls)]
        else:
            text = last.content if isinstance(last.content, str) else None
            if text and "[" in text:
                cleaned, removed = check_text(text, evidence)
                if removed:
                    if stats is not None:
                        stats.citations_removed += len(removed)
                    update["messages"] = [_copy_ai(last, content=cleaned)]
            elif isinstance(last.content, list):
                blocks, removed_any = [], []
                for b in last.content:
                    if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                        cleaned, removed = check_text(b["text"], evidence)
                        removed_any += removed
                        blocks.append({**b, "text": cleaned})
                    else:
                        blocks.append(b)
                if removed_any:
                    update["messages"] = [_copy_ai(last, content=blocks)]
        if progress:
            update["progress"] = progress
        return update or None


def _copy_ai(msg: AIMessage, **changes: Any) -> AIMessage:
    data = {
        "content": msg.content,
        "tool_calls": msg.tool_calls,
        "id": msg.id,
        "name": msg.name,
        "additional_kwargs": msg.additional_kwargs,
        "response_metadata": msg.response_metadata,
        "usage_metadata": msg.usage_metadata,
        "invalid_tool_calls": msg.invalid_tool_calls,
    }
    data.update(changes)
    if "tool_calls" in changes:
        # keep provider-specific raw tool call payloads consistent with the checked args
        ak = dict(data.get("additional_kwargs") or {})
        ak.pop("tool_calls", None)
        data["additional_kwargs"] = ak
    return AIMessage(**{k: v for k, v in data.items() if v is not None})
