"""Index job: read source tables, normalise, mask, chunk, embed and upsert intel.chunk.

    python -m indexer.index [--full]

Idempotent and incremental: a chunk is re-embedded only when its content hash or the pipeline
version changes. Chunks whose source record disappeared are deleted.

Restricted ServiceNow notes (journal.restricted = true) are NOT indexed. intel.hybrid_search decides
visibility of a ServiceNow chunk from the case's customer only, so a restricted-note chunk would be
shown to any user who can see the case. See supabase/proposed/ for the migration that would allow
indexing them safely.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict

from .common import (EMBED_PRICE_PER_M, PROJECT_PRODUCT, REPORTS, USAGE, Timer, connect, embed_documents,
                     embed_model, pipeline_ver, vec_literal)
from .text import (Masker, chunk_markdown, customer_scrubber, group_entries, normalise,
                   public_summary, sha, standard_category)


def _rows(cur, sql, params=()):
    cur.execute(sql, params)
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def load_sources(conn) -> dict:
    with conn.cursor() as cur:
        data = {
            "customers": {r["id"]: r["name"] for r in _rows(cur, "select id, name from servicenow.customer")},
            "cases": _rows(cur, "select * from servicenow.case order by number"),
            "journal": _rows(cur, "select * from servicenow.journal order by case_number, created_at, id"),
            "projects": _rows(cur, "select key, restricted from jira.project"),
            "issues": _rows(cur, "select * from jira.issue order by key"),
            "comments": _rows(cur, "select * from jira.comment order by issue_key, created_at, id"),
            "documents": _rows(cur, "select * from sharepoint.document order by id"),
            "app_users": _rows(cur, "select display_name from app.app_user"),
        }
    return data


def collect_names(d: dict) -> set[str]:
    names: set[str] = set()
    for c in d["cases"]:
        names.update(x for x in (c.get("contact_name"), c.get("assigned_to")) if x)
    names.update(j["author"] for j in d["journal"] if j.get("author"))
    for i in d["issues"]:
        names.update(x for x in (i.get("reporter"), i.get("assignee")) if x)
    names.update(c["author"] for c in d["comments"] if c.get("author"))
    names.update(x["author"] for x in d["documents"] if x.get("author"))
    names.update(u["display_name"] for u in d["app_users"] if u.get("display_name"))
    return {n.strip() for n in names if is_person_name(n)}


def is_person_name(n: str | None) -> bool:
    """Group or system authors such as 'Portal Support' or 'system' are not people."""
    from .text import NAME_STOPWORDS
    n = (n or "").strip()
    if not n or "@" in n or any(ch.isdigit() for ch in n) or len(n) < 3:
        return False
    parts = [p for p in n.replace(".", " ").split() if p]
    if all(p.lower() in NAME_STOPWORDS or p.lower() in {"system", "integration", "automation", "bot", "billing",
                                                        "l1", "l2", "l3", "desk", "service"} for p in parts):
        return False
    return parts[0][:1].isupper()


def build_category_map(d: dict) -> list[tuple[str, str, str]]:
    rows = set()
    for c in d["cases"]:
        if c.get("category"):
            rows.add(("servicenow", c["category"], standard_category(c["category"])))
        if c.get("subcategory"):
            rows.add(("servicenow.subcategory", c["subcategory"], standard_category(c["subcategory"])))
    for i in d["issues"]:
        for comp in i.get("components") or []:
            rows.add(("jira.component", comp, standard_category(comp)))
    return sorted(rows)


def find_duplicates(cases: list[dict]) -> list[dict]:
    """Exact duplicates: same normalised short description + description (per source)."""
    by_hash: dict[str, list[dict]] = defaultdict(list)
    for c in cases:
        key = sha(normalise(c["short_description"]), normalise(c.get("description")))
        by_hash[key].append(c)
    groups = []
    for h, cs in by_hash.items():
        if len(cs) > 1:
            cs = sorted(cs, key=lambda c: (c["opened_at"], c["number"]))
            groups.append({"hash": h[:16], "canonical": cs[0]["number"], "duplicates": [c["number"] for c in cs[1:]],
                           "customers": sorted({c["customer_id"] for c in cs})})
    return groups


def _fmt_date(ts) -> str:
    return ts.strftime("%Y-%m-%d") if ts else ""


def build_chunks(d: dict, masker: Masker, catmap: dict[tuple[str, str], str]) -> tuple[list[dict], dict]:
    cust_re = customer_scrubber(d["customers"])
    chunks: list[dict] = []
    stats = Counter()
    cases = {c["number"]: c for c in d["cases"]}

    # ServiceNow cases: one chunk each
    for c in d["cases"]:
        cat = catmap.get(("servicenow", c.get("category") or ""))
        title = masker.mask(c["short_description"])
        body = [f"{title}"]
        meta = f"Product: {c['product']} {c['version']}"
        if cat:
            meta += f" | Category: {cat}"
        body.append(meta)
        if c.get("description"):
            body.append("Description: " + masker.mask(c["description"]))
        if c.get("resolution_code") or c.get("resolution_notes"):
            body.append(f"Resolution ({c.get('resolution_code') or 'n/a'}): " + masker.mask(c.get("resolution_notes") or ""))
        chunks.append(dict(
            id=f"servicenow:{c['number']}:case", source="servicenow", record_type="case",
            record_id=c["number"], parent_id=None, customer_id=c["customer_id"], product=c["product"],
            version=c["version"], title=title, content="\n".join(body),
            public_summary=public_summary(c, masker, cust_re, cat)))
        stats["case"] += 1

    # ServiceNow journal: grouped per case and kind, restricted notes excluded
    per_case: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for j in d["journal"]:
        if j["restricted"]:
            stats["journal_restricted_skipped"] += 1
            continue
        per_case[(j["case_number"], j["kind"])].append(j)
    for (num, kind), entries in per_case.items():
        c = cases.get(num)
        if not c:
            continue
        label = "Work note" if kind == "work_note" else "Comment"
        texts = [f"[{_fmt_date(e['created_at'])}] {label}: {masker.mask(e['body'])}" for e in entries]
        for i, g in enumerate(group_entries(texts, 500)):
            chunks.append(dict(
                id=f"servicenow:{num}:{kind}:{i}", source="servicenow", record_type="journal",
                record_id=num, parent_id=num, customer_id=c["customer_id"], product=c["product"],
                version=c["version"], title=f"{num} {label.lower()}s", content=g, public_summary=None))
            stats["journal"] += 1

    # Jira issues + grouped comments
    comments: dict[str, list[dict]] = defaultdict(list)
    for cm in d["comments"]:
        comments[cm["issue_key"]].append(cm)
    for i in d["issues"]:
        product = PROJECT_PRODUCT.get(i["project_key"])
        version = (i.get("affects_versions") or [None])[0]
        summary = masker.mask(i["summary"])
        body = [f"{i['key']} {i['issue_type']}: {summary}"]
        meta = []
        if i.get("components"):
            meta.append("Components: " + ", ".join(i["components"]))
        if i.get("affects_versions"):
            meta.append("Affects: " + ", ".join(i["affects_versions"]))
        if i.get("fix_versions"):
            meta.append("Fix: " + ", ".join(i["fix_versions"]))
        meta.append(f"Status: {i['status']}")
        body.append(" | ".join(meta))
        if i.get("description"):
            body.append(masker.mask(i["description"]))
        chunks.append(dict(
            id=f"jira:{i['key']}:issue", source="jira", record_type="issue", record_id=i["key"], parent_id=None,
            customer_id=None, product=product, version=version, title=summary, content="\n".join(body),
            public_summary=None))
        stats["issue"] += 1
        texts = [f"[{_fmt_date(cm['created_at'])}] Comment: {masker.mask(cm['body'])}" for cm in comments.get(i["key"], [])]
        for n, g in enumerate(group_entries(texts, 500)):
            chunks.append(dict(
                id=f"jira:{i['key']}:comment:{n}", source="jira", record_type="comment", record_id=i["key"],
                parent_id=i["key"], customer_id=None, product=product, version=version,
                title=f"{i['key']} comments", content=g, public_summary=None))
            stats["comment"] += 1

    # SharePoint documents by heading
    for doc in d["documents"]:
        title = masker.mask(doc["title"])
        for n, ch in enumerate(chunk_markdown(doc["content"], 500, 0.1)):
            head = f"{title} > {ch.heading}" if ch.heading else title
            chunks.append(dict(
                id=f"sharepoint:{doc['id']}:{n}", source="sharepoint", record_type="document",
                record_id=doc["id"], parent_id=None, customer_id=doc.get("customer_id"), product=doc.get("product"),
                version=doc.get("version_scope"), title=head, content=f"{head}\n\n{masker.mask(ch.text)}",
                public_summary=None))
            stats["document"] += 1

    for ch in chunks:
        ch["content_hash"] = sha(ch["source"], ch["record_type"], ch["record_id"], ch["parent_id"], ch["customer_id"],
                                 ch["product"], ch["version"], ch["title"], ch["content"], ch["public_summary"])
    return chunks, dict(stats)


UPSERT = """
insert into intel.chunk (id, source, record_type, record_id, parent_id, customer_id, product, version, title,
                         content, public_summary, embedding, content_hash, pipeline_ver, updated_at)
