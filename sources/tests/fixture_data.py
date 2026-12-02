"""Small deterministic fixture for the sources_test database (never the shared `app` DB).

Run directly to (re)load:  uv run --project sources python sources/tests/fixture_data.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import psycopg

from sources.embedding import fake_embed, to_pgvector

TEST_DB_URL = os.environ.get("SOURCES_TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:54329/sources_test")

ALICE = "11111111-1111-4111-8111-111111111111"
BOB = "22222222-2222-4222-8222-222222222222"
CAROL = "33333333-3333-4333-8333-333333333333"

CASES = [
    # number, customer, product, version, priority, state, group, short, description, resolution_notes, opened, sla_breached, duplicate_of
    ("CS0012345", "CUST-001", "Portal", "8.2.1", "P2", "In Progress", "Portal Support",
     "Users signed out and cannot sign back in after session expiry",
     "Since upgrading to 8.2.1 users are signed out when the session expires and the sign in page rejects them until the browser cache is cleared.",
     None, "2026-11-28T08:00:00Z", False, None),
    ("CS0012300", "CUST-001", "Portal", "8.2.0", "P3", "Resolved", "Portal Support",
     "Login loop after leaving the browser idle overnight",
     "Customer reports a redirect loop on the login page after the tab stays idle overnight.",
     "Applied the idle-timeout workaround from the Authentication Runbook section 4.", "2026-09-15T10:00:00Z", False, None),
    ("CS0013001", "CUST-001", "Billing", "5.4", "P1", "New", "Billing Support",
     "Invoice run failing nightly",
     "The nightly invoice batch fails with a timeout since last week.", None, "2026-11-30T22:00:00Z", True, None),
    ("CS0012477", "CUST-006", "Portal", "8.2.1", "P2", "New", "Portal Support",
     "Session ends and re-login fails for field staff",
     "Field staff lose their session after inactivity and the portal will not accept their credentials again.",
     None, "2026-11-29T07:30:00Z", False, None),
    ("CS0012500", "CUST-006", "Billing", "5.3", "P3", "Resolved", "Billing Support",
     "Tax line rounding differs on invoices",
     "Rounding of tax lines differs by one cent.", "Fixed by configuration change.", "2026-10-02T12:00:00Z", True, None),
]

JOURNAL = [
    ("CS0012345", "comment", False, "Dana Customer", "We still cannot sign in after the session expires.", "2026-11-28T09:00:00Z"),
    ("CS0012345", "work_note", False, "Alice Agent", "Looks like PORT-4821 refresh token rejected after idle timeout. Linked.", "2026-11-28T10:00:00Z"),
    ("CS0012345", "work_note", True, "Bob Engineer", "Restricted: security review of token handling requested.", "2026-11-28T11:00:00Z"),
    ("CS0013001", "work_note", False, "Bob Engineer", "Related to SEC-207, see security project.", "2026-12-01T08:00:00Z"),
    ("CS0012477", "comment", False, "Field Ops", "Our field staff cannot log back in.", "2026-11-29T08:00:00Z"),
]

ISSUES = [
    ("PORT-4821", "PORT", "Bug", "Refresh token rejected after idle timeout",
     "After the idle timeout the refresh token is rejected and users must sign in again; sign in then fails.",
     "In Review", "High", ["Authentication"], ["8.2.1"], ["8.2.3"], "2026-11-01T09:00:00Z", "2026-11-27T09:00:00Z"),
    ("PORT-4700", "PORT", "Bug", "Session cookie not renewed on redirect",
     "Session cookie is not renewed when redirecting from SSO.", "Done", "Medium", ["Authentication"], ["8.2.0"], ["8.2.2"],
     "2026-08-01T09:00:00Z", "2026-09-01T09:00:00Z"),
    ("SEC-207", "SEC", "Bug", "Invoice service exposes internal token in logs",
     "Security issue: the invoice service writes an internal token to logs during the nightly run.",
     "In Progress", "Critical", ["Billing"], ["5.4"], [], "2026-11-20T09:00:00Z", "2026-11-30T09:00:00Z"),
]

DOCS = [
    ("DOC-0042", "Authentication Runbook v3", "runbook", "auth-runbook-v3.md",
     "# Authentication Runbook\n\n## 4. Idle timeout workaround\nIf users are signed out after the idle timeout and cannot sign back in, "
     "clear the refresh token cache and raise the idle timeout. Applies to 8.x.\n" + ("Additional detail. " * 200),
     "Portal", "8.x", None, None),
    ("DOC-0099", "Security incident procedures", "runbook", "sec-incident.md",
     "Restricted procedures for handling token exposure incidents in the invoice service.", "Billing", None, None, "sp:restricted"),
    ("DOC-0100", "Meridian Energy solution design", "customer_doc", "meridian-design.md",
     "Customer specific portal session settings for Meridian Energy field staff.", "Portal", "8.2", "CUST-006", None),
]

LINKS = [
    # from_source, from_id, to_source, to_id, link_type, status, confidence, method
    ("servicenow", "CS0012345", "jira", "PORT-4821", "references", "verified", 1.0, "explicit"),
    ("servicenow", "CS0012300", "jira", "PORT-4821", "references", "inferred", 0.82, "blocking+semantic"),
    ("servicenow", "CS0012477", "jira", "PORT-4821", "references", "inferred", 0.80, "blocking+semantic"),
    ("servicenow", "CS0013001", "jira", "SEC-207", "references", "verified", 1.0, "explicit"),
    ("servicenow", "CS0012345", "sharepoint", "DOC-0042", "documented_in", "candidate", 0.61, "blocking+semantic"),
    ("servicenow", "CS0012300", "jira", "PORT-4700", "references", "candidate", 0.55, "blocking+semantic"),
]


def load(url: str = TEST_DB_URL) -> None:
    with psycopg.connect(url, autocommit=False) as conn:
        conn.execute("""truncate app.app_user, app.user_customer, app.user_tag, app.user_group,
            servicenow.customer, servicenow.case, servicenow.journal, jira.project, jira.version, jira.issue,
            jira.comment, jira.issue_link, sharepoint.site, sharepoint.document, intel.chunk, intel.record_link
            restart identity cascade""")
        conn.execute("""insert into app.app_user values
            (%s, 'alice@aurelion.example', 'Alice', 'Support Engineer', 'support_engineer'),
            (%s, 'bob@aurelion.example', 'Bob', 'L3 Engineer', 'l3_engineer'),
            (%s, 'carol@aurelion.example', 'Carol', 'Team Lead', 'team_lead')""", [ALICE, BOB, CAROL])
        for uid, custs in ((ALICE, range(1, 6)), (BOB, range(1, 7)), (CAROL, range(1, 4))):
            for n in custs:
                conn.execute("insert into app.user_customer values (%s, %s)", [uid, f"CUST-{n:03d}"])
        for tag in ("sn:restricted", "jira:SEC", "sp:restricted"):
            conn.execute("insert into app.user_tag values (%s, %s)", [BOB, tag])
        for uid, g in ((ALICE, "Portal Support"), (BOB, "Engineering"), (CAROL, "Portal Support"), (CAROL, "Billing Support")):
            conn.execute("insert into app.user_group values (%s, %s)", [uid, g])

        conn.execute("""insert into servicenow.customer values
            ('CUST-001', 'Halcyon Health', 'Gold', 'EMEA'), ('CUST-006', 'Meridian Energy', 'Silver', 'APAC')""")
        for (num, cust, prod, ver, pri, state, grp, short, desc, res, opened, breached, dup) in CASES:
            resolved = "2026-10-01T10:00:00Z" if state == "Resolved" else None
            conn.execute("""insert into servicenow.case (number, customer_id, contact_name, contact_email, product, version,
                    category, priority, state, assignment_group, short_description, description, resolution_code,
                    resolution_notes, opened_at, resolved_at, sla_due_at, sla_breached, duplicate_of, updated_at)
                values (%s,%s,'Contact','contact@example.com',%s,%s,'Access',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                         [num, cust, prod, ver, pri, state, grp, short, desc, "Workaround" if res else None, res, opened,
                          resolved, "2026-12-02T12:00:00Z", breached, dup, opened])
        for row in JOURNAL:
            conn.execute("""insert into servicenow.journal (case_number, kind, restricted, author, body, created_at)
                            values (%s,%s,%s,%s,%s,%s)""", list(row))

        conn.execute("""insert into jira.project values ('PORT', 'Portal', false), ('SEC', 'Security', true)""")
        conn.execute("""insert into jira.version values ('PORT', '8.2.3', '2026-12-15', false),
                        ('PORT', '8.2.2', '2026-09-10', true)""")
        for (key, proj, typ, summ, desc, status, pri, comps, aff, fix, created, updated) in ISSUES:
            conn.execute("""insert into jira.issue (key, project_key, issue_type, summary, description, status, priority,
                    components, affects_versions, fix_versions, reporter, assignee, created_at, updated_at)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'reporter','assignee',%s,%s)""",
                         [key, proj, typ, summ, desc, status, pri, comps, aff, fix, created, updated])
        for key, body, ts in (("PORT-4821", "Reproduced on 8.2.1 with 15 minute idle timeout.", "2026-11-02T09:00:00Z"),
                              ("PORT-4821", "Fix merged for 8.2.3.", "2026-11-26T09:00:00Z"),
                              ("SEC-207", "Token rotation required before release.", "2026-11-21T09:00:00Z")):
            conn.execute("insert into jira.comment (issue_key, author, body, created_at) values (%s,'dev',%s,%s)", [key, body, ts])
        conn.execute("""insert into jira.issue_link (from_key, to_key, link_type) values
                        ('PORT-4821', 'PORT-4700', 'relates to'), ('PORT-4821', 'SEC-207', 'relates to')""")

        conn.execute("insert into sharepoint.site values ('support-kb', 'Support KB', 'https://sp.example/support-kb')")
        for (did, title, dtype, fname, content, prod, scope, cust, tag) in DOCS:
            conn.execute("""insert into sharepoint.document (id, site_id, library, title, doc_type, file_name, content, product,
                    version_scope, customer_id, access_tag, author, created_at, modified_at)
                values (%s,'support-kb','Documents',%s,%s,%s,%s,%s,%s,%s,%s,'author','2026-01-01T00:00:00Z','2026-06-01T00:00:00Z')""",
                         [did, title, dtype, fname, content, prod, scope, cust, tag])

        def chunk(cid, source, rtype, rid, parent, cust, prod, ver, title, content, public_summary=None):
            vec = to_pgvector(fake_embed(f"{title or ''} {content}"))
            conn.execute("""insert into intel.chunk (id, source, record_type, record_id, parent_id, customer_id, product, version,
                    title, content, public_summary, embedding, content_hash, pipeline_ver)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::extensions.vector,%s,'test')""",
                         [cid, source, rtype, rid, parent, cust, prod, ver, title, content, public_summary, vec,
                          hashlib.sha256(content.encode()).hexdigest()])

        for (num, cust, prod, ver, *_rest) in CASES:
            short, desc = _rest[3], _rest[4]
            chunk(f"servicenow:{num}:0", "servicenow", "case", num, None, cust, prod, ver, short, f"{short}. {desc}",
                  public_summary=f"{prod} {ver}: {desc[:120]}")
        chunk("servicenow:CS0012345:j2", "servicenow", "journal", "CS0012345", "CS0012345", "CUST-001", "Portal", "8.2.1",
              "Work note", "Looks like PORT-4821 refresh token rejected after idle timeout.")
        for (key, proj, _t, summ, desc, *_r) in ISSUES:
            chunk(f"jira:{key}:0", "jira", "issue", key, None, None, "Portal" if proj == "PORT" else "Billing", None, summ, desc)
        for (did, title, _t, _f, content, prod, *_r) in DOCS:
            chunk(f"sharepoint:{did}:0", "sharepoint", "document", did, None, None, prod, None, title, content[:1500])

        for (fs, fi, ts, ti, lt, st, conf, method) in LINKS:
            conn.execute("""insert into intel.record_link (from_source, from_id, to_source, to_id, link_type, status, confidence,
                    evidence, method, pipeline_ver) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,'test')""",
                         [fs, fi, ts, ti, lt, st, conf, json.dumps({"summary": f"{fi} {lt} {ti}"}), method])
        conn.commit()


if __name__ == "__main__":
    load(sys.argv[1] if len(sys.argv) > 1 else TEST_DB_URL)
    print("fixture loaded")
