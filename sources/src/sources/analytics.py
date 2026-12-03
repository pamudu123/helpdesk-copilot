"""Analytics over ServiceNow cases: drill-down lists, time-bucketed trends with a spike rule, and
the team-lead dashboard. Everything runs as the user (RLS), so every count and list covers only
records the user may see.

Exposed as
- MCP tools on the servicenow server: `list_cases` (exact filtered list, paginated) and
  `case_trend` (weekly / monthly counts, deterministic spike flags, nearby Jira releases);
- REST (rest.py): `POST /analytics/cases` (drill-down from a chart click) and
  `GET /analytics/dashboard` (team leads only).
"""
from __future__ import annotations

import math
import os
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from mcp.types import ToolAnnotations
from psycopg import Connection
from pydantic import ConfigDict, Field, ValidationError

from .db import one, rows
from .evidence import (ToolFailure, bad_request, clamp, decode_cursor, envelope, jsonable, norm, page,
                       parse_ts)
from .runtime import guard, rt, run_tool
from .servers import servicenow as sn

RO = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

# The demo's "now" (CONTRACTS §10). Trend windows and backlog ages are measured from it.
DEMO_NOW = date.fromisoformat(os.environ.get("DEMO_NOW", "2026-12-02"))
OPEN_STATES = ("New", "In Progress", "On Hold")
PRODUCT_PROJECT = {"portal": "PORT", "billing": "BILL", "reporting": "REP"}

# Spike rule (documented in CONTRACTS §8): a bucket is a spike when its count is above
# mean + 2 x standard deviation of up to the previous 8 buckets (at least 4 needed) AND at least
# SPIKE_MIN_DELTA above that mean (so a flat series of zeros does not flag a single case).
SPIKE_WINDOW = 8
SPIKE_MIN_PRIOR = 4
SPIKE_SIGMAS = 2.0
SPIKE_MIN_DELTA = 3


# ---------------------------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------------------------

class ListFilters(sn.CaseFilters):
    """CaseFilters plus the extra dimensions a chart category can stand for."""
    model_config = ConfigDict(extra="forbid")
    category: str | None = Field(None, description="Case category, e.g. Login.")
    subcategory: str | None = Field(None, description="Case subcategory, e.g. SAML.")
    version: str | None = Field(None, description="Product version, 8.2.1 (exact) or 8.2 (8.2.x).")
    text: str | None = Field(None, description="Keyword filter over case text (web-search syntax: \"phrase\", OR, -word).")
    month: str | None = Field(None, description="Opened in this month, YYYY-MM (UTC).")
    week: str | None = Field(None, description="Opened in the ISO week starting on this Monday, YYYY-MM-DD (UTC).")
    open_only: bool | None = Field(None, description="true = only open cases (New, In Progress, On Hold).")


def apply_filters(where: list[str], params: dict[str, Any], f: ListFilters | sn.CaseFilters) -> dict[str, Any]:
    """Adds WHERE clauses for every set filter; returns the applied filters (echoed to callers)."""
    applied = sn._case_filters(
        where, params, customer_id=f.customer_id, product=f.product, state=f.state, priority=f.priority,
        opened_after=f.opened_after, opened_before=f.opened_before, sla_breached=f.sla_breached,
        assignment_group=f.assignment_group, category=getattr(f, "category", None),
        version=getattr(f, "version", None))
    if (v := norm(getattr(f, "subcategory", None))):
        where.append("lower(c.subcategory) = lower(%(subcategory)s)"); params["subcategory"] = v; applied["subcategory"] = v
    if (v := norm(getattr(f, "text", None))):
        where.append(f"{sn.CASE_TSV} @@ websearch_to_tsquery('english', %(text)s)"); params["text"] = v; applied["text"] = v
    if (v := norm(getattr(f, "month", None))):
        try:
            start = datetime.strptime(v, "%Y-%m").replace(tzinfo=UTC)
        except ValueError:
            raise bad_request("month must be YYYY-MM") from None
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        where.append("c.opened_at >= %(m_start)s and c.opened_at < %(m_end)s")
        params.update(m_start=start, m_end=end); applied["month"] = v
    if (v := norm(getattr(f, "week", None))):
        try:
            start = datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            raise bad_request("week must be the Monday of the week, YYYY-MM-DD") from None
        start -= timedelta(days=start.weekday())
        where.append("c.opened_at >= %(w_start)s and c.opened_at < %(w_end)s")
        params.update(w_start=start, w_end=start + timedelta(days=7)); applied["week"] = start.date().isoformat()
    if getattr(f, "open_only", None):
        where.append("c.state = any(%(open_states)s)"); params["open_states"] = list(OPEN_STATES); applied["open_only"] = True
    return applied


