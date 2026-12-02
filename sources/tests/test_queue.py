"""My queue, SLA risk flags and watched Jira issues (CONTRACTS.md section 8b)."""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from conftest import ADMIN
from sources.sla import fmt_duration, score_case

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
# Pin the clock the queue endpoint uses (read per request) so ordering does not depend on today.
os.environ["SLA_NOW"] = "2026-12-02T08:00:00Z"


def case(priority="P2", due_in_h=48.0, idle_h=1.0, breached=False):
    return {"priority": priority, "sla_due_at": NOW + timedelta(hours=due_in_h), "sla_breached": breached,
            "opened_at": NOW - timedelta(hours=24), "updated_at": NOW - timedelta(hours=idle_h)}


# --- scoring (pure) ---------------------------------------------------------------------------

def test_fmt_duration():
    assert fmt_duration(2.3) == "2h"
    assert fmt_duration(26.9) == "26h"
    assert fmt_duration(50) == "2d 2h"
    assert fmt_duration(-0.5) == "30m"


def test_score_low_when_plenty_of_time():
    r = score_case(case(due_in_h=60), NOW)
    assert r["level"] == "low" and r["reasons"] == []
    assert r["hours_left"] == 60 and r["target_hours"] == 72


def test_score_due_soon_and_stale_and_waiting():
    r = score_case(case(due_in_h=2.2, idle_h=26.5), NOW, linked_open=[{"key": "PORT-4821", "status": "In Review"}])
    labels = [x["label"] for x in r["reasons"]]
    assert labels == ["2h left", "No update for 26h", "Waiting on PORT-4821"]
    assert r["score"] == 10 + 45 + 15 + 10 and r["level"] == "high"
    assert r["reasons"][2]["issue_key"] == "PORT-4821"


def test_score_breached_and_reopened_capped():
    r = score_case(case(priority="P1", due_in_h=-5, idle_h=30, breached=True), NOW,
                   linked_open=[{"key": "BILL-1", "status": "Open"}], reopened=True)
    assert r["reasons"][0] == {"kind": "sla_breached", "label": "SLA breached 5h ago", "tone": "red"}
    assert "Reopened" in [x["label"] for x in r["reasons"]]
    assert r["score"] == 100 and r["level"] == "high"


def test_score_thresholds_follow_priority_target():
    # 20h left is 28% of a P2 target (72h) -> slate band; 20h of a P4 target (240h) -> 8% -> red.
    assert score_case(case("P2", due_in_h=20), NOW)["reasons"][0]["tone"] == "slate"
    assert score_case(case("P4", due_in_h=20), NOW)["reasons"][0]["tone"] == "red"
    # P1 goes stale after 8h, P4 only after 72h
    assert any(x["kind"] == "stale" for x in score_case(case("P1", due_in_h=20, idle_h=9), NOW)["reasons"])
    assert not any(x["kind"] == "stale" for x in score_case(case("P4", due_in_h=200, idle_h=9), NOW)["reasons"])


# --- /queue (RLS) -----------------------------------------------------------------------------

def test_queue_requires_token(base_url):
    assert httpx.get(base_url + "/queue").status_code == 401
    assert httpx.get(base_url + "/watches").status_code == 401


def test_queue_alice(alice):
    data = alice.get("/queue").json()
    assert [i["number"] for i in data["items"]] == ["CS0012345"]  # CS0012477 is CUST-006: not visible
    item = data["items"][0]
    assert item["url"] == "/records/servicenow/CS0012345"
    assert "Waiting on PORT-4821" in [r["label"] for r in item["risk"]["reasons"]]
    assert data["user"]["groups"] == ["Portal Support"]
    assert data["by_priority"] == {"P1": 0, "P2": 1, "P3": 0, "P4": 0}


def test_queue_carol_hides_restricted_issue(carol):
    data = carol.get("/queue").json()
    nums = [i["number"] for i in data["items"]]
    assert set(nums) == {"CS0012345", "CS0013001"}
    assert nums[0] == "CS0013001"  # P1, breached -> highest risk first
    p1 = data["items"][0]
    labels = [r["label"] for r in p1["risk"]["reasons"]]
    assert any(lbl.startswith("SLA breached") for lbl in labels)
    assert not any("SEC-207" in lbl for lbl in labels)  # Carol cannot see SEC


def test_queue_bob_scopes(bob):
    assert bob.get("/queue").json()["items"] == []  # Engineering group has no cases in the fixture
    visible = bob.get("/queue?scope=visible").json()
    nums = {i["number"] for i in visible["items"]}
    assert nums == {"CS0012345", "CS0013001", "CS0012477"}
    p1 = next(i for i in visible["items"] if i["number"] == "CS0013001")
    assert "Waiting on SEC-207" in [r["label"] for r in p1["risk"]["reasons"]]
    assert bob.get("/queue?scope=bogus").status_code == 400


