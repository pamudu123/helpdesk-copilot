"""Watched Jira issues (CONTRACTS.md §8b): snapshot on watch, compare with the live record on read.

All reads and writes run as the calling user (RLS on app.watch: own rows only; jira.issue
visibility decides whether a watched issue can still be compared).
"""
from __future__ import annotations

from datetime import date
from typing import Any

from psycopg import Connection

from .db import one, rows
from .evidence import iso


def live_snapshot(conn: Connection, key: str) -> dict[str, Any] | None:
    """Current status / fix versions / release date of an issue the user can see, else None."""
    issue = one(conn, "select key, project_key, summary, status, fix_versions, updated_at from jira.issue where key = %s", [key])
    if issue is None:
        return None
    fix = list(issue["fix_versions"] or [])
    dates = [r["release_date"] for r in rows(conn, """select release_date from jira.version
                    where project_key = %s and name = any(%s) and release_date is not null""",
                                                    [issue["project_key"], fix])] if fix else []
    release: date | None = min(dates) if dates else None
    return {"key": issue["key"], "summary": issue["summary"], "status": issue["status"], "fix_versions": fix,
            "release_date": release, "updated_at": issue["updated_at"]}


def diff(watch: dict[str, Any], live: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    if (watch.get("seen_status") or None) != (live.get("status") or None):
        changes.append({"field": "status", "label": "Status", "before": watch.get("seen_status"), "after": live.get("status")})
    if list(watch.get("seen_fix_versions") or []) != list(live.get("fix_versions") or []):
        changes.append({"field": "fix_versions", "label": "Fix version",
                        "before": ", ".join(watch.get("seen_fix_versions") or []) or None,
                        "after": ", ".join(live.get("fix_versions") or []) or None})
    if watch.get("seen_release_date") != live.get("release_date"):
        changes.append({"field": "release_date", "label": "Release date",
                        "before": iso(watch.get("seen_release_date")), "after": iso(live.get("release_date"))})
    return changes


def list_watches(conn: Connection) -> list[dict[str, Any]]:
    out = []
    for w in rows(conn, """select issue_key, seen_status, seen_fix_versions, seen_release_date, created_at, seen_at
                           from app.watch where user_id = auth.uid() order by created_at, issue_key"""):
        live = live_snapshot(conn, w["issue_key"])
        item: dict[str, Any] = {
            "issue_key": w["issue_key"], "url": f"/records/jira/{w['issue_key']}",
            "watched_at": iso(w["created_at"]), "seen_at": iso(w["seen_at"]),
            "seen": {"status": w["seen_status"], "fix_versions": list(w["seen_fix_versions"] or []),
                     "release_date": iso(w["seen_release_date"])},
        }
        if live is None:  # no longer visible (or deleted): say so without revealing anything
            item.update(available=False, live=None, changes=[], changed=False)
        else:
            changes = diff(w, live)
            item.update(available=True, title=live["summary"],
                        live={"status": live["status"], "fix_versions": live["fix_versions"],
                              "release_date": iso(live["release_date"]), "updated_at": iso(live["updated_at"])},
                        changes=changes, changed=bool(changes))
        out.append(item)
    return out


def upsert_watch(conn: Connection, key: str) -> dict[str, Any] | None:
    """Start watching (or mark as seen): store the live state. None if the issue is not visible."""
    live = live_snapshot(conn, key)
    if live is None:
        return None
    conn.execute("""insert into app.watch (user_id, issue_key, seen_status, seen_fix_versions, seen_release_date)
                    values (auth.uid(), %s, %s, %s, %s)
                    on conflict (user_id, issue_key) do update
                    set seen_status = excluded.seen_status, seen_fix_versions = excluded.seen_fix_versions,
                        seen_release_date = excluded.seen_release_date, seen_at = now()""",
                 [key, live["status"], live["fix_versions"], live["release_date"]])
    return {"issue_key": key, "watching": True,
            "seen": {"status": live["status"], "fix_versions": live["fix_versions"],
                     "release_date": iso(live["release_date"])}}


def delete_watch(conn: Connection, key: str) -> bool:
    cur = conn.execute("delete from app.watch where user_id = auth.uid() and issue_key = %s", [key])
    return (cur.rowcount or 0) > 0
