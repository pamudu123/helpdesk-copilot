"""Analytics: drill-down list, trend + spike rule, team-lead dashboard (all as the user, RLS)."""
from __future__ import annotations

import httpx
import pytest

from conftest import ADMIN, Caller

from sources.analytics import flag_spikes, trend_direction


def ids(result: dict) -> list:
    return [i["id"] for i in result["items"]]


# --- list_cases (MCP) -------------------------------------------------------------------------

async def test_list_cases_exact_and_rls(alice: Caller, bob: Caller):
    a = await alice.call("servicenow", "list_cases", filters={"product": "Portal"})
    assert a["total"] == 2 and set(ids(a)) == {"CS0012345", "CS0012300"}
    assert a["filters"] == {"product": "Portal"}
    assert all(i["url"].startswith("/records/servicenow/") for i in a["items"])
    # Bob also sees CUST-006; Alice never does
    b = await bob.call("servicenow", "list_cases", filters={"sla_breached": True})
    assert set(ids(b)) == {"CS0013001", "CS0012500"}
    assert ids(await alice.call("servicenow", "list_cases", filters={"sla_breached": True})) == ["CS0013001"]


async def test_list_cases_matches_aggregate(alice: Caller, bob: Caller):
    for caller in (alice, bob):
        agg = await caller.call("servicenow", "aggregate_cases", group_by=["product"], filters={"opened_after": "2026-09-01"})
        for row in agg["rows"]:
            lst = await caller.call("servicenow", "list_cases",
                                    filters={"opened_after": "2026-09-01", "product": row["group"]["product"]})
            assert lst["total"] == row["count"]


async def test_list_cases_dimensions_and_paging(alice: Caller, bob: Caller):
    m = await alice.call("servicenow", "list_cases", filters={"month": "2026-11"})
    assert ids(m) == ["CS0013001", "CS0012345"]  # newest first
    w = await bob.call("servicenow", "list_cases", filters={"week": "2026-11-26"})  # normalised to Monday 2026-11-23
    assert set(ids(w)) == {"CS0012345", "CS0012477"} and w["filters"]["week"] == "2026-11-23"
    o = await alice.call("servicenow", "list_cases", filters={"open_only": True})
    assert set(ids(o)) == {"CS0012345", "CS0013001"}
    t = await alice.call("servicenow", "list_cases", filters={"text": "session expiry"})
    assert ids(t) == ["CS0012345"]
    p1 = await alice.call("servicenow", "list_cases", limit=2)
    assert p1["total"] == 3 and len(p1["items"]) == 2 and p1["next_cursor"]
    p2 = await alice.call("servicenow", "list_cases", limit=2, cursor=p1["next_cursor"])
    assert len(p2["items"]) == 1 and p2["next_cursor"] is None
    bad = await alice.call("servicenow", "list_cases", filters={"month": "Nov"})
    assert bad["error"]["code"] == "bad_request"


async def test_aggregate_by_week(bob: Caller):
    r = await bob.call("servicenow", "aggregate_cases", group_by=["week"], filters={"opened_after": "2026-11-01"})
    assert {x["group"]["week"]: x["count"] for x in r["rows"]} == {"2026-11-23": 2, "2026-11-30": 1}


# --- REST drill-down --------------------------------------------------------------------------

def test_rest_analytics_cases(alice: Caller, bob: Caller, base_url):
    r = alice.post("/analytics/cases", {"filters": {"product": "Portal", "opened_after": "2026-09-01"}})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2 and {i["id"] for i in body["items"]} == {"CS0012345", "CS0012300"}
    assert bob.post("/analytics/cases", {"filters": {"customer_id": "CUST-006"}}).json()["total"] == 2
    assert alice.post("/analytics/cases", {"filters": {"customer_id": "CUST-006"}}).json()["total"] == 0
    assert alice.post("/analytics/cases", {"filters": {"opened_after": "yesterday"}}).status_code == 400
    assert alice.post("/analytics/cases", {"filters": {"nope": 1}}).status_code == 400
    assert alice.post("/analytics/cases", [1]).status_code == 400
    assert httpx.post(base_url + "/analytics/cases", json={"filters": {}}).status_code == 401


# --- trend ------------------------------------------------------------------------------------

def test_flag_spikes_rule():
    series = [2, 3, 2, 3, 2, 3, 2, 3, 12, 3]
    flags = flag_spikes(series)
    assert [f["spike"] for f in flags] == [False] * 8 + [True, False]
    assert flags[8]["baseline"] == 2.5 and flags[8]["threshold"] == 3.5
    assert flags[0]["baseline"] is None  # fewer than 4 prior buckets: no verdict
    # a flat zero series does not flag one or two cases (min delta 3)
    assert not any(f["spike"] for f in flag_spikes([0, 0, 0, 0, 0, 2]))
    assert flag_spikes([0, 0, 0, 0, 0, 3])[5]["spike"]
    # partial buckets are never flagged
    assert not flag_spikes([1, 1, 1, 1, 9], [False, False, False, False, True])[4]["spike"]
    assert trend_direction([1] * 8 + [4] * 4)["direction"] == "increasing"
    assert trend_direction([4] * 8 + [1] * 4)["direction"] == "decreasing"
    assert trend_direction([2] * 12)["direction"] == "flat"


