"""My queue and SLA risk flags (CONTRACTS.md §8b). Deterministic: no model involved.

`queue_rows` reads, as the calling user (RLS), the open cases assigned to the user or to one of
their assignment groups (`scope="queue"`), or every open case the user can see (`scope="visible"`).
`score_case` turns one case into a 0-100 risk score with human-readable reasons.
"""
from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from typing import Any

from psycopg import Connection

from .db import one, rows
from .evidence import iso, parse_ts

OPEN_STATES = ("New", "In Progress", "On Hold")
PRIORITIES = ("P1", "P2", "P3", "P4")
# Resolution targets (hours from opened_at to sla_due_at) — the synthetic data uses the same.
TARGET_HOURS = {"P1": 24, "P2": 72, "P3": 120, "P4": 240}
# "No update for N hours" thresholds per priority.
STALE_HOURS = {"P1": 8, "P2": 24, "P3": 48, "P4": 72}
PRIORITY_POINTS = {"P1": 15, "P2": 10, "P3": 5, "P4": 0}
RESOLVED_ISSUE_STATUSES = {"done", "closed", "resolved", "won't fix", "wont fix"}
ISSUE_KEY_IN_TEXT = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d{1,7})\b")
REOPENED_RE = re.compile(r"\bre-?opened\b", re.I)


def now_utc() -> datetime:
    """Current time; `SLA_NOW` (ISO-8601) pins it for demos and tests."""
    pinned = os.environ.get("SLA_NOW")
    if pinned:
        dt = parse_ts(pinned, "SLA_NOW")
        if dt is not None:
            return dt
    return datetime.now(UTC)


def fmt_duration(hours: float) -> str:
    """26.4 -> '26h', 50 -> '2d 2h', 0.5 -> '30m'."""
    h = abs(hours)
    if h < 1:
        return f"{max(1, round(h * 60))}m"
    if h < 48:
        return f"{int(h)}h"
    d, rest = divmod(int(h), 24)
    return f"{d}d {rest}h" if rest else f"{d}d"


