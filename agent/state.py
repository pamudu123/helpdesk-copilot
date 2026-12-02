"""Graph state: the AG-UI shared state (CONTRACTS §9) plus private bookkeeping.

- `use_history` is the only key the UI may write.
- `progress`, `sources_status`, `evidence` are output-only (OmitFromInput): the client cannot
  inject evidence into the register through RunAgentInput.state.
- `candidates`, `owner_sub` and `route` are private (never in input or output schemas, never streamed).
- No credential is ever stored in state.
"""
from __future__ import annotations

from typing import Annotated, Any

from deepagents import DeepAgentState
from langchain.agents.middleware.types import OmitFromInput, PrivateStateAttr
from typing_extensions import NotRequired

from .evidence import candidates_reducer, evidence_reducer, progress_reducer, sources_status_reducer


class CaseIntelState(DeepAgentState):
    use_history: NotRequired[bool]
    progress: NotRequired[Annotated[list[dict[str, Any]], OmitFromInput, progress_reducer]]
    sources_status: NotRequired[Annotated[dict[str, str], OmitFromInput, sources_status_reducer]]
    evidence: NotRequired[Annotated[list[dict[str, Any]], OmitFromInput, evidence_reducer]]
    candidates: NotRequired[Annotated[dict[str, Any], PrivateStateAttr, candidates_reducer]]
    owner_sub: NotRequired[Annotated[str, PrivateStateAttr]]
    # quick/deep routing for the current turn (router.py); private, never streamed
    route: NotRequired[Annotated[dict[str, Any], PrivateStateAttr]]


# Keys streamed to the UI in STATE_SNAPSHOT events.
UI_STATE_KEYS = ("use_history", "progress", "sources_status", "evidence", "todos")
