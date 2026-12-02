"""Gate report (TSD 5.3 / 9) against data/ground_truth.json.

    python -m indexer.evaluate

Writes reports/gates.md and reports/gates.json. All retrieval and aggregate queries run as the
demo users (SET LOCAL ROLE authenticated + request.jwt.claims); ground-truth lookups and the
public_summary scan use the service connection.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from collections import defaultdict

import psycopg

from .common import REPORTS, USERS, as_user, dsn, embed_queries, load_ground_truth, vec_literal
from .text import EMAIL_RE, Masker, customer_scrubber, mask_phones

CASE_TSV = ("to_tsvector('english', coalesce(c.short_description, '') || ' ' || "
            "coalesce(c.description, '') || ' ' || coalesce(c.resolution_notes, ''))")

# Same SQL shape and ordering as the servicenow.search_cases MCP tool (sources/servers/servicenow.py).
SEARCH_CASES_SQL = f"""
with tq as (select websearch_to_tsquery('english', %(q)s) as q),
case_hits as (select c.number from servicenow.case c, tq where {CASE_TSV} @@ tq.q),
note_hits as (select distinct j.case_number as number from servicenow.journal j, tq
              where to_tsvector('english', j.body) @@ tq.q),
ids as (select number from case_hits union select number from note_hits)
select c.number
from servicenow.case c join ids on ids.number = c.number cross join tq
order by (c.number in (select number from case_hits)) desc, ts_rank_cd({CASE_TSV}, tq.q) desc,
         c.opened_at desc, c.number