def _hours(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 3600.0


def score_case(case: dict[str, Any], now: datetime, linked_open: list[dict[str, Any]] | None = None,
               last_activity: datetime | None = None, reopened: bool = False) -> dict[str, Any]:
    """Risk score for one open case.

    case: priority, sla_due_at, sla_breached, opened_at, updated_at.
    linked_open: visible, unresolved linked Jira issues [{key, status}].
    """
    pri = case.get("priority") or "P4"
    target = TARGET_HOURS.get(pri, 72)
    reasons: list[dict[str, Any]] = []
    score = PRIORITY_POINTS.get(pri, 0)

    due = case.get("sla_due_at")
    hours_left = _hours(due, now) if due else None
    if hours_left is not None and (hours_left <= 0 or case.get("sla_breached")):
        score += 60
        label = f"SLA breached {fmt_duration(hours_left)} ago" if hours_left <= 0 else "SLA breached"
        reasons.append({"kind": "sla_breached", "label": label, "tone": "red"})
    elif hours_left is not None:
        frac = hours_left / target
        if hours_left <= 4 or frac <= 0.1:
            score += 45
            reasons.append({"kind": "sla_due", "label": f"{fmt_duration(hours_left)} left", "tone": "red"})
        elif frac <= 0.25:
            score += 30
            reasons.append({"kind": "sla_due", "label": f"{fmt_duration(hours_left)} left", "tone": "amber"})
        elif frac <= 0.5:
            score += 15
            reasons.append({"kind": "sla_due", "label": f"{fmt_duration(hours_left)} left", "tone": "slate"})

    last = last_activity or case.get("updated_at")
    idle = _hours(now, last) if last else None
    if idle is not None and idle >= STALE_HOURS.get(pri, 24):
        score += 15
        reasons.append({"kind": "stale", "label": f"No update for {fmt_duration(idle)}", "tone": "amber"})

    if reopened:
        score += 10
        reasons.append({"kind": "reopened", "label": "Reopened", "tone": "amber"})

    for issue in linked_open or []:
        reasons.append({"kind": "waiting_on_issue", "label": f"Waiting on {issue['key']}", "tone": "violet",
                        "issue_key": issue["key"], "issue_status": issue.get("status")})
    if linked_open:
        score += 10

    score = min(100, score)
    level = "high" if score >= 60 else "medium" if score >= 30 else "low"
    return {"score": score, "level": level, "reasons": reasons,
            "hours_left": None if hours_left is None else round(hours_left, 1),
            "target_hours": target,
            "hours_since_update": None if idle is None else round(idle, 1),
            "last_activity_at": iso(last)}


def user_profile(conn: Connection) -> dict[str, Any]:
    me = one(conn, "select id, display_name, email from app.app_user where id = auth.uid()") or {}
    groups = [r["group_name"] for r in rows(conn, "select group_name from app.user_group where user_id = auth.uid() order by 1")]
    return {"display_name": me.get("display_name"), "email": me.get("email"), "groups": groups}


def _linked_issues(conn: Connection, numbers: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Unresolved Jira issues each case is waiting on, restricted to issues the user can see.
    Sources: Jira keys in visible journal entries + verified/confirmed stored links."""
    keys_by_case: dict[str, set[str]] = {n: set() for n in numbers}
    for j in rows(conn, "select case_number, body from servicenow.journal where case_number = any(%s)", [numbers]):
        keys_by_case[j["case_number"]].update(ISSUE_KEY_IN_TEXT.findall(j["body"] or ""))
    for n in numbers:
        for r in rows(conn, "select other_source, other_id, other_visible, status from intel.links_for('servicenow', %s)", [n]):
            if r["other_source"] == "jira" and r["other_visible"] and r["other_id"] and r["status"] in ("verified", "confirmed"):
                keys_by_case[n].add(r["other_id"])
    all_keys = sorted({k for ks in keys_by_case.values() for k in ks})
    if not all_keys:
        return {n: [] for n in numbers}
    # RLS on jira.issue: keys in restricted projects the user cannot see simply do not come back.
    issues = {r["key"]: r for r in rows(conn, "select key, status from jira.issue where key = any(%s)", [all_keys])}
    out: dict[str, list[dict[str, Any]]] = {}
    for n, ks in keys_by_case.items():
        out[n] = [{"key": k, "status": issues[k]["status"]} for k in sorted(ks)
                  if k in issues and (issues[k]["status"] or "").lower() not in RESOLVED_ISSUE_STATUSES]
    return out


def queue_rows(conn: Connection, scope: str = "queue", now: datetime | None = None) -> dict[str, Any]:
    now = now or now_utc()
    me = user_profile(conn)
    params: dict[str, Any] = {"states": list(OPEN_STATES), "me": me.get("display_name") or "", "groups": me["groups"]}
    where = "c.state = any(%(states)s)"
    if scope == "queue":
        where += " and (c.assigned_to = %(me)s or c.assignment_group = any(%(groups)s))"
    cases = rows(conn, f"""
        select c.number, c.short_description, c.customer_id, cu.name as customer_name, c.product, c.version,
               c.priority, c.state, c.assignment_group, c.assigned_to, c.opened_at, c.resolved_at,
               c.sla_due_at, c.sla_breached, c.updated_at,
               (select max(j.created_at) from servicenow.journal j where j.case_number = c.number) as last_journal_at,
               exists (select 1 from servicenow.journal j where j.case_number = c.number
                       and j.body ~* '\\mre-?opened\\M') as journal_reopened
        from servicenow.case c left join servicenow.customer cu on cu.id = c.customer_id
        where {where}
        order by c.sla_due_at nulls last, c.number""", params)
    linked = _linked_issues(conn, [c["number"] for c in cases]) if cases else {}
    items = []
    for c in cases:
        last = max([t for t in (c["updated_at"], c["last_journal_at"]) if t is not None], default=None)
        reopened = bool(c["journal_reopened"]) or c["resolved_at"] is not None
        risk = score_case(c, now, linked.get(c["number"], []), last, reopened)
        items.append({
            "number": c["number"], "title": c["short_description"], "url": f"/records/servicenow/{c['number']}",
            "customer_id": c["customer_id"], "customer_name": c["customer_name"], "product": c["product"],
            "version": c["version"], "priority": c["priority"], "state": c["state"],
            "assignment_group": c["assignment_group"], "assigned_to": c["assigned_to"],
            "assigned_to_me": bool(me.get("display_name")) and c["assigned_to"] == me.get("display_name"),
            "opened_at": iso(c["opened_at"]), "sla_due_at": iso(c["sla_due_at"]), "sla_breached": c["sla_breached"],
            "updated_at": iso(c["updated_at"]), "risk": risk,
        })
    items.sort(key=lambda i: (-i["risk"]["score"], i["priority"],
                              i["risk"]["hours_left"] if i["risk"]["hours_left"] is not None else 1e9, i["number"]))
    by_priority = {p: sum(1 for i in items if i["priority"] == p) for p in PRIORITIES}
    by_level = {lv: sum(1 for i in items if i["risk"]["level"] == lv) for lv in ("high", "medium", "low")}
    return {"scope": scope, "now": iso(now), "user": me, "items": items, "total": len(items),
            "by_priority": by_priority, "by_level": by_level}
