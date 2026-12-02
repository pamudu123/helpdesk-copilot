"""Graph state: the AG-UI shared state (CONTRACTS §9) plus private bookkeeping.

- `use_history` is the only key the UI may write.
- `progress`, `sources_status`, `evidence` are output-only (OmitFromInput): the client cannot
  inject evidence into the register through RunAgentInput.state.
- `candidates`, `owner_sub`, `route` and `excluded_causes` are private (never in input or output schemas, never streamed).
- No credential is ever stored in state.
"""
from __future__ import annotations

from typing import Annotated, Any

from deepagents import DeepAgentState
from langchain.agents.middleware.types import OmitFromInput, PrivateStateAttr
from typing_extensions import NotRequired

from .evidence import candidates_reducer, evidence_reducer, progress_reducer, sources_status_reducer

MAX_CAUSES = 12


def merge_causes(left: list[str] | None, right: Any) -> list[str]:
    """Reducer for `excluded_causes`: append-only, case-insensitive dedupe, bounded."""
    out = [str(x) for x in (left or []) if isinstance(x, str)]
    seen = {x.lower() for x in out}
    for x in right if isinstance(right, list) else []:
        if not isinstance(x, str):
            continue
        x = " ".join(x.split())[:80]
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out[-MAX_CAUSES:]


class CaseIntelState(DeepAgentState):
    use_history: NotRequired[bool]
    progress: NotRequired[Annotated[list[dict[str, Any]], OmitFromInput, progress_reducer]]
    sources_status: NotRequired[Annotated[dict[str, str], OmitFromInput, sources_status_reducer]]
    evidence: NotRequired[Annotated[list[dict[str, Any]], OmitFromInput, evidence_reducer]]
    candidates: NotRequired[Annotated[dict[str, Any], PrivateStateAttr, candidates_reducer]]
    owner_sub: NotRequired[Annotated[str, PrivateStateAttr]]
    # quick/deep routing for the current turn (router.py); private, never streamed
    route: NotRequired[Annotated[dict[str, Any], PrivateStateAttr]]
    # causes the user ruled out in this thread ("not PORT-4821, what else?"); exclusions.py; private
    excluded_causes: NotRequired[Annotated[list[str], PrivateStateAttr, merge_causes]]


# Keys streamed to the UI in STATE_SNAPSHOT events.
UI_STATE_KEYS = ("use_history", "progress", "sources_status", "evidence", "todos")
