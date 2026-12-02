"""AG-UI adapter: CopilotKit's LangGraphAGUIAgent with three changes.

1. STATE_SNAPSHOT carries only the contract keys (use_history, progress, sources_status,
   evidence) — never virtual files, private bookkeeping or CopilotKit internals.
2. Snapshots are built from correctly reduced state. The base adapter merges raw node outputs
   with dict.update, which would replace the evidence list with a partial update. Here,
   progress and source status are reduced with the graph's own reducers as node outputs stream
   by (so the UI sees progress while tools run), and the evidence register is always taken from
   the checkpoint (so the numbers the UI shows are exactly the numbers the model cites).
3. The model's token-by-token stream of a `show_answer` / `ask_scope` call is not forwarded. The
   call reaches the UI only after the citation check rewrote it: CopilotKit's intercepted-tool-call
   path emits TOOL_CALL_START/ARGS/END from the checked message at the end of the model step.
4. A `render_ui` call is streamed progressively but never unchecked: the model's argument stream
   is parsed as it arrives (a2ui.RenderStream), each component is checked against the evidence
   register as soon as it is complete, and only checked operations are forwarded as
   TOOL_CALL_ARGS (the CopilotKit runtime renders each complete operation at once). `Gaps` and
   removed-citation lines come last. The forwarded arguments equal check_render_ui() of the whole
   call, which CaseIntelMiddleware writes to the checkpointed message (verified at run end).
"""
from __future__ import annotations

import copy
import logging
from typing import Any

from ag_ui.core import EventType, StateSnapshotEvent, ToolCallArgsEvent, ToolCallEndEvent
from copilotkit import LangGraphAGUIAgent
from langgraph.types import Command

from .a2ui import RenderStream
from .context import current_stats
from .evidence import progress_reducer, sources_status_reducer

log = logging.getLogger("agent.agui")

# Frontend tools emitted once, from the checked message (CopilotKit intercept path).
HELD_TOOLS = {"show_answer", "ask_scope"}
# Frontend tools forwarded progressively, one checked operation at a time.
STREAMED_TOOLS = {"render_ui"}
_TOOL_EVENTS = {EventType.TOOL_CALL_START, EventType.TOOL_CALL_ARGS, EventType.TOOL_CALL_END}
_REDUCED = {"progress": progress_reducer, "sources_status": sources_status_reducer}


def _raw_kind(raw: Any) -> str | None:
    if isinstance(raw, dict):
        return raw.get("event")
    return getattr(raw, "event", None)


class _LiveRender:
    """One render_ui call being streamed: the model's START event, raw argument chunks not yet
    checked, and the checker (created with the evidence register of this model call)."""

    def __init__(self, start_event: Any):
        self.start_event = start_event
        self.chunks: list[str] = []
        self.ended = False
        self.done = False
        self.stream: RenderStream | None = None


def _first_args(raw: Any) -> str:
    """Argument text carried by the stream chunk that opened a tool call."""
    if not isinstance(raw, dict) or raw.get("event") != "on_chat_model_stream":
        return ""
    chunk = (raw.get("data") or {}).get("chunk")
    tccs = chunk.get("tool_call_chunks") if isinstance(chunk, dict) else getattr(chunk, "tool_call_chunks", None)
    first = (tccs or [None])[0]
    args = first.get("args") if isinstance(first, dict) else None
    return args if isinstance(args, str) else ""


