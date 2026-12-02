from indexer.text import (Masker, approx_tokens, chunk_markdown, customer_scrubber, extract_refs, group_entries,
                          public_summary, standard_category, version_in_scope)

M = Masker(["Jane Porter", "Tom Hughes"])


def test_masks_emails_phones_names():
    t = ("Contact Jane Porter (jane.porter@halcyon.example, +44 20 7946 0958) or Tom on (555) 201-3344 "
         "/ 0161 496 0000 / +1-555-201-3344. Porter said hi.")
    m = M.mask(t)
    assert "jane.porter@" not in m and "[EMAIL]" in m
    assert "7946" not in m and "201-3344" not in m and "496 0000" not in m
    assert m.count("[PHONE]") == 4
    assert "Jane" not in m and "Tom" not in m and "Porter" not in m
    assert "[NAME]" in m


def test_keeps_codes_versions_dates_ids():
    t = ("Error AUTH-4012 / BILL-ERR-77 / 0x80070005 / HTTP 401 on Portal 8.2.1 build 10.4.12.3 since 2026-11-13 "
         "09:12; see PORT-4821, CS0012345, DOC-0042. Ticket 12345678.")
    assert M.mask(t) == t


def test_group_names_are_not_people():
    from indexer.index import is_person_name
    assert not is_person_name("Portal Support")
    assert not is_person_name("system")
    assert is_person_name("Jane Porter")


def test_masks_secrets():
    m = M.mask("password: Hunter2_xyz and api_key=sk-12345abcdef")
    assert "Hunter2" not in m and "sk-12345" not in m


def test_public_summary_has_no_customer_or_contact():
    cust = {"CUST-001": "Halcyon Health", "CUST-006": "Meridian Energy"}
    case = {"short_description": "Halcyon users logged out (CS0012345)",
            "description": "Meridian Energy's staff at https://portal.meridian.example lose access; mail jane@x.example.",
            "product": "Portal", "version": "8.2.1", "resolution_code": "Workaround",
            "resolution_notes": "Raised idle timeout per runbook. Called Jane Porter on +44 20 7946 0958."}
    s = public_summary(case, M, customer_scrubber(cust), "Authentication")
    for bad in ("Halcyon", "Meridian", "jane", "Jane", "7946", "CS0012345", "meridian.example", "CUST-"):
        assert bad not in s, (bad, s)
    assert "Portal 8.2.1" in s and "idle timeout" in s


def test_group_entries_respects_budget():
    entries = [f"[2026-01-{i:02d}] Work note: " + "word " * 100 for i in range(1, 13)]
    groups = group_entries(entries, 500)
    assert len(groups) > 1
    assert all(approx_tokens(g) <= 520 for g in groups)
    assert sum(g.count("Work note:") for g in groups) == 12      # nothing lost
    assert groups[0].startswith("[2026-01-01]")                  # time order kept


def test_markdown_chunks_by_heading_with_overlap_and_whole_tables():
    long_para = " ".join(f"w{i}" for i in range(900))
    table = "| a | b |\n|---|---|\n" + "\n".join(f"| r{i} | v{i} |" for i in range(20))
    md = f"# Title\n\nIntro.\n\n## Section A\n\n{long_para}\n\n## Section B\n\n{table}\n\n### Sub\n\nTail text."
    chunks = chunk_markdown(md, 500, 0.1)
    assert chunks[0].heading == "Title"
    a = [c for c in chunks if c.heading == "Title > Section A"]
    assert len(a) >= 2
    assert all(approx_tokens(c.text) <= 560 for c in a)
    # 10% overlap: window 2 starts with the tail of window 1
    w1, w2 = a[0].text.split(), a[1].text.split()
    assert w2[0] in w1 and w1.index(w2[0]) > len(w1) * 0.8
    b = [c for c in chunks if c.heading == "Title > Section B"]
    assert len(b) == 1 and b[0].text.count("| r") == 20          # table kept whole
    assert any(c.heading == "Title > Section B > Sub" and "Tail text." in c.text for c in chunks)


def test_extract_refs():
    t = "See PORT-4821 and sec-1 and SEC-207; dup of CS0012345, runbook DOC-0042 s4. Not ERR-401 or CS123."
    refs = {(r.kind, r.id) for r in extract_refs(t)}
    assert refs == {("jira", "PORT-4821"), ("jira", "SEC-207"), ("servicenow", "CS0012345"),
                    ("sharepoint", "DOC-0042")}
    r = next(r for r in extract_refs(t) if r.id == "PORT-4821")
    assert "PORT-4821" in r.span


def test_category_map_and_versions():
    assert standard_category("AUTHENTICATION ") == standard_category("Log-in issues") == "Authentication"
    assert standard_category("invoicing") == "Billing & Invoicing"
    assert version_in_scope("8.2.1", "8.x") is True
    assert version_in_scope("8.2.1", "8.2.0-8.2.2") is True
    assert version_in_scope("8.3.0", "8.2.0-8.2.2") is False
    assert version_in_scope("7.1", "8.x") is False
