"""Postgres: LangGraph checkpointer (own `langgraph` schema) and `app.run_log` writes.

The checkpointer's connections use `search_path=langgraph`, so its tables
(checkpoints, checkpoint_blobs, checkpoint_writes, checkpoint_migrations) are created in the
`langgraph` schema and nothing else is touched. `app.run_log` is written with the service
connection (fully qualified), as CONTRACTS §5 specifies.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

log = logging.getLogger("agent.db")

CHECKPOINT_SCHEMA = "langgraph"


def checkpoint_pool_kwargs(pooler: str = "") -> dict[str, Any]:
    """Connection settings for the checkpointer pool.

    Direct or session-mode connections: prepared statements on, `search_path` set per connection.
    Transaction-mode pooler (`pooler="transaction"`, e.g. Supabase Supavisor on :6543): prepared
    statements off and no startup `options`, because each transaction may run on a different server
    connection. There the login role must default to the schema instead
    (`alter role agent_svc set search_path = langgraph`, supabase/proposed/).
    """
    kwargs: dict[str, Any] = {"autocommit": True, "row_factory": dict_row}
    if pooler == "transaction":
        kwargs["prepare_threshold"] = None
    else:
        kwargs["prepare_threshold"] = 0
        kwargs["options"] = f"-c search_path={CHECKPOINT_SCHEMA}"
    return kwargs


async def open_checkpointer(database_url: str, pooler: str = ""):
    """Return (saver, pool). Creates the `langgraph` schema and the checkpoint tables if needed."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    connect_kwargs: dict[str, Any] = {"autocommit": True}
    if pooler == "transaction":
        connect_kwargs["prepare_threshold"] = None
    async with await AsyncConnection.connect(database_url, **connect_kwargs) as conn:
        await conn.execute(f"create schema if not exists {CHECKPOINT_SCHEMA}")
    pool = AsyncConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=10,
        open=False,
        kwargs=checkpoint_pool_kwargs(pooler),
    )
    await pool.open(wait=True, timeout=10)
    saver = AsyncPostgresSaver(pool)
    await saver.setup()
    return saver, pool


async def write_run_log(pool: AsyncConnectionPool | None, row: dict[str, Any]) -> None:
    if pool is None:
        return
    try:
        async with pool.connection() as conn:
            await conn.execute(
                """insert into app.run_log (user_id, thread_id, question, duration_ms, first_event_ms,
                       tool_calls, tokens_in, tokens_out, secondary_path, status, detail)
                   values (%(user_id)s, %(thread_id)s, %(question)s, %(duration_ms)s, %(first_event_ms)s,
                       %(tool_calls)s, %(tokens_in)s, %(tokens_out)s, %(secondary_path)s, %(status)s, %(detail)s::jsonb)""",
                {**row, "detail": json.dumps(row.get("detail") or {})},
            )
    except Exception as exc:  # logging must never break a run
        log.warning("run_log insert failed: %s", type(exc).__name__)
