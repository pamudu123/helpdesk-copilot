"""Database tests against the indexer's private test database (never `app`). Embeddings are faked."""
import json
import os

import psycopg
import pytest

import fixture

DSN = os.environ["INDEXER_TEST_DSN"]
assert not DSN.rstrip("/").endswith("/app"), "tests must not run against the shared app database"


@pytest.fixture(scope="module")
def db():
    try:
        conn = psycopg.connect(DSN)
    except Exception as e:  # pragma: no cover
        pytest.skip(f"test database not reachable: {e}")
    fixture.seed(conn)
    yield conn
    conn.close()


def test_fake_embedding_is_used(monkeypatch):
    from indexer import common

    def boom(*a, **k):
        raise AssertionError("embedding API must not be called in tests")
    monkeypatch.setattr(common, "_embed_request", boom)
    v = common.embed_texts(["hello world", "hello world"])
    assert len(v[0]) == 1536 and v[0] == v[1]


def test_index_idempotent_and_incremental(db):
    from indexer import index
    r1 = index.run(quiet=True)
    assert r1["embedded"] == r1["chunks_total"] > 0
    r2 = index.run(quiet=True)
    assert r2["embedded"] == 0 and r2["unchanged_skipped"] == r1["chunks_total"]
    with db.cursor() as cur:
        cur.execute("update servicenow.case set resolution_notes = 'Changed text' where number = 'CS0012101'")
    db.commit()
    r3 = index.run(quiet=True)
    assert r3["embedded"] == 1


def test_restricted_notes_not_indexed_and_masked(db):
    with db.cursor() as cur:
        cur.execute("select count(*) from intel.chunk where content like '%RESTRICTED%'")
        assert cur.fetchone()[0] == 0
        cur.execute("select string_agg(content, ' ') from intel.chunk")
        allc = cur.fetchone()[0]
        assert "jane.porter@" not in allc and "7946" not in allc and "Jane Porter" not in allc
        assert "AUTH-401" in allc
        cur.execute("select public_summary from intel.chunk where record_id = 'CS0012477' and record_type = 'case'")
        assert "Meridian" not in cur.fetchone()[0]


def test_link_never_overwrites_user_feedback(db):
    from indexer import link
    link.run(tune_thresholds=False, quiet=True)
    with db.cursor() as cur:
        cur.execute("select link_id from intel.record_link where from_id = 'CS0012345' and to_id = 'PORT-4821'")
        lid_confirm = cur.fetchone()[0]
        cur.execute("update intel.record_link set status = 'confirmed', confidence = 0.123, evidence = %s "
                    "where link_id = %s", (json.dumps({"x": 1}), lid_confirm))
        cur.execute("select link_id from intel.record_link where status in ('inferred', 'candidate') limit 1")
        lid_reject = cur.fetchone()[0]
        cur.execute("update intel.record_link set status = 'rejected' where link_id = %s", (lid_reject,))
        # a user-created link the pipeline would never produce must survive too
        cur.execute("""insert into intel.record_link (from_source, from_id, to_source, to_id, link_type, status,
                       confidence, method, pipeline_ver) values ('servicenow', 'CS0010777', 'jira', 'PORT-4700',
                       'references', 'confirmed', 1, 'user', 'ui')""")
    db.commit()
    link.run(tune_thresholds=False, quiet=True)
    with db.cursor() as cur:
        cur.execute("select status, confidence, evidence from intel.record_link where link_id = %s", (lid_confirm,))
        st, conf, ev = cur.fetchone()
        assert st == "confirmed" and float(conf) == 0.123 and ev == {"x": 1}
        cur.execute("select status from intel.record_link where link_id = %s", (lid_reject,))
        assert cur.fetchone()[0] == "rejected"
        cur.execute("select count(*) from intel.record_link where from_id = 'CS0010777' and to_id = 'PORT-4700'")
        assert cur.fetchone()[0] == 1


def test_explicit_links_are_verified_with_evidence(db):
    with db.cursor() as cur:
        cur.execute("""select status, method, evidence from intel.record_link
                       where from_id = 'CS0013001' and to_id = 'SEC-207'""")
        st, method, ev = cur.fetchone()
        assert st == "verified" and method == "explicit"
        assert "SEC-207" in ev["matches"][0]["span"] and ev["matches"][0]["location"]["field"] == "work_note"