async def test_sla_risk_tool(alice, carol, bob):
    res = await alice.call("servicenow", "sla_risk")
    assert [i["id"] for i in res["items"]] == ["CS0012345"]
    item = res["items"][0]
    assert item["source"] == "servicenow" and item["record_type"] == "case"
    assert item["fields"]["risk"]["level"] in ("low", "medium", "high")
    assert "Waiting on PORT-4821" in item["excerpt"]

    res = await carol.call("servicenow", "sla_risk", min_level="high")
    assert all(i["fields"]["risk"]["level"] == "high" for i in res["items"])
    assert "CS0013001" in [i["id"] for i in res["items"]]
    assert "SEC-207" not in str(res)

    res = await bob.call("servicenow", "sla_risk", scope="visible", limit=1)
    assert len(res["items"]) == 1 and res["truncated"] is True and res["total"] == 3


async def test_sla_risk_down_switch(base_url, alice):
    hdr = {"X-Admin-Token": ADMIN}
    httpx.post(base_url + "/admin/state", json={"down": {"servicenow": True}}, headers=hdr)
    try:
        res = await alice.call("servicenow", "sla_risk")
        assert res["error"]["code"] == "source_unavailable"
        assert alice.get("/queue").status_code == 503
    finally:
        httpx.post(base_url + "/admin/state", json={"down": {"servicenow": False}}, headers=hdr)


# --- watches ----------------------------------------------------------------------------------

def _delete(caller, path):
    return httpx.delete(caller.base_url + path, headers={"Authorization": f"Bearer {caller.token}"}, timeout=10)


def _admin_jira(base_url, key, body, token=ADMIN):
    return httpx.post(f"{base_url}/admin/jira/{key}", json=body, headers={"X-Admin-Token": token}, timeout=10)


def test_watch_lifecycle(base_url, alice, bob):
    assert alice.post("/watches", {"issue_key": "port-4821"}).json()["seen"] == {
        "status": "In Review", "fix_versions": ["8.2.3"], "release_date": "2026-12-15"}
    data = alice.get("/watches").json()
    assert [w["issue_key"] for w in data["items"]] == ["PORT-4821"]
    assert data["items"][0]["changed"] is False and data["changed"] == 0
    assert data["items"][0]["title"] == "Refresh token rejected after idle timeout"

    # Demo control: the fix slips to another version -> "changed since you watched"
    try:
        r = _admin_jira(base_url, "PORT-4821", {"fix_versions": ["8.2.2"]})
        assert r.status_code == 200 and r.json()["modified"] is True
        w = alice.get("/watches").json()["items"][0]
        assert w["changed"] is True
        by = {c["field"]: c for c in w["changes"]}
        assert by["fix_versions"]["before"] == "8.2.3" and by["fix_versions"]["after"] == "8.2.2"
        assert by["release_date"]["before"] == "2026-12-15" and by["release_date"]["after"] == "2026-09-10"
        assert "status" not in by

        # Mark as seen = watch again: snapshot refreshed, no longer changed
        alice.post("/watches", {"issue_key": "PORT-4821"})
        assert alice.get("/watches").json()["items"][0]["changed"] is False
    finally:
        r = _admin_jira(base_url, "PORT-4821", {"reset": True})
        assert r.json()["issue"]["fix_versions"] == ["8.2.3"] and r.json()["modified"] is False
    assert alice.get("/watches").json()["items"][0]["changed"] is True  # back to 8.2.3 vs seen 8.2.2

    # Watches are per user
    assert bob.get("/watches").json()["items"] == []
    r = _delete(alice, "/watches/PORT-4821")
    assert r.status_code == 200 and r.json()["removed"] is True
    assert alice.get("/watches").json()["items"] == []


def test_watch_rls_and_validation(alice, bob):
    assert alice.post("/watches", {"issue_key": "SEC-207"}).status_code == 404  # same as not found
    assert alice.post("/watches", {"issue_key": "PORT-9999"}).status_code == 404
    assert alice.post("/watches", {"issue_key": "not a key"}).status_code == 400
    assert alice.post("/watches", {}).status_code == 400
    assert bob.post("/watches", {"issue_key": "SEC-207"}).status_code == 200
    assert [w["issue_key"] for w in bob.get("/watches").json()["items"]] == ["SEC-207"]
    assert alice.get("/watches").json()["items"] == []
    _delete(bob, "/watches/SEC-207")


def test_admin_jira_requires_token(base_url):
    assert _admin_jira(base_url, "PORT-4821", {"fix_versions": ["9.9"]}, token="wrong").status_code == 401
    assert httpx.get(base_url + "/admin/jira").status_code == 401
    assert _admin_jira(base_url, "PORT-4821", {"fix_versions": "8.2.4"}).status_code == 400
    assert _admin_jira(base_url, "PORT-0000", {"status": "Done"}).status_code == 404
    assert httpx.get(base_url + "/admin/jira", headers={"X-Admin-Token": ADMIN}).json() == {"modified": []}


@pytest.mark.parametrize("path", ["/queue", "/watches"])
def test_bad_token_rejected(base_url, path):
    assert httpx.get(base_url + path, headers={"Authorization": "Bearer nope"}).status_code == 401