def _shows_component(ops: list[dict[str, Any]]) -> bool:
    """True once an operation carries a visible component (not just the surface or its root)."""
    for op in ops:
        body = op.get("updateComponents") or op.get("createSurface") or {}
        if any(isinstance(c, dict) and c.get("id") != "root" for c in body.get("components") or []):
            return True
    return False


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
        self._renders: dict[str, _LiveRender] = {}
        self._model_evidence: list[dict[str, Any]] | None = None
        self._model_excluded: list[str] = []  # causes the user ruled out (the check uses them too)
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
        self._renders = {}
        self._model_evidence = None
        self._model_excluded = []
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
        kind = event.get("event")
        if kind == "on_chat_model_start" and self._is_root_event(event):
            # The register this model call sees (the citation check after it uses the same one).
            self._model_evidence, self._model_excluded = await self._checkpoint_check_inputs()
        async for out in super()._handle_single_event(event, state):
            yield out
            async for extra in self._drain_renders():
                yield extra
        async for extra in self._drain_renders():
            yield extra
        if kind != "on_chain_end":
            return
        meta = event.get("metadata") or {}
        output = (event.get("data") or {}).get("output")
        before = copy.deepcopy(self._ui)
        if not event.get("parent_ids"):  # the root graph finished: take the final reduced state
            # The root output can carry unreduced channel values (e.g. a reset marker), which
            # made the UI fall back to "not used" / "Idle" at the end of a run. The checkpoint
            # holds the reduced values, so read all three keys from there.
            await self._refresh_evidence(("progress", "sources_status", "evidence"))
            async for extra in self._drain_renders(force=True):
                yield extra
            await self._verify_renders()
        else:
            for upd in _updates(output):
                for key, reducer in _REDUCED.items():
                    if key in upd:
                        self._ui[key] = reducer(self._ui.get(key), upd[key])
            is_root_node = event.get("name") == meta.get("langgraph_node") and self._is_root_event(event)
            if is_root_node:
                await self._refresh_evidence()
        if self._ui != before:
            yield self._dispatch_event(StateSnapshotEvent(type=EventType.STATE_SNAPSHOT, snapshot=copy.deepcopy(self._ui)))

    @staticmethod
    def _is_root_event(event: Any) -> bool:
        meta = event.get("metadata") or {}
        return "|" not in str(meta.get("checkpoint_ns") or meta.get("langgraph_checkpoint_ns") or "")

    async def _checkpoint_check_inputs(self) -> tuple[list[dict[str, Any]] | None, list[str]]:
        """(evidence register, ruled-out causes) from the checkpoint: the inputs of the citation check."""
        if self._thread_config is None:
            return None, []
        try:
            snap = await self.graph.aget_state(self._thread_config)
        except Exception:  # noqa: BLE001
            return None, []
        values = getattr(snap, "values", None) or {}
        return copy.deepcopy(values.get("evidence") or []), [str(x) for x in (values.get("excluded_causes") or [])]

    async def _checkpoint_evidence(self) -> list[dict[str, Any]] | None:
        if self._thread_config is None:
            return None
        try:
            snap = await self.graph.aget_state(self._thread_config)
        except Exception:  # noqa: BLE001
            return None
        return copy.deepcopy((getattr(snap, "values", None) or {}).get("evidence") or [])

    # -- progressive render_ui ---------------------------------------------------------------
    async def _drain_renders(self, force: bool = False):
        """Forward the checked part of every render_ui call in progress: START once, then ARGS
        carrying whole checked operations only, END when the model closed the call."""
        for tid, live in self._renders.items():
            if live.done or (not live.chunks and not live.ended and not force):
                continue
            if live.stream is None:
                evidence, excluded = self._model_evidence, self._model_excluded
                if evidence is None:
                    evidence, excluded = await self._checkpoint_check_inputs()
                live.stream = RenderStream(evidence or [], excluded)
                yield super()._dispatch_event(live.start_event)
            text, live.chunks = "".join(live.chunks), []
            out = live.stream.push(text) if text else ""
            if live.ended or force:
                rest, _, _ = live.stream.finish()
                out += rest
                live.done = True
            if out:
                stats = current_stats()
                if stats is not None and stats.first_answer_ms is None and _shows_component(live.stream.ops):
                    stats.first_answer_ms = stats.elapsed_ms()
                yield super()._dispatch_event(ToolCallArgsEvent(type=EventType.TOOL_CALL_ARGS, tool_call_id=tid, delta=out))
            if live.done:
                yield super()._dispatch_event(ToolCallEndEvent(type=EventType.TOOL_CALL_END, tool_call_id=tid))

    async def _verify_renders(self) -> None:
        """The streamed arguments must equal the checked arguments in the checkpoint."""
        if not self._renders or self._thread_config is None:
            return
        try:
            snap = await self.graph.aget_state(self._thread_config)
        except Exception:  # noqa: BLE001
            return
        stored = {}
        for m in (getattr(snap, "values", None) or {}).get("messages") or []:
            for call in getattr(m, "tool_calls", None) or []:
                stored[call.get("id")] = call.get("args")
        for tid, live in self._renders.items():
            if live.stream is None or tid not in stored:
                continue
            if stored[tid] != {"target": "chat", "operations": live.stream.ops}:
                log.warning("render_ui %s: streamed operations differ from the checkpointed call", tid)

    # -- held show_answer stream / streamed render_ui ------------------------------------------
    def _dispatch_event(self, event: Any) -> Any:
        if getattr(event, "type", None) in _TOOL_EVENTS:
            kind = _raw_kind(getattr(event, "raw_event", None))
            tid = getattr(event, "tool_call_id", None)
            from_model = kind in ("on_chat_model_stream", "on_chat_model_end")
            if (from_model and event.type == EventType.TOOL_CALL_START
                    and getattr(event, "tool_call_name", None) in STREAMED_TOOLS):
                live = self._renders[tid] = _LiveRender(event)
                # The chunk that starts a tool call can already carry the first argument text;
                # the base adapter emits no ARGS for it.
                first = _first_args(getattr(event, "raw_event", None))
                if first:
                    live.chunks.append(first)
                # Streamed from here: CopilotKit's intercept path must not emit it a second time.
                streamed = (self.active_run or {}).get("streamed_tool_call_ids")
                if isinstance(streamed, set):
                    streamed.add(tid)
                    streamed.add(self._streamed_call_key(tid))
                return None
            if from_model and tid in self._renders:
                live = self._renders[tid]
                if event.type == EventType.TOOL_CALL_ARGS:
                    live.chunks.append(getattr(event, "delta", "") or "")
                elif event.type == EventType.TOOL_CALL_END:
                    live.ended = True
                return None
            if (from_model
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
