"""Per-run read cache (context.ReadCache + mcp_tools.read_cache_interceptor): identical direct
reads within one run hit the source once; a new user turn reads live; never shared across users;
errors are never cached."""
from __future__ import annotations

import asyncio
import json

from mcp.types import CallToolResult, TextContent

from agent.context import ReadCache, RequestUser, RunStats, request_context
from agent.mcp_tools import read_cache_interceptor
from langchain_mcp_adapters.interceptors import MCPToolCallRequest
from tests.fakes import ai, tool_call
from tests.test_a2ui import surface
from tests.test_flow import make_client
from tests.test_thread_snapshot import answer_render_ui, run, user

GAPS = {"id": "gaps", "component": "Gaps", "items": []}


def _ok(text: str = '{"id": "CS0012345"}') -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)])


def test_cache_ttl_and_errors():
    now = [0.0]
    cache = ReadCache(ttl_s=60, clock=lambda: now[0])
    calls = []

    async def call():
        calls.append(1)
        return len(calls)

    async def go():
        assert await cache.get_or_call("k", call) == (1, False)
        assert await cache.get_or_call("k", call) == (1, True)
        now[0] = 61.0  # expired
        assert await cache.get_or_call("k", call) == (2, False)
        # a result the caller does not want kept (an error payload) is fetched again next time
        assert await cache.get_or_call("e", call, keep=lambda r: False) == (3, False)
        assert await cache.get_or_call("e", call, keep=lambda r: False) == (4, False)

        async def boom():
            raise RuntimeError("down")
        for _ in range(2):
            try:
                await cache.get_or_call("x", boom)
            except RuntimeError:
                pass
        assert "x" not in cache._entries

    asyncio.run(go())
    assert cache.hits == 1


def test_concurrent_identical_reads_share_one_request():
    cache = ReadCache()
    calls = []

    async def slow():
        calls.append(1)
        await asyncio.sleep(0.05)
        return "r"

    async def go():
        return await asyncio.gather(*(cache.get_or_call("k", slow) for _ in range(4)))

    results = asyncio.run(go())
    assert [r for r, _ in results] == ["r"] * 4 and len(calls) == 1


def _interceptor_calls(user_sub: str, stats: RunStats, requests: list[MCPToolCallRequest], result_for):
    served = []

    async def handler(req):
        served.append((req.server_name, req.name, json.dumps(req.args, sort_keys=True)))
        return result_for(req)

    async def go():
        with request_context("tok", RequestUser(sub=user_sub, email=None), stats):
            return [await read_cache_interceptor(r, handler) for r in requests]

    return asyncio.run(go()), served


def test_interceptor_caches_direct_reads_only_per_user_and_run():
    get_case = MCPToolCallRequest(name="get_case", args={"number": "CS0012345"}, server_name="servicenow")
    again = MCPToolCallRequest(name="get_case", args={"number": "CS0012345"}, server_name="servicenow")
    search = MCPToolCallRequest(name="search_cases", args={"query": "x"}, server_name="servicenow")
    stats = RunStats()
    results, served = _interceptor_calls("alice", stats, [get_case, again, search, search], lambda r: _ok())
    assert [s[1] for s in served] == ["get_case", "search_cases", "search_cases"]  # searches are never cached
    assert results[0] is not results[1] and results[0] == results[1]  # callers get their own copy
    assert stats.reads.hits == 1

    # another user (another request, another RunStats) never sees alice's entry
    _, served_bob = _interceptor_calls("bob", RunStats(), [get_case], lambda r: _ok())
    assert len(served_bob) == 1
    # even sharing a RunStats object by mistake, the key includes the user
    _, served_shared = _interceptor_calls("bob", stats, [get_case], lambda r: _ok())
    assert len(served_shared) == 1


def test_interceptor_does_not_cache_errors():
    req = MCPToolCallRequest(name="get_issue", args={"key": "PORT-4821"}, server_name="jira")
    down = _ok(json.dumps({"error": {"code": "source_unavailable", "message": "jira did not respond"}}))
    _, served = _interceptor_calls("alice", RunStats(), [req, req], lambda r: down)
    assert len(served) == 2
    flagged = CallToolResult(content=[TextContent(type="text", text="boom")], isError=True)
    _, served = _interceptor_calls("alice", RunStats(), [req, req], lambda r: flagged)
    assert len(served) == 2


def test_identical_reads_in_one_run_hit_the_source_once_and_next_turn_reads_live(fake_sources):
    ui = surface({"id": "t", "component": "Text", "text": "Case [1]"}, GAPS, sid="c-1")
    script = [
        # turn 1: the same case read three times (supervisor + a re-check), plus the issue twice
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"}), tool_call("jira_get_issue", {"key": "PORT-4821"})),
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"}), tool_call("jira_get_issue", {"key": "PORT-4821"})),
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"})),
        ai(tool_call("render_ui", ui)),
        # turn 2: status must be re-read live at the start of a new user turn
        ai(tool_call("servicenow_get_case", {"number": "CS0012345"})),
        ai(tool_call("render_ui", surface({"id": "t", "component": "Text", "text": "Still In Progress [1]"}, GAPS, sid="c-2"))),
    ]
    client, main, _ = make_client(fake_sources.url, script)
    fake_sources.reads.clear()  # the fake sources are shared by the whole session
    with client:
        _, msgs = run(client, "t-cache", [user("Tell me about CS0012345 and PORT-4821")])
        assert sorted(fake_sources.reads) == [("get_case", "CS0012345"), ("get_issue", "PORT-4821")]
        # every tool call still got its own result message (served from the cache)
        tool_results = [m for m in msgs if m.get("role") == "tool" and "CS0012345" in str(m.get("content"))]
        assert len(tool_results) >= 3
        run(client, "t-cache", [*answer_render_ui(msgs), user("Is it still in progress?")])
    assert fake_sources.reads.count(("get_case", "CS0012345")) == 2