def parse_filters(raw: Any) -> ListFilters:
    if raw is None:
        return ListFilters()
    if not isinstance(raw, dict):
        raise bad_request("filters must be an object")
    try:
        return ListFilters.model_validate(raw)
    except ValidationError as exc:
        fields = ", ".join(sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()}))
        raise bad_request(f"invalid filters: {fields}") from None


# ---------------------------------------------------------------------------------------------
# Drill-down list
# ---------------------------------------------------------------------------------------------

SORTS = {
    "opened_desc": "c.opened_at desc, c.number",
    "opened_asc": "c.opened_at asc, c.number",
    "priority": "c.priority asc, c.opened_at desc, c.number",
}


def list_cases_query(conn: Connection, f: ListFilters, limit: int, offset: int, sort: str = "opened_desc") -> dict[str, Any]:
    where: list[str] = []
    params: dict[str, Any] = {"lim": limit + 1, "off": offset}
    applied = apply_filters(where, params, f)
    filt = (" where " + " and ".join(where)) if where else ""
    rs = rows(conn, f"""
        select {sn.CASE_COLUMNS}, count(*) over () as total
        from servicenow.case c left join servicenow.customer cu on cu.id = c.customer_id
        {filt} order by {SORTS.get(sort, SORTS['opened_desc'])}
        limit %(lim)s offset %(off)s""", params)
    if rs:
        total = int(rs[0]["total"])
    else:
        total = int(one(conn, f"select count(*)::int as n from servicenow.case c{filt}", params)["n"])  # type: ignore[index]
    rs, nxt = page(rs, offset, limit)
    out = envelope([sn.case_evidence(r) for r in rs], total, nxt,
                   "Exact list over cases you are entitled to see.")
    out["filters"] = jsonable(applied)
    return out


@sn.mcp.tool(annotations=RO)
@guard
async def list_cases(
    filters: Annotated[ListFilters | None, Field(description="Exact filters (same meaning as aggregate_cases filters, plus subcategory, version, text, month, week, open_only).")] = None,
    sort: Annotated[Literal["opened_desc", "opened_asc", "priority"], Field(description="Order of the list.")] = "opened_desc",
    limit: Annotated[int, Field(ge=1, le=100, description="Max cases per page (1-100).")] = 25,
    cursor: Annotated[str | None, Field(description="next_cursor from a previous call to get the next page.")] = None,
) -> dict[str, Any]:
    """List exactly the cases behind a count: the same filters as aggregate_cases (plus month /
    week / text / open_only), as an exact SQL query rather than a relevance search. `total` is the
    exact number of matching cases you can see, so it equals the matching aggregate_cases count.
    Use it to show which cases make up a number (e.g. the Portal cases that breached SLA in Q3)."""
    lim = clamp(limit, 25, 1, 100)
    off = decode_cursor(cursor)
    f = filters or ListFilters()
    apply_filters([], {}, f)  # validate dates / month / week before opening a transaction
    return await run_tool("servicenow", "list_cases", lambda conn: list_cases_query(conn, f, lim, off, sort))


# ---------------------------------------------------------------------------------------------
# Trend with spike flags
# ---------------------------------------------------------------------------------------------

def bucket_start(d: date, bucket: str) -> date:
    return d - timedelta(days=d.weekday()) if bucket == "week" else d.replace(day=1)


