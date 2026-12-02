"""Settings from environment variables (CONTRACTS.md section 3).

A git-ignored `.env` in the repo root or in `sources/` is read for values that are not already
set in the process environment. Secrets are never logged.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("sources.config")

DEV_JWT_SECRET = "dev-secret-change-me-at-least-32-characters-long"
DEV_ADMIN_TOKEN = "dev-admin-token"

_PKG = Path(__file__).resolve().parent          # sources/src/sources
_PROJECT = _PKG.parent.parent                    # sources/
_REPO = _PROJECT.parent                          # repo root


def _load_dotenv() -> None:
    """Load git-ignored .env files (explicit paths) without overriding variables already set."""
    from dotenv import load_dotenv

    for path in (_PROJECT / ".env", _REPO / ".env"):
        if path.is_file():
            load_dotenv(path, override=False)


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    admin_token: str
    embed_model: str
    host: str = "127.0.0.1"
    port: int = 8100
    pool_min: int = 1
    pool_max: int = 10
    statement_timeout_ms: int = 15000
    # "transaction" when DATABASE_URL points at a transaction-mode pooler (Supabase Supavisor :6543),
    # which does not support prepared statements. Empty for a direct or session-mode connection.
    db_pooler: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv()
        secret = os.environ.get("JWT_SECRET") or DEV_JWT_SECRET
        if secret == DEV_JWT_SECRET:
            log.warning("JWT_SECRET not set; using the local development default")
        admin = os.environ.get("ADMIN_TOKEN") or DEV_ADMIN_TOKEN
        return cls(
            database_url=os.environ.get("DATABASE_URL") or "postgresql://postgres@127.0.0.1:54329/app",
            jwt_secret=secret,
            admin_token=admin,
            embed_model=os.environ.get("EMBED_MODEL") or "text-embedding-3-small",
            host=os.environ.get("SOURCES_HOST") or "127.0.0.1",
            port=int(os.environ.get("SOURCES_PORT") or 8100),
            pool_max=int(os.environ.get("SOURCES_POOL_MAX") or 10),
            db_pooler=(os.environ.get("DB_POOLER") or "").strip().lower(),
        )
