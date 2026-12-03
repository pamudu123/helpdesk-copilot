"""Deep Agents graph: supervisor + `researcher` + `data-analyst`, skills, virtual filesystem."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from copilotkit import CopilotKitMiddleware
from deepagents import (FilesystemPermission, GeneralPurposeSubagentProfile, HarnessProfile,
                        create_deep_agent, register_harness_profile)
from deepagents._models import get_model_identifier, get_model_provider
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from .config import SKILLS_DIR, Settings
from .exclusions import ExclusionMiddleware
from .llm_calls import DATA_ANALYST, QUICK, RESEARCHER, ROUTER, SUPERVISOR
from .mcp_tools import server_of
from .middleware import CaseIntelMiddleware, EvidenceMiddleware, SubagentMiddleware
from .prompts import DATA_ANALYST_PROMPT, RESEARCHER_PROMPT, SUPERVISOR_PROMPT
from .router import QuickAwareSkillsMiddleware, RouterMiddleware
from .state import CaseIntelState

AGENT_NAME = "case_intel"
ANALYST_TOOLS = {"servicenow_aggregate_cases", "servicenow_case_trend", "history_cross_source_stats"}

# No general-purpose subagent (only researcher + data-analyst) and no shell `execute` tool.
_PROFILE = HarnessProfile(
    excluded_tools=frozenset({"execute"}),
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
)


def _register_profile(model: BaseChatModel) -> None:
    """Apply the profile to this exact model (deepagents resolves profiles per provider:model)."""
    provider = get_model_provider(model)
    identifier = get_model_identifier(model)
    keys = []
    if provider and identifier:
        keys.append(f"{provider}:{identifier}")
    if identifier and ":" in identifier:
        keys.append(identifier)
    if not keys and provider:
        keys.append(provider)
    for key in keys:
        register_harness_profile(key, _PROFILE)


def make_backend() -> CompositeBackend:
    """Working files live in graph state (virtual); `/skills/` is a read-only view of agent/skills."""
    return CompositeBackend(
        default=StateBackend(),
        routes={"/skills/": FilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True)},
    )


PERMISSIONS = [FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny")]


def build_agent(
    settings: Settings,
    tools: Sequence[BaseTool],
    models: Mapping[str, BaseChatModel],
    checkpointer: Any = None,
):
    """`models`: one chat model per LLM call, keyed by the names in llm_calls.py."""
    for m in models.values():
        _register_profile(m)
    tools = list(tools)
    research_tools = [t for t in tools if t.name not in ANALYST_TOOLS]
    analyst_tools = [t for t in tools if t.name in ANALYST_TOOLS]

    def sub_middleware(call: str) -> list[Any]:
        return [
            EvidenceMiddleware(settings.secondary_path),
            SubagentMiddleware(settings.secondary_path, call),
            ToolCallLimitMiddleware(run_limit=settings.subagent_tool_call_limit, exit_behavior="continue"),
        ]

    subagents = [
        {
            "name": "researcher",
            "description": ("Investigates ONE focused question across ServiceNow, Jira, SharePoint (and the history "
                            "index when available); returns short findings naming record IDs. Use several in parallel "
                            "for deep 'why' questions."),
            "system_prompt": RESEARCHER_PROMPT,
            "tools": research_tools,
            "model": models[RESEARCHER],
            "middleware": sub_middleware(RESEARCHER),
        },
        {
            "name": "data-analyst",
            "description": "Computes exact counts and rates with aggregation tools only; never estimates from samples.",
            "system_prompt": DATA_ANALYST_PROMPT,
            "tools": analyst_tools,
            "model": models[DATA_ANALYST],
            "middleware": sub_middleware(DATA_ANALYST),
        },
    ]
    backend = make_backend()
    middleware = [
        CopilotKitMiddleware(),
        # quick/deep routing: replaces prompt, model and tools for quick turns (router.py)
        RouterMiddleware(models[ROUTER], models[QUICK], enabled=settings.quick_path, max_quick_calls=settings.quick_max_model_calls),
        CaseIntelMiddleware(settings.secondary_path),
        # causes the user ruled out ("not PORT-4821, what else?"), private state (exclusions.py)
        ExclusionMiddleware(),
        EvidenceMiddleware(settings.secondary_path),
        ToolCallLimitMiddleware(run_limit=settings.main_tool_call_limit, exit_behavior="continue"),
        ModelCallLimitMiddleware(run_limit=settings.model_call_limit, exit_behavior="end"),
        # Skills ("/skills/"), skipped on quick turns; replaces create_deep_agent(skills=...).
        QuickAwareSkillsMiddleware(backend=backend, sources=["/skills/"]),
    ]
    return create_deep_agent(
        model=models[SUPERVISOR],
        tools=tools,
        system_prompt=SUPERVISOR_PROMPT,
        middleware=middleware,
        subagents=subagents,
        permissions=PERMISSIONS,
        backend=backend,
        state_schema=CaseIntelState,
        checkpointer=checkpointer,
        name=AGENT_NAME,
    )


def history_tool_names(tools: Sequence[BaseTool]) -> list[str]:
    return [t.name for t in tools if server_of(t.name) == "history"]
