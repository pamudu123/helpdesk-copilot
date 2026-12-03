"""Every LLM call the agent makes, with its model and reasoning effort: the one place to look.

| Call          | Where                                        | Model             | Reasoning |
|---------------|----------------------------------------------|-------------------|-----------|
| supervisor    | graph.py create_deep_agent (deep path)       | openai:gpt-6-luna | high      |
| router        | router.py RouterMiddleware._classify         | openai:gpt-6-luna | low       |
| quick         | router.py RouterMiddleware.awrap_model_call  | openai:gpt-6-luna | medium    |
| researcher    | graph.py subagent "researcher"               | openai:gpt-6-luna | medium    |
| data-analyst  | graph.py subagent "data-analyst"             | openai:gpt-6-luna | medium    |
| embeddings    | sources/embedding.py, indexer/common.py      | EMBED_MODEL       | n/a       |

Overrides (environment or repo-root `.env`):
- `MODEL`: the model for every chat call (default `openai:gpt-6-luna`).
- `MODEL_<CALL>`: the model for one call, e.g. `MODEL_SUPERVISOR`, `MODEL_DATA_ANALYST`.
- `REASONING_EFFORT_<CALL>`: `none`, `minimal`, `low`, `medium`, `high` or `xhigh`;
  `default` sends no effort (the model's own default).

See them live: `GET /health` (field `llm`), `GET /llm-calls`, or
`uv run --project agent python -m agent.llm_calls`. Each run's log row (`detail.llm_calls`)
lists the calls that run made, with model, effort and tokens.

`gpt-6.1-terra` is not used for now.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass

DEFAULT_MODEL = "openai:gpt-6-luna"
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")

SUPERVISOR = "supervisor"
ROUTER = "router"
QUICK = "quick"
RESEARCHER = "researcher"
DATA_ANALYST = "data-analyst"


@dataclass(frozen=True)
class LLMCall:
    name: str
    purpose: str
    where: str
    model: str
    reasoning_effort: str | None  # None: the model's default

    def as_dict(self) -> dict:
        return asdict(self)


# name, purpose, where, default reasoning effort
_CALLS: tuple[tuple[str, str, str, str], ...] = (
    (SUPERVISOR, "Deep investigation: plans, delegates to subagents, writes the answer",
     "agent/graph.py create_deep_agent", "high"),
    (ROUTER, "Classifies an ambiguous turn as QUICK or DEEP",
     "agent/router.py RouterMiddleware._classify", "low"),
    (QUICK, "Quick path: follow-ups, named-record lookups, exact counts",
     "agent/router.py RouterMiddleware.awrap_model_call", "medium"),
    (RESEARCHER, "Subagent: one focused question across ServiceNow, Jira, SharePoint",
     "agent/graph.py subagent 'researcher'", "medium"),
    (DATA_ANALYST, "Subagent: exact counts and rates with aggregation tools",
     "agent/graph.py subagent 'data-analyst'", "medium"),
)
CALL_NAMES = tuple(c[0] for c in _CALLS)


def _env_key(name: str) -> str:
    return name.upper().replace("-", "_")


def _effort(raw: str | None, default: str) -> str | None:
    value = (raw or "").strip().lower() or default
    if value in ("default", "off", "unset"):
        return None
    if value not in EFFORTS:
        raise ValueError(f"reasoning effort must be one of {', '.join(EFFORTS)} or 'default', got {value!r}")
    return value


def load_llm_calls() -> dict[str, LLMCall]:
    """The chat calls with their model and effort, read from the environment."""
    base = os.environ.get("MODEL") or DEFAULT_MODEL
    out: dict[str, LLMCall] = {}
    for name, purpose, where, effort in _CALLS:
        key = _env_key(name)
        out[name] = LLMCall(
            name=name,
            purpose=purpose,
            where=where,
            model=os.environ.get(f"MODEL_{key}") or base,
            reasoning_effort=_effort(os.environ.get(f"REASONING_EFFORT_{key}"), effort),
        )
    return out


def embeddings_call() -> dict:
    return {"name": "embeddings", "purpose": "Vector search (history index and source search)",
            "where": "sources/src/sources/embedding.py, indexer/src/indexer/common.py",
            "model": os.environ.get("EMBED_MODEL") or "text-embedding-3-small", "reasoning_effort": None}


def describe(calls: dict[str, LLMCall]) -> list[dict]:
    return [c.as_dict() for c in calls.values()] + [embeddings_call()]


def main() -> None:
    from .config import load_env

    load_env()
    rows = describe(load_llm_calls())
    w = max(len(r["name"]) for r in rows)
    m = max(len(r["model"]) for r in rows)
    print(f"{'call':<{w}}  {'model':<{m}}  reasoning  where")
    for r in rows:
        effort = r["reasoning_effort"] or ("n/a" if r["name"] == "embeddings" else "default")
        print(f"{r['name']:<{w}}  {r['model']:<{m}}  {effort:<9}  {r['where']}")


if __name__ == "__main__":
    main()