def next_bucket(d: date, bucket: str) -> date:
    return d + timedelta(days=7) if bucket == "week" else (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def bucket_label(d: date, bucket: str) -> str:
    return d.isoformat() if bucket == "week" else d.strftime("%Y-%m")


def flag_spikes(counts: list[int], partial: list[bool] | None = None) -> list[dict[str, Any]]:
    """Deterministic spike rule over a zero-filled series (see the constants above)."""
    out = []
    for i, n in enumerate(counts):
        prior = counts[max(0, i - SPIKE_WINDOW):i]
        info: dict[str, Any] = {"baseline": None, "threshold": None, "spike": False}
        if len(prior) >= SPIKE_MIN_PRIOR:
            mean = sum(prior) / len(prior)
            sd = math.sqrt(sum((x - mean) ** 2 for x in prior) / len(prior))
            threshold = mean + SPIKE_SIGMAS * sd
            info = {"baseline": round(mean, 2), "threshold": round(threshold, 2),
                    "spike": bool(n > threshold and n - mean >= SPIKE_MIN_DELTA
                                  and not (partial and partial[i]))}
        out.append(info)
    return out


def trend_direction(counts: list[int]) -> dict[str, Any]:
    """Least-squares slope per bucket and the mean of the last 4 buckets vs the 8 before them."""
    n = len(counts)
    slope = 0.0
    if n >= 2:
        xm, ym = (n - 1) / 2, sum(counts) / n
        den = sum((i - xm) ** 2 for i in range(n))
        slope = sum((i - xm) * (y - ym) for i, y in enumerate(counts)) / den if den else 0.0
    recent, before = counts[-4:], counts[-12:-4]
    rm = sum(recent) / len(recent) if recent else 0.0
    bm = sum(before) / len(before) if before else 0.0
    change = None if bm == 0 else round((rm - bm) / bm * 100, 1)
    if change is None:
        direction = "increasing" if rm > 0 and bm == 0 and len(before) > 0 else "flat"
    else:
        direction = "increasing" if change >= 25 else "decreasing" if change <= -25 else "flat"
    return {"slope_per_bucket": round(slope, 3), "recent_mean": round(rm, 2), "prior_mean": round(bm, 2),
            "recent_vs_prior_pct": change, "direction": direction,
            "rule": "direction compares the mean of the last 4 buckets with the 8 before them (±25%)."}


def trend_query(conn: Connection, f: ListFilters, bucket: str, periods: int, with_releases: bool) -> dict[str, Any]:
    explicit_end = parse_ts(f.opened_before, "opened_before")
    # Default window: complete buckets only, ending before the bucket that contains "now", so an
    # unfinished week / month is not charted as a drop.
    end_d = explicit_end.date() if explicit_end else bucket_start(DEMO_NOW, bucket)
    last = bucket_start(end_d - timedelta(days=1), bucket)
    if f.opened_after:
        first = bucket_start(parse_ts(f.opened_after, "opened_after").date(), bucket)  # type: ignore[union-attr]
    else:
        first = last
        for _ in range(periods - 1):
            first = bucket_start(first - timedelta(days=1), bucket)
    starts: list[date] = []
    d = first
    while d <= last and len(starts) < 160:
        starts.append(d)
        d = next_bucket(d, bucket)
    window_end = next_bucket(starts[-1], bucket)

    ff = f.model_copy(update={"opened_after": first.isoformat(), "opened_before": end_d.isoformat()})
    where: list[str] = []
    params: dict[str, Any] = {}
    applied = apply_filters(where, params, ff)
    trunc = "week" if bucket == "week" else "month"
    rs = rows(conn, f"""select (date_trunc('{trunc}', c.opened_at at time zone 'UTC'))::date as b, count(*)::int as n
                        from servicenow.case c where {' and '.join(where)} group by 1""", params)
    by = {r["b"]: r["n"] for r in rs}
    counts = [by.get(s, 0) for s in starts]
    partial = [next_bucket(s, bucket) > end_d for s in starts]
    flags = flag_spikes(counts, partial)

    releases: list[dict[str, Any]] = []
    note = None
    project = PRODUCT_PROJECT.get((f.product or "").strip().lower())
    if with_releases:
        sql = """select project_key, name, release_date, released from jira.version
                 where release_date >= %(a)s and release_date < %(b)s"""
        p: dict[str, Any] = {"a": starts[0], "b": window_end}
        if project:
            sql += " and project_key = %(p)s"; p["p"] = project
        releases = [{"project": r["project_key"], "version": r["name"], "date": r["release_date"].isoformat(),
                     "released": r["released"], "bucket": bucket_label(bucket_start(r["release_date"], bucket), bucket)}
                    for r in rows(conn, sql + " order by release_date", p)]
    else:
        note = "Jira is unavailable, so releases are not annotated."

    near_days = 14 if bucket == "week" else 31
    out_buckets = []
    for s, n, fl, part in zip(starts, counts, flags, partial):
        b: dict[str, Any] = {"bucket": bucket_label(s, bucket), "start": s.isoformat(), "count": n, **fl}
        if part:
            b["partial"] = True
        if fl["spike"]:
            b["nearby_releases"] = [r["project"] + " " + r["version"] for r in releases
                                    if abs((date.fromisoformat(r["date"]) - s).days) <= near_days]
        out_buckets.append(b)
    return {
        "bucket": bucket,
        "buckets": out_buckets,
        "total": sum(counts),
        "spikes": [b["bucket"] for b in out_buckets if b["spike"]],
        "trend": trend_direction([c for c, part in zip(counts, partial) if not part]),
        "releases": releases,
        "filters": jsonable(applied),
        "spike_rule": (f"spike = count > mean + {SPIKE_SIGMAS:g} sd of the previous {SPIKE_WINDOW} {bucket}s "
                       f"(at least {SPIKE_MIN_PRIOR}) and at least {SPIKE_MIN_DELTA} above that mean; partial buckets are never flagged."),
        "window": {"from": starts[0].isoformat(), "to_exclusive": end_d.isoformat()},
        "coverage_note": ("Counts include only cases you are entitled to see."
                          + ("" if explicit_end else f" The window ends with the last complete {bucket} (before {end_d.isoformat()}).")
                          + (" " + note if note else "")
                          + (" A text filter matches keywords in the case text only." if f.text else "")),
    }


@sn.mcp.tool(annotations=RO)
@guard
async def case_trend(
    bucket: Annotated[Literal["week", "month"], Field(description="Time bucket: week (ISO weeks, labelled by their Monday) or month (YYYY-MM).")],
    filters: Annotated[ListFilters | None, Field(description="Same filters as list_cases. opened_after / opened_before set the window; otherwise the last `periods` buckets up to now.")] = None,
    periods: Annotated[int, Field(ge=4, le=104, description="Number of buckets when opened_after is not given (default 26 weeks / 12 months).")] = 0,
) -> dict[str, Any]:
    """Is something increasing? Exact case counts per week or month (zero-filled, over cases you
    can see), each bucket flagged as a spike by a fixed rule (count > mean + 2 sd of the previous 8
    buckets and at least 3 above it), an overall direction (last 4 buckets vs the 8 before), and the
    Jira releases in the window (with the releases near each spike). Use for trend / anomaly
    questions ("Is Portal login trouble increasing?"); use `text` for a topic (e.g. "login OR sign-in
    OR SSO OR session") and `product` to annotate that product's releases."""
    per = periods or (26 if bucket == "week" else 12)
    per = clamp(per, 26, 4, 104)
    f = filters or ListFilters()
    apply_filters([], {}, f)
    with_rel = not rt().is_down("jira")
    return await run_tool("servicenow", "case_trend", lambda conn: trend_query(conn, f, bucket, per, with_rel))


# ---------------------------------------------------------------------------------------------
# Team-lead dashboard
# ---------------------------------------------------------------------------------------------

AGE_BUCKETS = [("0-7 days", 0, 8), ("8-30 days", 8, 31), ("31-90 days", 31, 91), ("90+ days", 91, None)]
PRIORITY_ORDER = ["P1", "P2", "P3", "P4"]


class Forbidden(Exception):
    pass


def dashboard_query(conn: Connection, days: int, sn_up: bool, history_up: bool) -> dict[str, Any]:
    me = one(conn, "select role, display_name from app.app_user where id = auth.uid()")
    if not me or me["role"] != "team_lead":
        raise Forbidden()
    groups = [r["group_name"] for r in rows(conn, "select group_name from app.user_group where user_id = auth.uid() order by 1")]
    since = DEMO_NOW - timedelta(days=days)
    period = {"from": since.isoformat(), "to": DEMO_NOW.isoformat(), "days": days}
    base = {"opened_after": since.isoformat(), "opened_before": (DEMO_NOW + timedelta(days=1)).isoformat()}
    out: dict[str, Any] = {"user": me["display_name"], "groups": groups, "period": period, "as_of": DEMO_NOW.isoformat(),
                           "coverage_note": "Counts include only cases you are entitled to see."}
    if not sn_up:
        unavailable = {"error": {"code": "source_unavailable", "message": "ServiceNow is currently unavailable"}}
        out.update(sla_by_group=unavailable, backlog_age=unavailable, by_priority=unavailable)
    else:
        rs = rows(conn, """select c.assignment_group as g, count(*)::int as n,
                                  count(*) filter (where c.sla_breached)::int as b
                           from servicenow.case c where c.opened_at >= %s and c.opened_at < %s
                           group by 1 order by b desc, n desc, g""",
                  [since, DEMO_NOW + timedelta(days=1)])
        out["sla_by_group"] = {
            "rows": [{"group": r["g"], "cases": r["n"], "breached": r["b"],
                      "rate": round(r["b"] / r["n"] * 100, 1) if r["n"] else 0.0, "mine": r["g"] in groups} for r in rs],
            "total": sum(r["n"] for r in rs), "breached": sum(r["b"] for r in rs),
            "drill": {"filters": base, "groupBy": "assignment_group", "seriesFilters": {"breached": {"sla_breached": True}}},
        }
        now_ts = datetime.combine(DEMO_NOW, datetime.min.time(), UTC)
        age_rows = []
        category_filters: dict[str, Any] = {}
        for label, lo, hi in AGE_BUCKETS:
            after = None if hi is None else (DEMO_NOW - timedelta(days=hi - 1)).isoformat()
            before = (DEMO_NOW - timedelta(days=lo - 1)).isoformat() if lo > 0 else None
            f: dict[str, Any] = {"open_only": True}
            if after:
                f["opened_after"] = after
            if before:
                f["opened_before"] = before
            category_filters[label] = f
            rs = rows(conn, f"""select c.priority as p, count(*)::int as n from servicenow.case c
                               where c.state = any(%(s)s)
                               {"and c.opened_at >= %(a)s" if after else ""} {"and c.opened_at < %(b)s" if before else ""}
                               group by 1""", {"s": list(OPEN_STATES), "a": after, "b": before})
            row: dict[str, Any] = {"age": label, **{p: 0 for p in PRIORITY_ORDER}}
            for r in rs:
                row[r["p"]] = r["n"]
            age_rows.append(row)
        out["backlog_age"] = {
            "rows": age_rows, "total": sum(sum(r[p] for p in PRIORITY_ORDER) for r in age_rows),
            "series": PRIORITY_ORDER, "measured_from": now_ts.date().isoformat(),
            "drill": {"filters": {}, "categoryFilters": category_filters,
                      "seriesFilters": {p: {"priority": p} for p in PRIORITY_ORDER}},
        }
        rs = rows(conn, """select c.priority as p, count(*)::int as n from servicenow.case c
                           where c.opened_at >= %s and c.opened_at < %s group by 1 order by 1""",
                  [since, DEMO_NOW + timedelta(days=1)])
        out["by_priority"] = {"rows": [{"priority": r["p"], "cases": r["n"]} for r in rs], "total": sum(r["n"] for r in rs),
                              "drill": {"filters": base, "groupBy": "priority"}}
    if not (sn_up and history_up):
        out["top_issues"] = {"error": {"code": "source_unavailable", "message": "The link index is currently unavailable"}}
    else:
        rs = rows(conn, """
            select i.key, i.summary, i.status, i.fix_versions,
                   count(distinct c.number) filter (where l.status in ('verified','confirmed','inferred'))::int as n,
                   count(distinct c.number) filter (where l.status in ('verified','confirmed'))::int as nv,
                   count(distinct c.number) filter (where l.status in ('verified','confirmed','inferred')
                                                    and c.state = any(%(s)s))::int as n_open
            from servicenow.case c
            cross join lateral intel.links_for('servicenow', c.number) l
            join jira.issue i on i.key = l.other_id
            where l.other_source = 'jira' and l.other_visible and l.link_type in ('references', 'fixed_by')
              and c.opened_at >= %(a)s and c.opened_at < %(b)s
            group by i.key, i.summary, i.status, i.fix_versions
            having count(distinct c.number) filter (where l.status in ('verified','confirmed','inferred')) > 0
            order by n desc, nv desc, i.key limit 10""",
                  {"s": list(OPEN_STATES), "a": since, "b": DEMO_NOW + timedelta(days=1)})
        out["top_issues"] = {"rows": [{"issue_key": r["key"], "summary": r["summary"], "status": r["status"],
                                       "fix_versions": r["fix_versions"] or [], "cases": r["n"], "verified": r["nv"],
                                       "open_cases": r["n_open"], "url": f"/records/jira/{r['key']}"} for r in rs],
                             "note": "Cases with a verified, confirmed or inferred link to the issue (stored link index)."}
    return jsonable(out)


__all__ = ["ListFilters", "apply_filters", "parse_filters", "list_cases_query", "trend_query", "flag_spikes",
           "trend_direction", "dashboard_query", "Forbidden", "ToolFailure"]
