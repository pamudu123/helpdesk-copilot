"""Answer feedback: POST /feedback and the app.feedback RLS policies (CONTRACTS.md section 9b)."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import psycopg
import pytest

from conftest import Caller
from fixture_data import ALICE, BOB, TEST_DB_URL
from sources.rest import parse_feedback

MIGRATION = Path(__file__).resolve().parents[2] / "supabase" / "migrations" / "20261203000010_feedback.sql"


@pytest.fixture(scope="module", autouse=True)
def feedback_table(base_url):
    # sources_test may predate the migration; it is idempotent, so apply it here.
    with psycopg.connect(TEST_DB_URL, autocommit=True) as conn:
        conn.execute(MIGRATION.read_text(encoding="utf-8"))
        conn.execute("delete from app.feedback")


def as_user(conn: psycopg.Connection, sub: str) -> None:
    conn.execute("set local role authenticated")
    conn.execute("select set_config('request.jwt.claims', %s, true)", [json.dumps({"sub": sub, "role": "authenticated"})])


def body(**over):
    return {"thread_id": "t-1", "user_message_id": "m-1", "question": "hi", "rating": "up",
            "route": "quick", "duration_ms": 4200, **over}


def test_parse_feedback_validation():
    assert parse_feedback(None) == "expected a JSON object"
    assert "rating" in parse_feedback(body(rating="meh"))
    assert "required" in parse_feedback(body(thread_id=""))
    assert "reasons" in parse_feedback(body(rating="down", reasons=["rude"]))
    assert "route" in parse_feedback(body(route="slow"))
    assert "duration_ms" in parse_feedback(body(duration_ms=-1))
    ok = parse_feedback(body(rating="down", reasons=["other", "wrong_facts", "other"], comment="  x  ",
                             question="q" * 900))
    assert ok["reasons"] == ["wrong_facts", "other"] and ok["comment"] == "x" and len(ok["question"]) == 500
    # a thumbs up carries no reasons or comment
    up = parse_feedback(body(reasons=["wrong_facts"], comment="nice"))
    assert up["reasons"] == [] and up["comment"] is None


def test_feedback_requires_token(base_url):
    assert httpx.post(base_url + "/feedback", json=body()).status_code == 401


def test_feedback_upsert_one_rating_per_answer(alice: Caller):
    r = alice.post("/feedback", body())
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["rating"] == "up"
    r = alice.post("/feedback", body(rating="down", reasons=["wrong_citation"], comment="cites the wrong doc",
                                     question=None, route=None, duration_ms=None))
    assert r.status_code == 200, r.text
    assert r.json()["id"] == first["id"] and r.json()["rating"] == "down"
    assert alice.post("/feedback", body(rating="sideways")).status_code == 400
    with psycopg.connect(TEST_DB_URL) as conn:
        rows = conn.execute("""select user_id::text, rating, reasons, comment, question, route, duration_ms
                               from app.feedback where user_message_id = 'm-1'""").fetchall()
    # changed in place; question / route / duration kept from the first rating
    assert rows == [(ALICE, "down", ["wrong_citation"], "cites the wrong doc", "hi", "quick", 4200)]


def test_feedback_rls_own_rows_only(alice: Caller, bob: Caller):
    assert bob.post("/feedback", body(user_message_id="m-bob", rating="up", route="deep")).status_code == 200
    # Bob rating the same message id creates his own row, never touches Alice's
    assert bob.post("/feedback", body(rating="up")).status_code == 200
    with psycopg.connect(TEST_DB_URL) as conn:
        with conn.transaction():
            as_user(conn, ALICE)
            mine = conn.execute("select user_id::text, user_message_id, rating from app.feedback order by id").fetchall()
            assert {u for u, _, _ in mine} == {ALICE}
            assert ("m-1" in {m for _, m, _ in mine}) and ("m-bob" not in {m for _, m, _ in mine})
            # updating Bob's rows affects nothing
            cur = conn.execute("update app.feedback set rating = 'down' where user_id = %s", [BOB])
            assert cur.rowcount == 0
            summary = conn.execute("select route, total from app.feedback_summary").fetchall()
            assert summary == [("quick", 1)]   # security_invoker: only Alice's own rows
        # inserting a row for someone else is refused by RLS
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                as_user(conn, ALICE)
                conn.execute("""insert into app.feedback (user_id, thread_id, user_message_id, rating)
                                values (%s, 't', 'forged', 'up')""", [BOB])
        # user_id cannot be reassigned (no column privilege)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                as_user(conn, ALICE)
                conn.execute("update app.feedback set user_id = %s", [BOB])
        # no delete policy / privilege
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                as_user(conn, ALICE)
                conn.execute("delete from app.feedback")
        # the service connection sees the aggregate over everyone
        totals = dict(conn.execute("select route, total from app.feedback_summary").fetchall())
        assert totals == {"quick": 2, "deep": 1}
