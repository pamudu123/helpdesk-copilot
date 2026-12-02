"""Connection pool and the per-request RLS transaction pattern (CONTRACTS.md section 4).

Every query that answers a user request goes through `Database.as_user`, which opens a
transaction, switches to the `authenticated` role and sets `request.jwt.claims`, so Postgres
row-level security decides what is visible. Nothing else in this package reads user data.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .auth import User

T = TypeVar("T")


class Database:
    def __init__(self, url: str, min_size: int = 1, max_size: int = 10, statement_timeout_ms: int = 15000,
                 pooler: str = ""):
        self.statement_timeout_ms = statement_timeout_ms
        kwargs: dict[str, Any] = {"row_factory": dict_row, "autocommit": False, "application_name": "sources"}
        if pooler == "transaction":
            # A transaction-mode pooler hands each transaction to any server connection, so
            # server-side prepared statements cannot be reused: turn them off.
            kwargs["prepare_threshold"] = None
        self.pool = ConnectionPool(
            url,
            min_size=min_size,
            max_size=max_size,
            kwargs=kwargs,
            check=ConnectionPool.check_connection,
            open=False,
            timeout=10,
        )

    def open(self) -> None:
        self.pool.open(wait=False)

    def close(self) -> None:
        self.pool.close()

    def as_user(self, user: User, fn: Callable[[Connection], T], read_only: bool = True) -> T:
        with self.pool.connection() as conn:
            with conn.transaction():
                if read_only:
                    conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SET LOCAL ROLE authenticated")
                conn.execute("SELECT set_config('request.jwt.claims', %s, true)", [user.claims_json()])
                conn.execute("SELECT set_config('statement_timeout', %s, true)", [str(self.statement_timeout_ms)])
                return fn(conn)

    def ping(self) -> bool:
        """Connectivity check only (reads no user data)."""
        try:
            with self.pool.connection(timeout=2) as conn:
                conn.execute("SELECT 1")
            return True
        except Exception:
            return False


def rows(conn: Connection, sql: str, params: Any = None) -> list[dict[str, Any]]:
    return conn.execute(sql, params).fetchall()  # type: ignore[return-value]


def one(conn: Connection, sql: str, params: Any = None) -> dict[str, Any] | None:
    return conn.execute(sql, params).fetchone()  # type: ignore[return-value]