values (%(id)s, %(source)s, %(record_type)s, %(record_id)s, %(parent_id)s, %(customer_id)s, %(product)s,
        %(version)s, %(title)s, %(content)s, %(public_summary)s, %(embedding)s::extensions.vector,
        %(content_hash)s, %(pipeline_ver)s, now())
on conflict (id) do update set
  source = excluded.source, record_type = excluded.record_type, record_id = excluded.record_id,
  parent_id = excluded.parent_id, customer_id = excluded.customer_id, product = excluded.product,
  version = excluded.version, title = excluded.title, content = excluded.content,
  public_summary = excluded.public_summary, embedding = excluded.embedding,
  content_hash = excluded.content_hash, pipeline_ver = excluded.pipeline_ver, updated_at = now()
"""


def run(full: bool = False, batch_size: int = 512, quiet: bool = False) -> dict:
    t = Timer()
    PIPELINE_VER = pipeline_ver()
    tokens_before = USAGE["tokens"]
    out = print if not quiet else (lambda *a, **k: None)
    with connect() as conn:
        d = load_sources(conn)
        t.lap("load")
        masker = Masker(collect_names(d))
        cat_rows = build_category_map(d)
        catmap = {(s, v): std for s, v, std in cat_rows}
        dups = find_duplicates(d["cases"])
        chunks, stats = build_chunks(d, masker, catmap)
        t.lap("normalise_mask_chunk")

        with conn.cursor() as cur:
            cur.execute("select id, content_hash, pipeline_ver from intel.chunk")
            existing = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
        todo = [c for c in chunks if full or existing.get(c["id"]) != (c["content_hash"], PIPELINE_VER)]
        # identical text (exact duplicates) is embedded once
        uniq: dict[str, list[float] | None] = {}
        for c in todo:
            uniq.setdefault(c["content"], None)
        texts = list(uniq)
        vecs = embed_documents(texts, batch_size=batch_size)
        for txt, v in zip(texts, vecs):
            uniq[txt] = v
        t.lap("embed")

        stale = sorted(set(existing) - {c["id"] for c in chunks})
        with conn.cursor() as cur:
            if cat_rows:
                cur.executemany(
                    "insert into intel.category_map (source, source_value, standard_value) values (%s, %s, %s) "
                    "on conflict (source, source_value) do update set standard_value = excluded.standard_value",
                    cat_rows)
            params = []
            for c in todo:
                p = dict(c)
                p["embedding"] = vec_literal(uniq[c["content"]])
                p["pipeline_ver"] = PIPELINE_VER
                params.append(p)
            for i in range(0, len(params), 500):
                cur.executemany(UPSERT, params[i:i + 500])
            if stale:
                cur.execute("delete from intel.chunk where id = any(%s)", (stale,))
        conn.commit()
        t.lap("upsert")

    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "duplicates.json").write_text(json.dumps(dups, indent=2), encoding="utf-8")
    result = {
        "chunks_total": len(chunks), "embedded": len(todo), "embedded_unique_texts": len(texts),
        "unchanged_skipped": len(chunks) - len(todo), "deleted_stale": len(stale),
        "by_type": stats, "exact_duplicate_groups": len(dups),
        "exact_duplicate_cases": sum(len(g["duplicates"]) for g in dups),
        "category_map_rows": len(cat_rows),
        "category_values_unmapped": sorted({v for s, v, std in cat_rows if std in ("Other", "Uncategorised")}),
        "names_masked_vocab": len(masker.names), "pipeline_ver": PIPELINE_VER, "embed_model": embed_model(),
        "tokens_embedded": USAGE["tokens"] - tokens_before,
        "approx_cost_usd": round((USAGE["tokens"] - tokens_before) / 1e6 * EMBED_PRICE_PER_M, 4),
        "timings_s": t.marks,
    }
    out(json.dumps(result, indent=2, default=str))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--full", action="store_true", help="re-embed everything")
    ap.add_argument("--batch-size", type=int, default=512)
    a = ap.parse_args()
    run(full=a.full, batch_size=a.batch_size)


if __name__ == "__main__":
    main()
