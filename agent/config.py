"""Settings, read from the environment (and the git-ignored repo-root `.env`).

Already-set environment variables always win over `.env` values.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from .llm_calls import SUPERVISOR, LLMCall, load_llm_calls

AGENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = AGENT_DIR.parent
SKILLS_DIR = AGENT_DIR / "skills"

SOURCE_SERVERS = ("servicenow", "jira", "sharepoint")
HISTORY_SERVER = "history"
ALL_SERVERS = (*SOURCE_SERVERS, HISTORY_SERVER)

_loaded = False


def load_env() -> None:
    """Load `<repo>/.env` once, without overriding variables that are already set."""
    global _loaded
    if _loaded:
        return
    env_file = REPO_ROOT / ".env"
    if env_file.is_file() and os.environ.get("AGENT_SKIP_DOTENV") != "1":
        load_dotenv(env_file, override=False)
    _loaded = True


def _flag(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "on", "true", "yes")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    sources_url: str
    secondary_path: bool
    temperature: float | None
    main_tool_call_limit: int
    subagent_tool_call_limit: int
    model_call_limit: int
    mcp_timeout_s: float
    checkpointer: str  # "postgres" | "memory"
    db_pooler: str = ""  # "transaction" for a transaction-mode pooler (Supabase :6543)
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: list[str] = field(default_factory=list)
    quick_path: bool = True  # route simple questions to the fast model (router.py)
    quick_max_model_calls: int = 4
    llm: dict[str, LLMCall] = field(default_factory=load_llm_calls)  # every LLM call (llm_calls.py)

    @property
    def model(self) -> str:
        """The supervisor's model (logged with each run)."""
        return self.llm[SUPERVISOR].model

    @staticmethod
    def from_env() -> "Settings":
        load_env()
        temp = os.environ.get("MODEL_TEMPERATURE")
        return Settings(
            database_url=os.environ.get("DATABASE_URL", "postgresql://postgres@127.0.0.1:54329/app"),
            jwt_secret=os.environ.get("JWT_SECRET") or "dev-secret-change-me-at-least-32-characters-long",
            sources_url=os.environ.get("SOURCES_URL", "http://127.0.0.1:8100").rstrip("/"),
            llm=load_llm_calls(),
            secondary_path=_flag(os.environ.get("SECONDARY_PATH"), True),
            temperature=float(temp) if temp not in (None, "") else None,
            main_tool_call_limit=_int("AGENT_TOOL_CALL_LIMIT", 40),
            subagent_tool_call_limit=_int("SUBAGENT_TOOL_CALL_LIMIT", 15),
            model_call_limit=_int("AGENT_MODEL_CALL_LIMIT", 25),
            mcp_timeout_s=float(os.environ.get("MCP_TIMEOUT_S", "") or 30),
            quick_path=_flag(os.environ.get("QUICK_PATH"), True),
            quick_max_model_calls=_int("QUICK_MAX_MODEL_CALLS", 4),
            checkpointer=os.environ.get("AGENT_CHECKPOINTER", "postgres"),
            db_pooler=(os.environ.get("DB_POOLER") or "").strip().lower(),
            host=os.environ.get("AGENT_HOST", "127.0.0.1"),
            port=_int("AGENT_PORT", 8000),
            cors_origins=[o for o in os.environ.get("AGENT_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o],
        )