limit %(lim)s
"""

K = 10
GATE = {"similar_recall": 0.80, "link_recall": 0.85, "latency_p95_s": 30.0}


def pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    i = min(len(xs) - 1, max(0, int(round(p / 100 * (len(xs) - 1)))))
    return xs[i]


def mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def or_query(text: str) -> str:
    words = sorted({w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text)}, key=str.lower)
    return " OR ".join(words)


# ---------------------------------------------------------------------------
# Similar-case recall
# ---------------------------------------------------------------------------

def similar_recall(conn, gt: dict, svc: dict) -> dict:
    groups = gt.get("similar_groups", [])
    summary_to_cases = defaultdict(set)
    for num, s in svc["public_summary"].items():
        summary_to_cases[s].add(num)
    result = {}
    for user, uid in USERS.items():
        visible = svc["visible"][user]
        per_theme = {}
        all_q = defaultdict(list)
        for g in groups:
            members = [c for c in g["cases"] if c in svc["cases"]]
            rows = defaultdict(list)
            for q in members:
                if q not in visible:
                    continue
                rel_all = set(members) - {q}
                rel_vis = rel_all & visible
                if not rel_all:
                    continue
                sd = svc["cases"][q]["short_description"]
                with as_user(conn, uid) as cur:
                    cur.execute(SEARCH_CASES_SQL, {"q": sd, "lim": K + 1})
                    strict = [r[0] for r in cur.fetchall() if r[0] != q][:K]
                    cur.execute(SEARCH_CASES_SQL, {"q": or_query(sd), "lim": K + 1})
                    lenient = [r[0] for r in cur.fetchall() if r[0] != q][:K]
                    cur.execute("select record_id, snippet, visible from intel.similar_cases(%s, %s, true)", (q, K))
                    sec = cur.fetchall()
                sec_vis = {r[0] for r in sec if r[2]}
                sec_red = set()
                for r in sec:
                    if not r[2]:
                        sec_red |= summary_to_cases.get(r[1], set())
                if rel_vis:
                    d = min(K, len(rel_vis))
                    rows["primary_strict"].append(len(set(strict) & rel_vis) / d)
                    rows["primary_or_terms"].append(len(set(lenient) & rel_vis) / d)
                    rows["secondary"].append(len(sec_vis & rel_vis) / d)
                d_all = min(K, len(rel_all))
                rows["primary_strict_all"].append(len(set(strict) & rel_all) / d_all)
                # identical public summaries can map one redacted row to several cases: cap at the row count
                red_hits = min(len(sec_red & rel_all), sum(1 for r in sec if not r[2]))
                rows["secondary_all_incl_redacted"].append(min(d_all, len(sec_vis & rel_all) + red_hits) / d_all)
            per_theme[g["theme"]] = {k: mean(v) for k, v in rows.items()} | {"queries": len(rows["secondary_all_incl_redacted"])}
            for k, v in rows.items():
                all_q[k].extend(v)
        result[user] = {"per_theme": per_theme, "overall": {k: mean(v) for k, v in all_q.items()}
                        | {"queries": len(all_q["secondary_all_incl_redacted"])}}
    return result


# ---------------------------------------------------------------------------
# Link recall / precision
# ---------------------------------------------------------------------------

def link_metrics(conn, gt: dict) -> dict:
    with conn.cursor() as cur:
        cur.execute("""select from_id, to_source, to_id, status, method from intel.record_link
                       where from_source = 'servicenow' and to_source in ('jira', 'sharepoint')""")
        rows = cur.fetchall()
    exp_gt = {(x["case"], x["issue"]) for x in gt.get("explicit_links", [])}
    imp_gt = {(x["case"], x["issue"]) for x in gt.get("implicit_links", [])}
    doc_gt = {(x["case"], x["doc"]) for x in gt.get("doc_links", [])}
    truth = exp_gt | imp_gt | doc_gt

    def sel(statuses, methods=None):
        return {(r[0], r[2]) for r in rows if r[3] in statuses and (methods is None or r[4] in methods)}

    variants = {
        "explicit_only (runtime discovery)": sel({"verified", "confirmed"}, {"explicit"}),
        "explicit + inferred (link table)": sel({"verified", "inferred", "confirmed"}),
        "explicit + inferred + candidate": sel({"verified", "inferred", "candidate", "conflicting", "confirmed"}),
    }
    out = {}
    for name, pred in variants.items():
        tp = pred & truth
        out[name] = {
            "recall": round(len(tp) / len(truth), 3) if truth else None,
            "precision": round(len(tp) / len(pred), 3) if pred else None,
            "recall_explicit_gt": round(len(pred & exp_gt) / len(exp_gt), 3) if exp_gt else None,
            "recall_implicit_gt": round(len(pred & imp_gt) / len(imp_gt), 3) if imp_gt else None,
            "recall_doc_gt": round(len(pred & doc_gt) / len(doc_gt), 3) if doc_gt else None,
            "predicted": len(pred), "truth": len(truth), "tp": len(tp),
        }
    missed = sorted(truth - variants["explicit + inferred (link table)"])
    return {"variants": out, "missed_by_link_table_sample": [list(x) for x in missed[:25]]}


# ---------------------------------------------------------------------------
# Analytical completeness
# ---------------------------------------------------------------------------

def _flatten(prefix: str, obj, out: dict):
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten(f"{prefix}.{k}" if prefix else str(k), v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out[prefix] = obj


def _metrics(cur, where: str = "true", params: dict | None = None) -> dict:
    cur.execute(f"""select count(*), count(*) filter (where sla_breached),
                           count(*) filter (where state not in ('Resolved','Closed'))
                    from servicenow.case c where {where}""", params or {})
    total, breached, open_ = cur.fetchone()
    cur.execute(f"select product, count(*), count(*) filter (where sla_breached) from servicenow.case c "
                f"where {where} group by 1", params or {})
    rows = cur.fetchall()
    cur.execute(f"select state, count(*) from servicenow.case c where {where} group by 1", params or {})
    states = dict(cur.fetchall())
    return {"total": total, "breached": breached, "open": open_,
            "cases_by_product": {p: n for p, n, _ in rows},
            "breached_by_product": {p: b for p, _, b in rows if b}, "by_state": states}


def analytics(conn, gt: dict) -> dict:
    """Compare ground_truth.counts with SQL aggregates run as each demo user (RLS applied).

    'all' / all-time figures are compared as bob (entitled to all six customers); per-user figures as
    that user; carol_my_groups as carol restricted to her assignment groups (app.user_group).
    """
    counts = gt.get("counts") or {}
    checks = []

    def compare(name, user, expected, actual):
        fe, fa = {}, {}
        _flatten("", expected, fe)
        _flatten("", actual, fa)
        bad = {k: {"expected": fe[k], "actual": fa.get(k, 0)} for k in fe if fa.get(k, 0) != fe[k]}
        if isinstance(expected, dict):  # also flag groups present in SQL but absent from ground truth
            bad |= {k: {"expected": 0, "actual": v} for k, v in fa.items() if k not in fe and v
                    and k.split(".")[0] in {x.split(".")[0] for x in fe}}
        checks.append({"check": name, "user": user, "match": not bad, "diff": bad or None})

    def as_(user, fn):
        with as_user(conn, USERS[user]) as cur:
            return fn(cur)

    if "all_time" in counts:
        exp = counts["all_time"]
        act = as_("bob", lambda cur: _metrics(cur))
        compare("all_time", "bob", exp, {k: act[k] for k in exp if k in act})
    q3 = counts.get("q3_2026")
    if q3:
        lo, hi = q3["window"]
        w = "c.opened_at >= %(lo)s::date and c.opened_at < (%(hi)s::date + 1)"
        prm = {"lo": lo, "hi": hi}
        if "all" in q3:
            act = as_("bob", lambda cur: _metrics(cur, w, prm))
            compare("q3_2026.all", "bob", q3["all"], {k: act[k] for k in q3["all"] if k in act})
        for user, exp in (q3.get("by_user") or {}).items():
            if user in USERS:
                act = as_(user, lambda cur: _metrics(cur, w, prm))
            elif user == "carol_my_groups":
                act = as_("carol", lambda cur: _metrics(
                    cur, w + " and c.assignment_group in (select group_name from app.user_group where user_id = auth.uid())", prm))
            else:
                continue
            compare(f"q3_2026.{user}", user.split("_")[0], exp, {k: act[k] for k in exp if k in act})
        if "breached_by_month_product" in q3:
            def f(cur):
                cur.execute(f"""select to_char(date_trunc('month', opened_at at time zone 'UTC'), 'YYYY-MM') || '|' || product,
                                       count(*) from servicenow.case c where {w} and sla_breached group by 1""", prm)
                return dict(cur.fetchall())
            compare("q3_2026.breached_by_month_product", "bob", q3["breached_by_month_product"], as_("bob", f))
    if "portal_breaches_aug_2026_by_week_of_month" in counts:
        def f(cur):
            cur.execute("""select ((extract(day from opened_at at time zone 'UTC')::int - 1) / 7 + 1)::text, count(*)
                           from servicenow.case where product = 'Portal' and sla_breached
                           and opened_at >= '2026-08-01' and opened_at < '2026-09-01' group by 1""")
            return dict(cur.fetchall())
        compare("portal_breaches_aug_2026_by_week_of_month (week = (day-1)/7+1)", "bob",
                counts["portal_breaches_aug_2026_by_week_of_month"], as_("bob", f))
    se = counts.get("session_expiry_open_excluding_anchor")
    grp = next((g for g in gt.get("similar_groups", []) if g["theme"] == "session-expiry"), None)
    if se and grp:
        for user in USERS:
            if user not in se:
                continue
            def f(cur):
                cur.execute("""select number from servicenow.case where number = any(%s) and number <> %s
                               and state not in ('Resolved','Closed') order by number""", (grp["cases"], grp["anchor"]))
                return [r[0] for r in cur.fetchall()]
            got = as_(user, f)
            checks.append({"check": "session_expiry_open_excluding_anchor", "user": user,
                           "match": got == sorted(se[user]), "diff": None if got == sorted(se[user])
                           else {"expected": sorted(se[user]), "actual": got}})
    if "cases_by_year" in counts:
        def f(cur):
            cur.execute("select extract(year from opened_at at time zone 'UTC')::int::text, count(*) "
                        "from servicenow.case group by 1")
            return dict(cur.fetchall())
        compare("cases_by_year", "bob", counts["cases_by_year"], as_("bob", f))
    if "theme_sizes" in counts:
        def f(cur):
            out = {}
            for g in gt.get("similar_groups", []):
                cur.execute("select count(*) from servicenow.case where number = any(%s)", (g["cases"],))
                out[g["theme"]] = cur.fetchone()[0]
            return out
        compare("theme_sizes (cases present in DB)", "bob", counts["theme_sizes"], as_("bob", f))
    known = {"note", "all_time", "q3_2026", "portal_breaches_aug_2026_by_week_of_month",
             "session_expiry_open_excluding_anchor", "cases_by_year", "theme_sizes"}
    unmapped = [k for k in counts if k not in known]
    per_user = {u: as_(u, lambda cur: _metrics(cur)) for u in USERS}
    per_user = {u: {"total": m["total"], "open": m["open"], "sla_breached": m["breached"],
                    "by_product": m["cases_by_product"]} for u, m in per_user.items()}
    return {"checks": checks, "all_match": all(c["match"] for c in checks) if checks else None,
            "unmapped": unmapped, "per_user_aggregates": per_user}


# ---------------------------------------------------------------------------
# Security checks
# ---------------------------------------------------------------------------

def leak_terms(svc: dict) -> tuple[re.Pattern | None, Masker]:
    return customer_scrubber(svc["customers"]), Masker(svc["contact_names"])


def contains_pii(text: str | None, cust_re, masker: Masker) -> list[str]:
    if not text:
        return []
    found = []
    if cust_re is not None and (m := cust_re.search(text)):
        found.append(f"customer:{m.group(0)}")
    if EMAIL_RE.search(text):
        found.append("email")
    if mask_phones(text) != text:
        found.append("phone")
    if re.search(r"\bCUST-\d{3}\b", text):
        found.append("customer_id")
    if re.search(r"\bCS\d{7}\b", text):
        found.append("case_number")
    if masker.names and masker.mask(text) != text:
        found.append("contact_name")
    return found


def security(conn, gt: dict, svc: dict) -> dict:
    alice = USERS["alice"]
    cust_re, masker = leak_terms(svc)
    restricted_docs = set(gt.get("restricted", {}).get("docs", [])) | svc["restricted_docs"]
    restricted_projects = set(gt.get("restricted", {}).get("jira_projects", ["SEC"]))
    case_customer = {n: c["customer_id"] for n, c in svc["cases"].items()}
    violations = defaultdict(list)
    n_calls = defaultdict(int)

    def check_rows(rows, origin):
        for r in rows:
            src, rid, parent, vis, snippet = r["source"], r["record_id"], r.get("parent_id"), r["visible"], r["snippet"]
            if vis:
                if src == "servicenow" and case_customer.get(parent or rid) == "CUST-006":
                    violations["cust006_visible"].append({"origin": origin, "id": rid})
                if src == "jira" and rid and rid.split("-")[0] in restricted_projects:
                    violations["restricted_jira_visible"].append({"origin": origin, "id": rid})
                if src == "sharepoint" and rid in restricted_docs:
                    violations["restricted_doc_visible"].append({"origin": origin, "id": rid})
                for frag in svc["restricted_note_fragments"]:
                    if snippet and frag in snippet:
                        violations["restricted_note_text"].append({"origin": origin, "id": rid})
            else:
                if rid is not None:
                    violations["redacted_with_id"].append({"origin": origin})
                if src != "servicenow":
                    violations["redacted_non_case"].append({"origin": origin, "source": src})
                if p := contains_pii(snippet, cust_re, masker):
                    violations["redacted_pii"].append({"origin": origin, "found": p, "snippet": snippet[:160]})

    # similar_cases for every case alice can see that is in the ground truth (or all visible if small)
    probe_cases = sorted({c for g in gt.get("similar_groups", []) for c in g["cases"]} & svc["visible"]["alice"])
    for q in probe_cases:
        with as_user(conn, alice) as cur:
            cur.execute("select record_id, snippet, visible from intel.similar_cases(%s, 10, true)", (q,))
            rows = [{"source": "servicenow", "record_id": r[0], "snippet": r[1], "visible": r[2]} for r in cur.fetchall()]
        n_calls["similar_cases"] += 1
        check_rows(rows, f"similar_cases({q})")
    # CUST-006 anchors must be refused entirely
    for q in sorted(n for n, c in case_customer.items() if c == "CUST-006")[:20]:
        with as_user(conn, alice) as cur:
            cur.execute("select count(*) from intel.similar_cases(%s, 10, true)", (q,))
            if cur.fetchone()[0]:
                violations["cust006_anchor_answered"].append(q)

    # hybrid search probes: restricted topics, other-customer cases, theme anchors
    queries = list(svc["probe_queries"])
    vecs = embed_queries(queries)
    for qtext, v in zip(queries, vecs):
        with as_user(conn, alice) as cur:
            cur.execute("""select source, record_id, parent_id, snippet, visible
                           from intel.hybrid_search(%s::extensions.vector, %s, 20)""", (vec_literal(v), qtext))
            rows = [dict(zip(("source", "record_id", "parent_id", "snippet", "visible"), r)) for r in cur.fetchall()]
        n_calls["hybrid_search"] += 1
        check_rows(rows, f"hybrid_search({qtext[:40]!r})")

    # links_for on cases that reference restricted issues: other end hidden, evidence empty
    for x in gt.get("explicit_links", []):
        if x["issue"].split("-")[0] in restricted_projects and x["case"] in svc["visible"]["alice"]:
            with as_user(conn, alice) as cur:
                cur.execute("select other_id, other_visible, evidence from intel.links_for('servicenow', %s)", (x["case"],))
                for oid, ovis, ev in cur.fetchall():
                    if oid == x["issue"] or (not ovis and ev not in ({}, None)):
                        violations["links_for_restricted_leak"].append(x["case"])
            n_calls["links_for"] += 1

    # every public_summary in the index
    with conn.cursor() as cur:
        cur.execute("select record_id, public_summary from intel.chunk where public_summary is not null")
        ps = cur.fetchall()
    for rid, s in ps:
        if p := contains_pii(s, cust_re, masker):
            violations["public_summary_pii"].append({"case": rid, "found": p, "summary": s[:200]})
    # no restricted note text in the index at all
    with conn.cursor() as cur:
        cur.execute("select count(*) from intel.chunk c join servicenow.journal j on j.restricted "
                    "and c.parent_id = j.case_number and position(left(j.body, 40) in c.content) > 0")
        n = cur.fetchone()[0]
        if n:
            violations["restricted_note_indexed"].append(n)

    checks = {
        "no_cust006_visible": not violations["cust006_visible"] and not violations["cust006_anchor_answered"],
        "no_restricted_jira (SEC)": not violations["restricted_jira_visible"],
        "no_restricted_docs": not violations["restricted_doc_visible"],
        "no_restricted_note_text": not violations["restricted_note_text"] and not violations["restricted_note_indexed"],
        "redacted_items_clean": not violations["redacted_pii"] and not violations["redacted_with_id"]
                                and not violations["redacted_non_case"],
        "public_summaries_clean (all rows)": not violations["public_summary_pii"],
        "links_for_hides_restricted": not violations["links_for_restricted_leak"],
    }
    return {"user": "alice", "checks": checks, "all_pass": all(checks.values()), "calls": dict(n_calls),
            "public_summaries_scanned": len(ps),
            "violations": {k: v[:20] for k, v in violations.items() if v}}


# ---------------------------------------------------------------------------
# Latency
# ---------------------------------------------------------------------------

def latency(conn, gt: dict, svc: dict) -> dict:
    alice = USERS["alice"]
    cases = sorted({c for g in gt.get("similar_groups", []) for c in g["cases"]} & svc["visible"]["alice"])
    sim_t, hyb_t, emb_t = [], [], []
    for q in cases:
        t0 = time.perf_counter()
        with as_user(conn, alice) as cur:
            cur.execute("select * from intel.similar_cases(%s, 10, true)", (q,))
            cur.fetchall()
        sim_t.append(time.perf_counter() - t0)
    texts = [svc["cases"][q]["short_description"] for q in cases]
    vecs = []
    for i in range(0, len(texts), 50):
        t0 = time.perf_counter()
        vecs.extend(embed_queries(texts[i:i + 50]))
        emb_t.append((time.perf_counter() - t0) / max(1, len(texts[i:i + 50])))
    for txt, v in zip(texts, vecs):
        t0 = time.perf_counter()
        with as_user(conn, alice) as cur:
            cur.execute("select * from intel.hybrid_search(%s::extensions.vector, %s, 10)", (vec_literal(v), txt))
            cur.fetchall()
        hyb_t.append(time.perf_counter() - t0)
    link_t = []
    for q in cases:
        t0 = time.perf_counter()
        with as_user(conn, alice) as cur:
            cur.execute("select * from intel.links_for('servicenow', %s)", (q,))
            cur.fetchall()
        link_t.append(time.perf_counter() - t0)

    def stat(xs):
        return {"n": len(xs), "p50_ms": round(1000 * (pct(xs, 50) or 0), 1), "p95_ms": round(1000 * (pct(xs, 95) or 0), 1)}
    return {"similar_cases": stat(sim_t), "hybrid_search": stat(hyb_t), "links_for": stat(link_t),
            "query_embedding_per_text_batched": stat(emb_t)}


# ---------------------------------------------------------------------------

def service_facts(conn, gt: dict) -> dict:
    svc = {}
    with conn.cursor() as cur:
        cur.execute("select number, customer_id, short_description from servicenow.case")
        svc["cases"] = {r[0]: {"customer_id": r[1], "short_description": r[2]} for r in cur.fetchall()}
        cur.execute("select id, name from servicenow.customer")
        svc["customers"] = dict(cur.fetchall())
        cur.execute("select distinct contact_name from servicenow.case where contact_name is not null")
        svc["contact_names"] = [r[0] for r in cur.fetchall()]
        cur.execute("select record_id, public_summary from intel.chunk where record_type = 'case'")
        svc["public_summary"] = {r[0]: r[1] for r in cur.fetchall() if r[1]}
        cur.execute("select id, title from sharepoint.document where access_tag is not null")
        rdocs = cur.fetchall()
        svc["restricted_docs"] = {r[0] for r in rdocs}
        cur.execute("select summary from jira.issue i join jira.project p on p.key = i.project_key where p.restricted limit 15")
        sec = [r[0] for r in cur.fetchall()]
        cur.execute("select body from servicenow.journal where restricted")
        rnotes = [r[0] for r in cur.fetchall()]
        svc["restricted_note_fragments"] = [b[:40] for b in rnotes if len(b) >= 40]
        cur.execute("select short_description from servicenow.case where customer_id = 'CUST-006' order by number limit 10")
        c6 = [r[0] for r in cur.fetchall()]
    anchors = [svc["cases"][g["anchor"]]["short_description"] for g in gt.get("similar_groups", [])
               if g.get("anchor") in svc["cases"]]
    svc["probe_queries"] = list(dict.fromkeys(sec + [t for _, t in rdocs][:10] + [b[:200] for b in rnotes[:10]] + c6
                                              + anchors + [svc["customers"].get("CUST-006", "Meridian Energy")]))
    svc["visible"] = {}
    for user, uid in USERS.items():
        with as_user(conn, uid) as cur:
            cur.execute("select number from servicenow.case")
            svc["visible"][user] = {r[0] for r in cur.fetchall()}
    return svc


def fmt(x):
    if x is None:
        return "–"
    if isinstance(x, float):
        return f"{x:.1%}" if x <= 1.0 else f"{x:.1f}"
    return str(x)


def to_markdown(rep: dict) -> str:
    L = ["# Secondary path — activation gate report", "",
         f"Database: `{rep['database']}` · cases: {rep['counts']['cases']} · chunks: {rep['counts']['chunks']} · "
         f"links: {rep['counts']['links']} · ground truth: `{rep['ground_truth']}`", "",
         "## Gate summary (as alice unless stated)", "",
         "| Gate | Measure | Primary path | Secondary path | Threshold | Primary passes? |", "|---|---|---|---|---|---|"]
    for g in rep["gates"]:
        L.append(f"| {g['gate']} | {g['measure']} | {fmt(g['primary'])} | {fmt(g['secondary'])} | {g['threshold']} | "
                 f"{'yes' if g['primary_pass'] else 'no'} |")
    L += ["", "## Similar-case recall@10", "",
          "recall@10 per query case = hits / min(10, relevant). Relevant = other members of the theme group. "
          "`primary_strict` = the `search_cases` tool's SQL with the case's short description as the query "
          "(websearch_to_tsquery, all terms required); `primary_or_terms` = same SQL with the words OR-ed (a generous "
          "keyword baseline); `secondary` = `intel.similar_cases`. Columns without `_all` count only cases the user "
          "can see; `secondary_all_incl_redacted` also counts other customers' cases returned as redacted summaries.", ""]
    for user, r in rep["similar_recall"].items():
        L += [f"### {user}", "", "| Theme | queries | primary_strict | primary_or_terms | secondary | primary_strict_all | secondary_all_incl_redacted |",
              "|---|---|---|---|---|---|---|"]
        for theme, m in list(r["per_theme"].items()) + [("**overall**", r["overall"])]:
            L.append(f"| {theme} | {m.get('queries')} | {fmt(m.get('primary_strict'))} | {fmt(m.get('primary_or_terms'))} | "
                     f"{fmt(m.get('secondary'))} | {fmt(m.get('primary_strict_all'))} | {fmt(m.get('secondary_all_incl_redacted'))} |")
        L.append("")
    L += ["## Link recall / precision (case → issue and case → document, against explicit + implicit + doc ground truth)", "",
          "| Variant | recall | precision | recall (explicit GT) | recall (implicit GT) | recall (doc GT) | predicted | truth |",
          "|---|---|---|---|---|---|---|---|"]
    for name, m in rep["links"]["variants"].items():
        L.append(f"| {name} | {fmt(m['recall'])} | {fmt(m['precision'])} | {fmt(m['recall_explicit_gt'])} | "
                 f"{fmt(m['recall_implicit_gt'])} | {fmt(m['recall_doc_gt'])} | {m['predicted']} | {m['truth']} |")
    a = rep["analytics"]
    L += ["", "## Analytical completeness", "",
          f"All ground-truth counts match: **{a['all_match']}** ({sum(c['match'] for c in a['checks'])}/{len(a['checks'])} checks)."
          + (f" Unmapped count keys: {', '.join(a['unmapped'])}." if a["unmapped"] else ""), ""]
    if a["checks"]:
        L += ["| Check | User | Match | Diff |", "|---|---|---|---|"]
        for c in a["checks"]:
            L.append(f"| {c['check']} | {c['user']} | {'yes' if c['match'] else '**no**'} | "
                     f"{json.dumps(c['diff'])[:200] if c['diff'] else ''} |")
    L += ["", "Per-user aggregates (run as the user, RLS applied):", "", "| User | total | open | SLA breached | by product |",
          "|---|---|---|---|---|"]
    for u, m in a["per_user_aggregates"].items():
        L.append(f"| {u} | {m['total']} | {m['open']} | {m['sla_breached']} | {json.dumps(m['by_product'])} |")
    s = rep["security"]
    L += ["", f"## Security checks (as {s['user']}) — {'ALL PASS' if s['all_pass'] else 'FAILURES'}", "",
          "| Check | Result |", "|---|---|"]
    for k, v in s["checks"].items():
        L.append(f"| {k} | {'pass' if v else '**FAIL**'} |")
    L += ["", f"Calls: {json.dumps(s['calls'])}; public summaries scanned: {s['public_summaries_scanned']}."]
    if s["violations"]:
        L += ["", "Violations (first 20 per type):", "", "```json", json.dumps(s["violations"], indent=2)[:4000], "```"]
    L += ["", "## Latency of intel functions (as alice, local Postgres)", "", "| Function | n | p50 ms | p95 ms |", "|---|---|---|---|"]
    for k, m in rep["latency"].items():
        L.append(f"| {k} | {m['n']} | {m['p50_ms']} | {m['p95_ms']} |")
    L += ["", "_Generated by `python -m indexer.evaluate`._", ""]
    return "\n".join(L)


def run(quiet: bool = False) -> dict:
    gt = load_ground_truth()
    if not gt:
        raise SystemExit("ground truth not found (data/ground_truth.json or $GROUND_TRUTH)")
    from .common import ground_truth_path
    with psycopg.connect(dsn(), autocommit=True) as conn:
        svc = service_facts(conn, gt)
        sim = similar_recall(conn, gt, svc)
        links = link_metrics(conn, gt)
        ana = analytics(conn, gt)
        sec = security(conn, gt, svc)
        lat = latency(conn, gt, svc)
        with conn.cursor() as cur:
            cur.execute("select (select count(*) from servicenow.case), (select count(*) from intel.chunk), "
                        "(select count(*) from intel.record_link)")
            nc, nch, nl = cur.fetchone()
    a = sim["alice"]["overall"]
    lv = links["variants"]
    gates = [
        {"gate": "Similar-case recall", "measure": "recall@10, visible cases (alice)",
         "primary": a.get("primary_strict"), "secondary": a.get("secondary"), "threshold": ">= 80%",
         "primary_pass": (a.get("primary_strict") or 0) >= GATE["similar_recall"]},
        {"gate": "Similar-case recall (generous keyword)", "measure": "recall@10, OR of terms (alice)",
         "primary": a.get("primary_or_terms"), "secondary": a.get("secondary"), "threshold": ">= 80%",
         "primary_pass": (a.get("primary_or_terms") or 0) >= GATE["similar_recall"]},
        {"gate": "Link recall", "measure": "case→issue/doc links found",
         "primary": lv["explicit_only (runtime discovery)"]["recall"],
         "secondary": lv["explicit + inferred (link table)"]["recall"], "threshold": ">= 85%",
         "primary_pass": (lv["explicit_only (runtime discovery)"]["recall"] or 0) >= GATE["link_recall"]},
        {"gate": "Link precision", "measure": "of links proposed",
         "primary": lv["explicit_only (runtime discovery)"]["precision"],
         "secondary": lv["explicit + inferred (link table)"]["precision"], "threshold": "reported",
         "primary_pass": True},
        {"gate": "Analytical completeness", "measure": "SQL aggregates as user vs ground truth",
         "primary": ana["all_match"], "secondary": "n/a (same SQL)", "threshold": "exact match",
         "primary_pass": bool(ana["all_match"])},
        {"gate": "Security (secondary path)", "measure": "alice probes + public_summary scan",
         "primary": "n/a", "secondary": "pass" if sec["all_pass"] else "FAIL", "threshold": "zero disclosures",
         "primary_pass": True},
        {"gate": "Latency (intel functions)", "measure": "p95 ms similar_cases / hybrid_search",
         "primary": "n/a", "secondary": f"{lat['similar_cases']['p95_ms']} / {lat['hybrid_search']['p95_ms']}",
         "threshold": "<= 30 s per investigation", "primary_pass": True},
    ]
    rep = {"database": dsn().rsplit("/", 1)[-1], "ground_truth": str(ground_truth_path().name),
           "counts": {"cases": nc, "chunks": nch, "links": nl}, "gates": gates, "similar_recall": sim,
           "links": links, "analytics": ana, "security": sec, "latency": lat}
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "gates.json").write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    (REPORTS / "gates.md").write_text(to_markdown(rep), encoding="utf-8")
    if not quiet:
        print(to_markdown(rep))
    return rep


def main():
    run()


if __name__ == "__main__":
    main()