async def test_case_trend(bob: Caller, alice: Caller, base_url):
    t = await bob.call("servicenow", "case_trend", bucket="month",
                       filters={"opened_after": "2026-08-01", "opened_before": "2026-12-01", "product": "Portal"})
    assert [(b["bucket"], b["count"]) for b in t["buckets"]] == [("2026-08", 0), ("2026-09", 1), ("2026-10", 0), ("2026-11", 2)]
    assert t["total"] == 3 and t["filters"]["product"] == "Portal"
    assert [(r["version"], r["bucket"]) for r in t["releases"]] == [("8.2.2", "2026-09")]
    assert "spike" in t["spike_rule"]
    a = await alice.call("servicenow", "case_trend", bucket="week", periods=8)
    # default window: the last 8 complete weeks before now (2026-12-02), so the week of 2026-11-30 is left out
    assert len(a["buckets"]) == 8 and a["buckets"][-1]["bucket"] == "2026-11-23" and not a["buckets"][-1].get("partial")
    assert sum(b["count"] for b in a["buckets"]) == 1 and a["window"]["to_exclusive"] == "2026-11-30"
    p = await alice.call("servicenow", "case_trend", bucket="week", filters={"opened_after": "2026-11-23", "opened_before": "2026-12-02"})
    assert [(b["bucket"], b["count"], b.get("partial", False)) for b in p["buckets"]] == [("2026-11-23", 1, False), ("2026-11-30", 1, True)]
    # Jira down: counts still come back, releases are not annotated
    hdr = {"X-Admin-Token": ADMIN}
    httpx.post(base_url + "/admin/state", json={"down": {"jira": True}}, headers=hdr)
    try:
        d = await alice.call("servicenow", "case_trend", bucket="month", filters={"product": "Portal"})
        assert d["releases"] == [] and "releases are not annotated" in d["coverage_note"]
    finally:
        httpx.post(base_url + "/admin/state", json={"down": {"jira": False}}, headers=hdr)


# --- dashboard --------------------------------------------------------------------------------

def test_dashboard_team_lead_only(alice: Caller, bob: Caller, carol: Caller, base_url):
    assert alice.get("/analytics/dashboard").status_code == 403
    assert bob.get("/analytics/dashboard").status_code == 403
    assert httpx.get(base_url + "/analytics/dashboard").status_code == 401
    r = carol.get("/analytics/dashboard?days=120")
    assert r.status_code == 200
    d = r.json()
    assert d["groups"] == ["Billing Support", "Portal Support"] and d["period"]["days"] == 120
    sla = {x["group"]: x for x in d["sla_by_group"]["rows"]}
    assert sla["Billing Support"]["breached"] == 1 and sla["Portal Support"]["cases"] == 2
    assert d["sla_by_group"]["drill"]["seriesFilters"]["breached"] == {"sla_breached": True}
    age = {x["age"]: x for x in d["backlog_age"]["rows"]}
    assert age["0-7 days"]["P1"] == 1 and age["0-7 days"]["P2"] == 1 and d["backlog_age"]["total"] == 2
    assert {x["priority"]: x["cases"] for x in d["by_priority"]["rows"]} == {"P1": 1, "P2": 1, "P3": 1}
    top = {x["issue_key"]: x for x in d["top_issues"]["rows"]}
    assert set(top) == {"PORT-4821"} and top["PORT-4821"]["cases"] == 2 and top["PORT-4821"]["verified"] == 1


def test_dashboard_drill_filters_are_exact(carol: Caller):
    """The drill spec the dashboard returns, applied per category, lists exactly the charted count."""
    d = carol.get("/analytics/dashboard?days=120").json()
    for row in d["backlog_age"]["rows"]:
        f = {**d["backlog_age"]["drill"]["categoryFilters"][row["age"]]}
        total = carol.post("/analytics/cases", {"filters": f}).json()["total"]
        assert total == sum(row[p] for p in ("P1", "P2", "P3", "P4"))
    for row in d["sla_by_group"]["rows"]:
        f = {**d["sla_by_group"]["drill"]["filters"], "assignment_group": row["group"], "sla_breached": True}
        assert carol.post("/analytics/cases", {"filters": f}).json()["total"] == row["breached"]


@pytest.mark.parametrize("server", ["servicenow"])
async def test_tools_registered(alice: Caller, server):
    async with alice.client(server) as c:
        names = {t.name for t in await c.list_tools()}
    assert {"list_cases", "case_trend"} <= names
