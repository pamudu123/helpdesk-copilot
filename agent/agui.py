"""AG-UI adapter: CopilotKit's LangGraphAGUIAgent with three changes.

1. STATE_SNAPSHOT carries only the contract keys (use_history, progress, sources_status,
   evidence) — never virtual files, private bookkeeping or CopilotKit internals.
2. Snapshots are built from correctly reduced state. The base adapter merges raw node outputs
   with dict.update, which would replace the evidence list with a partial update. Here,
   progress and source status are reduced with the graph's own reducers as node outputs stream
   by (so the UI sees progress while tools run), and the evidence register is always taken from
   the checkpoint (so the numbers the UI shows are exactly the numbers the model cites).
3. The model's token-by-token stream of a `show_answer` call is not forwarded. The call reaches
   the UI only after the citation check rewrote it: CopilotKit's intercepted-tool-call path emits
   TOOL_CALL_START/ARGS/END from the checked message at the end of the model step.
"""
from __future__ import annotations

import copy
from typing import Any

from ag_ui.core import EventType, StateSnapshotEvent
from copilotkit import LangGraphAGUIAgent
from langgraph.types import Command

from .evidence import progress_reducer, sources_status_reducer

# Frontend tools are emitted once, from the checked message (CopilotKit intercept path).
HELD_TOOLS = {"show_answer", "ask_scope", "render_ui"}
_TOOL_EVENTS = {EventType.TOOL_CALL_START, EventType.TOOL_CALL_ARGS, EventType.TOOL_CALL_END}
_REDUCED = {"progress": progress_reducer, "sources_status": sources_status_reducer}


def _raw_kind(raw: Any) -> str | None:
    if isinstance(raw, dict):
        return raw.get("event")
    return getattr(raw, "event", None)


def _updates(output: Any) -> list[dict[str, Any]]:
    if isinstance(output, dict):
        return [output]
    if isinstance(output, Command) and isinstance(output.update, dict):
        return [output.update]
    if isinstance(output, (list, tuple)):
        out: list[dict[str, Any]] = []
        for o in output:
            out.extend(_updates(o))
        return out
    return []


class CaseIntelAGUIAgent(LangGraphAGUIAgent):
    def __init__(self, **kwargs: Any):
        kwargs.setdefault("emit_raw_events", False)
        kwargs.setdefault("subagent_visibility", "hidden")
        super().__init__(**kwargs)
        self._held_ids: set[str] = set()
        self._ui: dict[str, Any] = {}
        self._thread_config: dict[str, Any] | None = None

    # -- state ------------------------------------------------------------------------------
    async def prepare_stream(self, input: Any, agent_state: Any, config: Any):
        values = dict(getattr(agent_state, "values", None) or {})
        client_state = input.state if isinstance(getattr(input, "state", None), dict) else {}
        self._ui = {k: copy.deepcopy(values[k]) for k in ("progress", "sources_status", "evidence") if k in values}
        use_history = client_state.get("use_history", values.get("use_history"))
        if use_history is not None:
            self._ui["use_history"] = bool(use_history)
        self._thread_config = {"configurable": {"thread_id": input.thread_id}}
        return await super().prepare_stream(input=input, agent_state=agent_state, config=config)

    def get_state_snapshot(self, state: Any) -> Any:
        return copy.deepcopy(self._ui)

    async def _refresh_evidence(self, keys: tuple[str, ...] = ("evidence",)) -> None:
        if self._thread_config is None:
            return
        try:
            snap = await self.graph.aget_state(self._thread_config)
        except Exception:  # noqa: BLE001 - a stale register is better than a failed run
            return
        values = getattr(snap, "values", None) or {}
        for k in keys:
            if k in values and values[k] is not None:
                self._ui[k] = copy.deepcopy(values[k])

    async def _handle_single_event(self, event: Any, state: Any):
        async for out in super()._handle_single_event(event, state):
            yield out
        if event.get("event") != "on_chain_end":
            return
        meta = event.get("metadata") or {}
        output = (event.get("data") or {}).get("output")
        before = copy.deepcopy(self._ui)
        if not event.get("parent_ids"):  # the root graph finished: take the final reduced state
            # The root output can carry unreduced channel values (e.g. a reset marker), which
            # made the UI fall back to "not used" / "Idle" at the end of a run. The checkpoint
            # holds the reduced values, so read all three keys from there.
            await self._refresh_evidence(("progress", "sources_status", "evidence"))
        else:
            for upd in _updates(output):
                for key, reducer in _REDUCED.items():
                    if key in upd:
                        self._ui[key] = reducer(self._ui.get(key), upd[key])
            is_root_node = event.get("name") == meta.get("langgraph_node") and "|" not in str(meta.get("checkpoint_ns") or "")
            if is_root_node:
                await self._refresh_evidence()
        if self._ui != before:
            yield self._dispatch_event(StateSnapshotEvent(type=EventType.STATE_SNAPSHOT, snapshot=copy.deepcopy(self._ui)))

    # -- held show_answer stream -------------------------------------------------------------
    def _dispatch_event(self, event: Any) -> Any:
        if getattr(event, "type", None) in _TOOL_EVENTS:
            kind = _raw_kind(getattr(event, "raw_event", None))
            tid = getattr(event, "tool_call_id", None)
            if (kind in ("on_chat_model_stream", "on_chat_model_end")
                    and event.type == EventType.TOOL_CALL_START
                    and getattr(event, "tool_call_name", None) in HELD_TOOLS):
                self._held_ids.add(tid)
                streamed = (self.active_run or {}).get("streamed_tool_call_ids")
                if isinstance(streamed, set):
                    streamed.discard(self._streamed_call_key(tid))
                    streamed.discard(tid)
                return None
            if tid in self._held_ids and kind in ("on_chat_model_stream", "on_chat_model_end"):
                return None
        return super()._dispatch_event(event)
