"""End-to-end tests: real MCP client over streamable HTTP, real Postgres RLS (sources_test DB)."""
from __future__ import annotations

import httpx
import pytest

from conftest import ADMIN, Caller, mint

DENIED = "not_found_or_denied"


def ids(result: dict) -> list:
    return [i["id"] for i in result["items"]]


# --- auth -------------------------------------------------------------------------------------

def test_health_needs_no_token(base_url):
    r = httpx.get(base_url + "/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["servers"]) == {"servicenow", "jira", "sharepoint", "history"}


@pytest.mark.parametrize("path", ["/servicenow/mcp", "/jira/mcp", "/sharepoint/mcp", "/history/mcp"])
def test_mcp_requires_token(base_url, path):
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    hdrs = {"Accept": "application/json, text/event-stream"}
    assert httpx.post(base_url + path, json=init, headers=hdrs).status_code == 401
    bad = mint("alice", secret="wrong-secret-wrong-secret-wrong-secret-xx")
    assert httpx.post(base_url + path, json=init, headers={**hdrs, "Authorization": f"Bearer {bad}"}).status_code == 401
    expired = mint("alice", exp=1)
    assert httpx.post(base_url + path, json=init, headers={**hdrs, "Authorization": f"Bearer {expired}"}).status_code == 401
    wrong_aud = mint("alice", aud="anon")
    assert httpx.post(base_url + path, json=init, headers={**hdrs, "Authorization": f"Bearer {wrong_aud}"}).status_code == 401


def test_rest_requires_token(base_url):
    assert httpx.get(base_url + "/records/servicenow/CS0012345").status_code == 401
    assert httpx.post(base_url + "/links/1/review", json={"decision": "confirmed"}).status_code == 401


async def test_tool_lists(alice: Caller):
    expected = {
        "servicenow": {"get_case", "get_case_notes", "search_cases", "aggregate_cases", "check_access", "sla_risk",
                       "list_cases", "case_trend"},
        "jira": {"get_issue", "search_issues", "get_issue_links", "check_access"},
        "sharepoint": {"search_documents", "get_document", "check_access"},
        "history": {"search_all", "find_similar_cases", "get_links", "cross_source_stats"},
    }
    for server, names in expected.items():
        async with alice.client(server) as c:
            tools = await c.list_tools()
        assert {t.name for t in tools} == names
        assert all(t.annotations and t.annotations.read_only_hint for t in tools)


# --- servicenow -------------------------------------------------------------------------------

async def test_get_case_rls(alice, bob):
    a = await alice.call("servicenow", "get_case", number="CS0012345")
    assert a["id"] == "CS0012345" and a["url"] == "/records/servicenow/CS0012345"
    assert a["fields"]["customer_id"] == "CUST-001"
    assert a["fields"]["journal_counts"] == {"comment": 1, "work_note": 1}   # restricted note hidden
    assert a["updated_at"].endswith("Z")
    b = await bob.call("servicenow", "get_case", number="CS0012345")
    assert b["fields"]["journal_counts"] == {"comment": 1, "work_note": 2}

    denied = await alice.call("servicenow", "get_case", number="CS0012477")
    missing = await alice.call("servicenow", "get_case", number="CS9999999")
    assert denied == missing == {"error": {"code": DENIED, "message": "case not found or not accessible"}}
    assert (await bob.call("servicenow", "get_case", number="cs0012477"))["fields"]["customer_id"] == "CUST-006"


async def test_case_notes_restricted(alice, bob):
    a = await alice.call("servicenow", "get_case_notes", number="CS0012345")
    b = await bob.call("servicenow", "get_case_notes", number="CS0012345")
    assert len(a["items"]) == 2 and len(b["items"]) == 3
    assert not any(i["fields"]["restricted"] for i in a["items"])
    assert all(i["record_type"] == "journal" and i["id"] == "CS0012345" for i in b["items"])
    times = [i["updated_at"] for i in b["items"]]
    assert times == sorted(times)
    comments = await bob.call("servicenow", "get_case_notes", number="CS0012345", include_work_notes=False)
    assert [i["fields"]["kind"] for i in comments["items"]] == ["comment"]
    page1 = await bob.call("servicenow", "get_case_notes", number="CS0012345", limit=2)
    assert len(page1["items"]) == 2 and page1["truncated"] and page1["next_cursor"]
    page2 = await bob.call("servicenow", "get_case_notes", number="CS0012345", limit=2, cursor=page1["next_cursor"])
    assert len(page2["items"]) == 1 and page2["next_cursor"] is None
    assert (await alice.call("servicenow", "get_case_notes", number="CS0012477"))["error"]["code"] == DENIED


async def test_search_cases(alice, bob):
    a = await alice.call("servicenow", "search_cases", query="session")
    b = await bob.call("servicenow", "search_cases", query="session")
    assert "CS0012477" not in ids(a) and "CS0012345" in ids(a)
    assert "CS0012477" in ids(b)
    assert a["total"] == len(a["items"])
    # Journal keyword hit (Jira key in a work note)
    j = await alice.call("servicenow", "search_cases", query="PORT-4821")
    assert ids(j) == ["CS0012345"] and j["items"][0]["fields"]["matched_in"] == ["journal"]
    # Restricted note text is not searchable for Alice
    # (the relaxed retry may find other visible cases with one of the words, never the restricted note)
    sec = await alice.call("servicenow", "search_cases", query="security review")
    assert "CS0012345" not in ids(sec) and ids(sec) == ["CS0013001"]
    assert ids(await bob.call("servicenow", "search_cases", query="security review")) == ["CS0012345"]
    # Filters, empty query, keyword-only (different wording misses)
    f = await bob.call("servicenow", "search_cases", query="", product="billing", state="Resolved")
    assert ids(f) == ["CS0012500"]
    # No exact match: retried with any of the words, and the note says so
    loose = await alice.call("servicenow", "search_cases", query="logged out idle")
    assert "CS0012345" in ids(loose) and "any of these words" in loose["coverage_note"]
    for item in a["items"]:
        assert len(item["excerpt"]) <= 600
        assert set(item) == {"source", "record_type", "id", "title", "url", "updated_at", "excerpt", "fields"}
    bad = await alice.call("servicenow", "search_cases", query="x", opened_after="last week")
    assert bad["error"]["code"] == "bad_request"


async def test_aggregate_cases(alice, bob, carol):
    a = await alice.call("servicenow", "aggregate_cases", group_by=["product"])
    assert a["total"] == 3
    assert {r["group"]["product"]: r["count"] for r in a["rows"]} == {"Portal": 2, "Billing": 1}
    b = await bob.call("servicenow", "aggregate_cases", group_by=["customer_id", "product"])
    assert b["total"] == 5
    assert {(r["group"]["customer_id"], r["group"]["product"]): r["count"] for r in b["rows"]} == {
        ("CUST-001", "Portal"): 2, ("CUST-001", "Billing"): 1, ("CUST-006", "Portal"): 1, ("CUST-006", "Billing"): 1}
    s = await bob.call("servicenow", "aggregate_cases", group_by=["month"], filters={"sla_breached": True})
    assert s["total"] == 2 and [r["group"]["month"] for r in s["rows"]] == ["2026-10", "2026-11"]
    assert s["filters"] == {"sla_breached": True}
    none = await alice.call("servicenow", "aggregate_cases", group_by=[], filters={"opened_after": "2026-11-01"})
    assert none["total"] == 2 and none["rows"] == [{"group": {}, "count": 2}]
    c = await carol.call("servicenow", "aggregate_cases", group_by=["state"])
    assert c["total"] == 3
    # group_by is whitelisted by the schema: injection attempts are rejected
    async with alice.client("servicenow") as cl:
        res = await cl.call_tool("aggregate_cases", {"group_by": ["product; drop table servicenow.case"]}, raise_on_error=False)
    assert res.is_error
    bad = await alice.call("servicenow", "aggregate_cases", group_by=["product"], filters={"opened_before": "nope"})
    assert bad["error"]["code"] == "bad_request"


async def test_check_access_cases(alice, bob):
    a = await alice.call("servicenow", "check_access", numbers=["CS0012345", "CS0012477", "CS0000000", "CS0012345"])
    assert a == {"accessible": ["CS0012345"], "denied": ["CS0012477", "CS0000000"]}
    b = await bob.call("servicenow", "check_access", numbers=["CS0012345", "CS0012477", "CS0000000"])
    assert b == {"accessible": ["CS0012345", "CS0012477"], "denied": ["CS0000000"]}


# --- jira -------------------------------------------------------------------------------------

async def test_jira_rls(alice, bob):
    a = await alice.call("jira", "get_issue", key="PORT-4821")
    assert a["fields"]["status"] == "In Review"
    assert a["fields"]["fix_version_details"] == [{"name": "8.2.3", "release_date": "2026-12-15", "released": False}]
    assert a["fields"]["comment_count"] == 2 and len(a["fields"]["comments"]) == 2
    assert [l["key"] for l in a["fields"]["links"]] == ["PORT-4700"]           # SEC-207 hidden
    b = await bob.call("jira", "get_issue", key="PORT-4821")
    assert sorted(l["key"] for l in b["fields"]["links"]) == ["PORT-4700", "SEC-207"]

    assert (await alice.call("jira", "get_issue", key="SEC-207"))["error"]["code"] == DENIED
    assert (await alice.call("jira", "get_issue", key="NOPE-1"))["error"]["code"] == DENIED
    assert (await bob.call("jira", "get_issue", key="SEC-207"))["id"] == "SEC-207"

    sa = await alice.call("jira", "search_issues", text="token")
    sb = await bob.call("jira", "search_issues", text="token")
    assert "SEC-207" not in ids(sa) and "SEC-207" in ids(sb)
    assert ids(await alice.call("jira", "search_issues", text="PORT-4700")) == ["PORT-4700"]
    assert ids(await bob.call("jira", "search_issues", fix_version="8.2.3")) == ["PORT-4821"]
    # A quoted phrase that is not verbatim in the text falls back to the same words unquoted
    ph = await alice.call("jira", "search_issues", text='"refresh token idle"')
    assert ids(ph)[0] == "PORT-4821" and "not as an exact phrase" in ph["coverage_note"]
    exact = await alice.call("jira", "search_issues", text='"refresh token rejected"')
    assert ids(exact) == ["PORT-4821"] and not exact.get("coverage_note")
    # Relaxation never reaches records the user cannot see
    assert "SEC-207" not in ids(await alice.call("jira", "search_issues", text='"token zzzz"'))

    la = await alice.call("jira", "get_issue_links", key="PORT-4821")
    assert ids(la) == ["PORT-4700"] and la["items"][0]["fields"]["relation"] == "PORT-4821 relates to PORT-4700"
    assert (await alice.call("jira", "get_issue_links", key="SEC-207"))["error"]["code"] == DENIED
    assert await alice.call("jira", "check_access", keys=["PORT-4821", "SEC-207"]) == {
        "accessible": ["PORT-4821"], "denied": ["SEC-207"]}


# --- sharepoint -------------------------------------------------------------------------------

async def test_sharepoint_rls(alice, bob):
    sa = await alice.call("sharepoint", "search_documents", query="token OR session")
    sb = await bob.call("sharepoint", "search_documents", query="token OR session")
    assert "DOC-0099" not in ids(sa) and "DOC-0100" not in ids(sa)
    assert {"DOC-0099", "DOC-0100"} <= set(ids(sb))
    assert (await alice.call("sharepoint", "get_document", id="DOC-0099"))["error"]["code"] == DENIED
    assert (await alice.call("sharepoint", "get_document", id="DOC-0100"))["error"]["code"] == DENIED
    assert (await bob.call("sharepoint", "get_document", id="DOC-0099"))["id"] == "DOC-0099"

    d = await alice.call("sharepoint", "get_document", id="DOC-0042", max_chars=1000)
    assert d["fields"]["has_more"] and len(d["fields"]["content"]) == 1000
    assert "Idle timeout workaround" in d["fields"]["content"]
    d2 = await alice.call("sharepoint", "get_document", id="DOC-0042", offset=d["fields"]["next_offset"], max_chars=20000)
    assert not d2["fields"]["has_more"]
    assert await alice.call("sharepoint", "check_access", ids=["DOC-0042", "DOC-0099", "DOC-0100"]) == {
        "accessible": ["DOC-0042"], "denied": ["DOC-0099", "DOC-0100"]}


# --- history ----------------------------------------------------------------------------------

async def test_history_search_redaction(alice, bob):
    a = await alice.call("history", "search_all", query="field staff session ends and re-login fails", k=20)
    redacted = [i for i in a["items"] if i["fields"].get("redacted")]
    assert redacted, "expected a redacted cross-customer case"
    for i in redacted:
        assert i["id"] is None and i["url"] is None and "chunk_id" not in i["fields"]
        assert "CS0012477" not in str(i) and "CUST-006" not in str(i)
    visible_ids = {i["id"] for i in a["items"] if not i["fields"]["redacted"]}
    assert not visible_ids & {"CS0012477", "CS0012500", "SEC-207", "DOC-0099", "DOC-0100"}
    b = await bob.call("history", "search_all", query="field staff session ends and re-login fails", k=20)
    assert "CS0012477" in ids(b)
    assert not any(i["fields"].get("redacted") for i in b["items"])
    # Journal chunk resolves to the citable case number
    j = await alice.call("history", "search_all", query="refresh token rejected", sources=["servicenow"])
    assert all(i["source"] == "servicenow" for i in j["items"])
    assert "CS0012345" in ids(j)


async def test_history_embedding_fallback(alice, base_url):
    from sources.embedding import EmbeddingUnavailable
    from sources.runtime import rt

    def boom(_text):
        raise EmbeddingUnavailable("test")

    rt().embedder.set_override(boom)
    try:
        r = await alice.call("history", "search_all", query="refresh token")
    finally:
        from sources.embedding import fake_embed
        rt().embedder.set_override(fake_embed)
    assert "Semantic search was unavailable" in r["coverage_note"]
    assert r["items"] and all(i["fields"]["vector_rank"] is None for i in r["items"])


async def test_similar_cases(alice, bob):
    a = await alice.call("history", "find_similar_cases", case_number="CS0012345", k=10)
    assert all(i["id"] != "CS0012345" for i in a["items"])
    assert any(i["fields"]["redacted"] for i in a["items"])
    assert all("similarity" in i["fields"] for i in a["items"])
    assert not any(i["id"] in ("CS0012477", "CS0012500") for i in a["items"])
    only_mine = await alice.call("history", "find_similar_cases", case_number="CS0012345", include_other_customers=False)
    assert not any(i["fields"]["redacted"] for i in only_mine["items"])
    b = await bob.call("history", "find_similar_cases", case_number="CS0012345")
    assert "CS0012477" in ids(b)
    assert (await alice.call("history", "find_similar_cases", case_number="CS0012477"))["error"]["code"] == DENIED


async def test_links_and_stats(alice, bob):
    la = await alice.call("history", "get_links", source="servicenow", id="CS0012345")
    by = {i["id"]: i for i in la["items"]}
    assert by["PORT-4821"]["fields"]["status"] == "verified"
    assert by["DOC-0042"]["fields"]["status"] == "candidate"
    assert by["PORT-4821"]["record_type"] == "link" and by["PORT-4821"]["url"] == "/records/jira/PORT-4821"
    assert (await alice.call("history", "get_links", source="jira", id="SEC-207"))["error"]["code"] == DENIED
    # Alice sees only her cases linking to PORT-4821; the CUST-006 case is not counted or shown
    lj = await alice.call("history", "get_links", source="jira", id="PORT-4821")
    assert set(ids(lj)) == {"CS0012345", "CS0012300"}

    sa = await alice.call("history", "cross_source_stats", stat="cases_by_linked_issue")
    rows_a = {r["group"]["issue_key"]: r for r in sa["rows"]}
    assert rows_a["PORT-4821"]["count"] == 2 and rows_a["PORT-4821"]["verified_count"] == 1
    assert "SEC-207" not in rows_a
    assert rows_a["PORT-4700"]["count"] == 0 and rows_a["PORT-4700"]["candidate_count"] == 1
    sb = await bob.call("history", "cross_source_stats", stat="cases_by_linked_issue")
    rows_b = {r["group"]["issue_key"]: r for r in sb["rows"]}
    assert rows_b["PORT-4821"]["count"] == 3 and rows_b["SEC-207"]["count"] == 1
    fv = await alice.call("history", "cross_source_stats", stat="cases_by_fix_version", product="Portal")
    rows_fv = {r["group"]["fix_version"]: r for r in fv["rows"]}
    assert rows_fv["8.2.3"]["count"] == 2 and rows_fv["8.2.3"]["group"]["release_date"] == "2026-12-15"
    late = await alice.call("history", "cross_source_stats", stat="cases_by_linked_issue", opened_after="2026-11-01")
    assert {r["group"]["issue_key"]: r["count"] for r in late["rows"]} == {"PORT-4821": 1}


# --- REST -------------------------------------------------------------------------------------

def test_records_endpoint(alice, bob):
    r = alice.get("/records/servicenow/CS0012345")
    assert r.status_code == 200
    body = r.json()
    assert body["record"]["number"] == "CS0012345" and len(body["journal"]) == 2
    assert {l["id"] for l in body["links"]} == {"PORT-4821", "DOC-0042"}
    assert len(bob.get("/records/servicenow/CS0012345").json()["journal"]) == 3
    assert alice.get("/records/servicenow/CS0012477").status_code == 404
    assert alice.get("/records/servicenow/CS9999999").status_code == 404
    assert alice.get("/records/jira/SEC-207").status_code == 404
    issue = bob.get("/records/jira/PORT-4821").json()
    assert len(issue["comments"]) == 2 and {l["key"] for l in issue["issue_links"]} == {"PORT-4700", "SEC-207"}
    doc = alice.get("/records/sharepoint/DOC-0042").json()
    assert doc["record"]["content"].startswith("# Authentication Runbook")
    assert alice.get("/records/sharepoint/DOC-0099").status_code == 404
    assert alice.get("/records/other/X").status_code == 404


async def test_link_review(alice, bob):
    links = (await bob.call("history", "get_links", source="servicenow", id="CS0013001"))["items"]
    sec_link = links[0]["fields"]["link_id"]
    assert alice.post(f"/links/{sec_link}/review", {"decision": "confirmed"}).status_code == 404   # cannot see SEC-207
    assert alice.post("/links/999999/review", {"decision": "confirmed"}).status_code == 404
    assert alice.post(f"/links/{sec_link}/review", {"decision": "maybe"}).status_code == 400

    cand = next(i for i in (await alice.call("history", "get_links", source="servicenow", id="CS0012345"))["items"]
                if i["id"] == "DOC-0042")
    r = alice.post(f"/links/{cand['fields']['link_id']}/review", {"decision": "confirmed"})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    after = (await alice.call("history", "get_links", source="servicenow", id="CS0012345"))["items"]
    assert next(i for i in after if i["id"] == "DOC-0042")["fields"]["status"] == "confirmed"


async def test_down_switch(base_url, alice):
    url = base_url + "/admin/state"
    assert httpx.get(url).status_code == 401
    assert httpx.post(url, json={"down": {"sharepoint": True}}, headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert httpx.post(url, json={"down": {"nope": True}}, headers={"X-Admin-Token": ADMIN}).status_code == 400
    r = httpx.post(url, json={"down": {"sharepoint": True}}, headers={"X-Admin-Token": ADMIN})
    assert r.status_code == 200 and r.json()["servers"]["sharepoint"] == "down"
    try:
        assert httpx.get(base_url + "/health").json()["servers"]["sharepoint"] == "down"
        for tool, args in (("search_documents", {"query": "runbook"}), ("get_document", {"id": "DOC-0042"}),
                           ("check_access", {"ids": ["DOC-0042"]})):
            res = await alice.call("sharepoint", tool, **args)
            assert res["error"]["code"] == "source_unavailable"
        assert (await alice.call("jira", "get_issue", key="PORT-4821"))["id"] == "PORT-4821"   # others unaffected
    finally:
        httpx.post(url, json={"down": {"sharepoint": False}}, headers={"X-Admin-Token": ADMIN})
    assert httpx.get(url, headers={"X-Admin-Token": ADMIN}).json()["servers"]["sharepoint"] == "up"
    assert (await alice.call("sharepoint", "get_document", id="DOC-0042"))["id"] == "DOC-0042"


async def test_token_reaches_tools_per_request(base_url):
    """Same server, alternating users: each call sees only its own token's entitlements."""
    a, b = Caller(base_url, mint("alice")), Caller(base_url, mint("bob"))
    for _ in range(2):
        assert (await a.call("servicenow", "get_case", number="CS0012477"))["error"]["code"] == DENIED
        assert (await b.call("servicenow", "get_case", number="CS0012477"))["id"] == "CS0012477"
