"""Linking pipeline (TSD 7.6): explicit references, candidate blocking, semantic match, scoring.

    python -m indexer.link [--no-tune]

Writes intel.record_link. Rows with status confirmed/rejected (engineer feedback) are never
modified or deleted, and a pair that has feedback is never re-proposed under another link type.
Thresholds are tuned on data/ground_truth.json when present (train/test split by case number),
saved to reports/link_thresholds.json and reported per label in reports/links.json.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict
from datetime import timedelta

import numpy as np
from psycopg.types.json import Jsonb

from .common import LINK_PIPELINE_VER, PRODUCT_PROJECT, REPORTS, Timer, connect, load_ground_truth
from .index import collect_names, load_sources
from .text import Masker, extract_refs, standard_category, version_in_scope, vtuple

FEEDBACK = ("confirmed", "rejected")
MACHINE = ("verified", "inferred", "candidate", "conflicting")
DOC_TYPES_FOR_LINKS = {"runbook", "how_to", "wiki", "release_note", "solution_design"}
CODE_RE = re.compile(r"\b(?=[A-Z0-9_\-]*\d)(?=[A-Z0-9_\-]*[A-Z])[A-Z][A-Z0-9_]*(?:-[A-Z0-9_]+)*-?\d{2,}[A-Z0-9]*\b"
                     r"|\b0x[0-9A-Fa-f]{4,}\b")
NOT_CODE = re.compile(r"^(?:CS\d{7}|DOC-\d+|(?:PORT|BILL|REP|SEC)-\d+|CUST-\d+)$")
FEATURES = ("similarity", "margin", "top1", "version", "category", "time", "codes")
# Logistic-regression weights per kind (bias first). Defaults are hand-set; `tune` refits them on the
# ground-truth train split when it is available.
DEFAULT_MODEL = {
    "issue": [-9.0, 8.0, 12.0, 1.0, 1.5, 0.8, 0.5, 0.5],
    "doc": [-11.0, 14.0, 10.0, 1.0, 0.5, 0.0, 0.0, 0.5],
}
TARGET_PRECISION = 0.85
DEFAULT_THRESHOLDS = {"issue": {"upper": 0.70, "lower": 0.40}, "doc": {"upper": 0.70, "lower": 0.40}}


def error_codes(text: str | None) -> set[str]:
    if not text:
        return set()
    return {m.group(0) for m in CODE_RE.finditer(text) if not NOT_CODE.match(m.group(0))}


def load_embeddings(conn) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], dict[str, list[np.ndarray]]]:
    cases, issues, docs = {}, {}, defaultdict(list)
    with conn.cursor() as cur:
        cur.execute("""select record_type, record_id, embedding::text from intel.chunk
                       where record_type in ('case', 'issue', 'document') and embedding is not null""")
        for rt, rid, emb in cur:
            v = np.array(emb.strip("[]").split(","), dtype=np.float32)
            v /= (np.linalg.norm(v) or 1.0)
            if rt == "case":
                cases[rid] = v
            elif rt == "issue":
                issues[rid] = v
            else:
                docs[rid].append(v)
    return cases, issues, docs


# ---------------------------------------------------------------------------
# Step 1: explicit references
# ---------------------------------------------------------------------------

def explicit_links(d: dict, masker: Masker) -> tuple[dict, dict]:
    """Returns {(from_src, from_id, to_src, to_id): [evidence match, ...]} and stats."""
    projects = [p["key"] for p in d["projects"]] or ["PORT", "BILL", "REP", "SEC"]
    case_ids = {c["number"] for c in d["cases"]}
    issue_ids = {i["key"] for i in d["issues"]}
    doc_ids = {x["id"] for x in d["documents"]}
    exists = {"servicenow": case_ids, "jira": issue_ids, "sharepoint": doc_ids}
    out: dict[tuple, list] = defaultdict(list)
    stats = defaultdict(int)

    def add(src_kind: str, src_id: str, text: str | None, location: dict):
        for r in extract_refs(text, projects):
            if r.id not in exists[r.kind]:
                stats["dangling_refs"] += 1
                continue
            if (src_kind, src_id) == (r.kind, r.id):
                continue
            if src_kind == "servicenow":
                key = ("servicenow", src_id, r.kind, r.id)
            elif src_kind == "jira":
                if r.kind == "servicenow":
                    key = ("servicenow", r.id, "jira", src_id)
                elif r.kind == "sharepoint":
                    key = ("jira", src_id, "sharepoint", r.id)
                else:
                    stats["jira_to_jira_skipped"] += 1   # already in jira.issue_link
                    continue
            else:  # sharepoint document mentions a case or an issue
                if r.kind == "sharepoint":
                    continue
                key = (r.kind, r.id, "sharepoint", src_id)
            out[key].append({"span": masker.mask(r.span), "location": location})
            stats["matches"] += 1

    for c in d["cases"]:
        for f in ("short_description", "description", "resolution_notes"):
            add("servicenow", c["number"], c.get(f), {"source": "servicenow", "record": c["number"], "field": f})
    for j in d["journal"]:
        if j["restricted"]:
            # Restricted notes are not used: links_for would show the evidence span (and the link itself)
            # to users without sn:restricted. Counted so the coverage loss is visible.
            stats["restricted_note_refs_skipped"] += len(extract_refs(j["body"], projects))
            continue
        add("servicenow", j["case_number"], j["body"],
            {"source": "servicenow", "record": j["case_number"], "field": j["kind"], "journal_id": j["id"],
             "created_at": j["created_at"].isoformat()})
    for i in d["issues"]:
        for f in ("summary", "description"):
            add("jira", i["key"], i.get(f), {"source": "jira", "record": i["key"], "field": f})
    for cm in d["comments"]:
        add("jira", cm["issue_key"], cm["body"], {"source": "jira", "record": cm["issue_key"], "field": "comment",
                                                  "comment_id": cm["id"], "created_at": cm["created_at"].isoformat()})
    for doc in d["documents"]:
        add("sharepoint", doc["id"], doc["content"], {"source": "sharepoint", "record": doc["id"], "field": "content"})
    return dict(out), dict(stats)


# ---------------------------------------------------------------------------
# Steps 2-3: candidate blocking + semantic features
# ---------------------------------------------------------------------------

def _issue_version_score(case_v: str, issue: dict) -> float:
    """1.0 exact affects-version, 0.6 same minor line, 0.3 same major (customers report from
    neighbouring versions), 0.5 when the issue lists none, 0 = different major (blocked)."""
    av = issue.get("affects_versions") or []
    if not av:
        return 0.5
    if case_v in av:
        return 1.0
    cvt = vtuple(case_v)
    if any(vtuple(a)[:2] == cvt[:2] for a in av):
        return 0.6
    if any(vtuple(a)[:1] == cvt[:1] for a in av):
        return 0.3
    return 0.0


def _fix_conflict(case: dict, issue: dict, versions: dict) -> bool:
    """Signals disagree: the fix shipped in a version at or below the case's version."""
    cvt = vtuple(case["version"])
    for fv in issue.get("fix_versions") or []:
        rel = versions.get((issue["project_key"], fv))
        if rel and rel["released"] and vtuple(fv) and vtuple(fv) <= cvt:
            return True
    return False


def candidate_features(d: dict, emb_cases, emb_issues, emb_docs) -> list[dict]:
    versions = {(v["project_key"], v["name"]): v for v in d.get("versions", [])}
    issues_by_project = defaultdict(list)
    for i in d["issues"]:
        issues_by_project[i["project_key"]].append(i)
    issue_cat = {i["key"]: {standard_category(x) for x in (i.get("components") or [])} for i in d["issues"]}
    issue_codes = {i["key"]: error_codes((i.get("summary") or "") + " " + (i.get("description") or ""))
                   for i in d["issues"]}
    doc_codes = {x["id"]: error_codes(x["content"]) for x in d["documents"]}
    feats: list[dict] = []
    for c in d["cases"]:
        cv = emb_cases.get(c["number"])
        if cv is None:
            continue
        ccat = standard_category(c.get("category"))
        ccodes = error_codes(" ".join(filter(None, (c["short_description"], c.get("description"),
                                                    c.get("resolution_notes")))))
        rows = []
        proj = PRODUCT_PROJECT.get(c["product"])
        for i in issues_by_project.get(proj, []):
            vscore = _issue_version_score(c["version"], i)
            if not vscore:
                continue
            if not (c["opened_at"] - timedelta(days=540) <= i["created_at"] <= c["opened_at"] + timedelta(days=180)):
                continue
            iv = emb_issues.get(i["key"])
            if iv is None:
                continue
            days = abs((i["created_at"] - c["opened_at"]).days)
            rows.append(dict(kind="issue", case=c["number"], target=i["key"], to_source="jira",
                             similarity=float(cv @ iv), version=vscore,
                             category=1.0 if ccat in issue_cat[i["key"]] else 0.0,
                             time=math.exp(-days / 180), days=days,
                             codes=sorted(ccodes & issue_codes[i["key"]]),
                             conflict=_fix_conflict(c, i, versions),
                             fixed=bool(i.get("fix_versions")) and i["issue_type"] == "Bug"))
        for doc in d["documents"]:
            if doc["doc_type"] not in DOC_TYPES_FOR_LINKS or doc.get("access_tag"):
                continue
            if doc.get("product") and doc["product"] != c["product"]:
                continue
            if doc.get("customer_id") and doc["customer_id"] != c["customer_id"]:
                continue
            scope = version_in_scope(c["version"], doc.get("version_scope"))
            if scope is False:
                continue
            dvs = emb_docs.get(doc["id"])
            if not dvs:
                continue
            sim = max(float(cv @ v) for v in dvs)
            rows.append(dict(kind="doc", case=c["number"], target=doc["id"], to_source="sharepoint",
                             similarity=sim, version=1.0 if scope else 0.5, category=0.0, time=0.0, days=None,
                             codes=sorted(ccodes & doc_codes[doc["id"]]), conflict=False, fixed=False))
        for kind in ("issue", "doc"):
            ks = sorted((r for r in rows if r["kind"] == kind), key=lambda r: -r["similarity"])
            for rank, r in enumerate(ks, 1):
                r["rank"] = rank
                r["top1"] = 1.0 if rank == 1 else 0.0
                r["margin"] = r["similarity"] - (ks[1]["similarity"] if rank == 1 and len(ks) > 1 else ks[0]["similarity"])
        feats.extend(rows)
    return feats


def fvec(r: dict) -> list[float]:
    return [1.0] + [float(bool(r[f])) if f == "codes" else float(r[f]) for f in FEATURES]


def score(r: dict, model: dict | None = None) -> float:
    w = (model or DEFAULT_MODEL)[r["kind"]]
    z = sum(a * b for a, b in zip(w, fvec(r)))
    return round(min(1 / (1 + math.exp(-z)), 0.999), 3)


def fit_logreg(rows: list[dict], y: list[int], l2: float = 0.01, iters: int = 3000, lr: float = 0.5) -> list[float]:
    X = np.array([fvec(r) for r in rows], dtype=np.float64)
    Y = np.array(y, dtype=np.float64)
    mu, sd = X[:, 1:].mean(0), X[:, 1:].std(0)
    sd[sd == 0] = 1.0
    X = np.c_[X[:, :1], (X[:, 1:] - mu) / sd]          # standardise, fit, then map back
    w = np.zeros(X.shape[1])
    pos = max(Y.sum(), 1.0)
    sw = np.where(Y == 1, len(Y) / (2 * pos), len(Y) / (2 * max(len(Y) - pos, 1.0)))   # class balance
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ w)))
        g = X.T @ ((p - Y) * sw) / len(Y) + l2 * np.r_[0, w[1:]]
        w -= lr * g
    wf = w[1:] / sd
    b = w[0] - float((wf * mu).sum())
    return [round(float(x), 4) for x in np.r_[b, wf]]


# ---------------------------------------------------------------------------
# Step 4: thresholds (tuned on ground truth) and labelling
# ---------------------------------------------------------------------------

def gt_pairs(gt: dict | None) -> dict[str, set[tuple[str, str]]]:
    if not gt:
        return {"issue": set(), "doc": set()}
    issue = {(x["case"], x["issue"]) for x in gt.get("explicit_links", []) + gt.get("implicit_links", [])}
    doc = {(x["case"], x["doc"]) for x in gt.get("doc_links", [])}
    return {"issue": issue, "doc": doc}


def is_train(case: str) -> bool:
    return int(re.sub(r"\D", "", case) or 0) % 2 == 0


def label(rows: list[dict], th: dict, max_inferred: int = 1, max_candidates: int = 2) -> dict[tuple, str]:
    """Per case and kind: best row above upper -> inferred (or conflicting); others above lower -> candidate."""
    out = {}
    by = defaultdict(list)
    for r in rows:
        by[(r["case"], r["kind"])].append(r)
    for (case, kind), rs in by.items():
        t = th[kind]
        rs.sort(key=lambda r: -r["score"])
        n_inf = n_cand = 0
        for r in rs:
            if r["score"] >= t["upper"] and n_inf < max_inferred:
                out[(case, r["target"])] = "conflicting" if r["conflict"] else "inferred"
                n_inf += 1
            elif r["score"] >= t["lower"] and n_cand < max_candidates:
                out[(case, r["target"])] = "candidate"
                n_cand += 1
    return out


def prf(pred: set, truth: set) -> dict:
    tp = len(pred & truth)
    p = tp / len(pred) if pred else None
    r = tp / len(truth) if truth else None
    f = (2 * p * r / (p + r)) if p and r else 0.0
    return {"tp": tp, "predicted": len(pred), "truth": len(truth),
            "precision": round(p, 3) if p is not None else None, "recall": round(r, 3) if r is not None else None,
            "f1": round(f, 3)}


def fit_model(rows: list[dict], truth: dict[str, set]) -> dict:
    """Fit per-kind logistic weights on train-split cases (all shortlist pairs, explicit ones included:
    the semantic signals are the same whether or not a note happens to quote the key)."""
    model = json.loads(json.dumps(DEFAULT_MODEL))
    for kind in ("issue", "doc"):
        tr = [r for r in rows if r["kind"] == kind and is_train(r["case"])]
        y = [1 if (r["case"], r["target"]) in truth[kind] else 0 for r in tr]
        if sum(y) >= 10:
            model[kind] = fit_logreg(tr, y)
    return model


def tune(rows: list[dict], truth: dict[str, set], explicit_pairs: dict[str, set]) -> dict:
    """Grid search per kind on train cases, over pairs not already explicitly linked.
    upper: maximise F0.5 of 'inferred' (precision-weighted); lower: best F1 of inferred+candidate."""
    th = json.loads(json.dumps(DEFAULT_THRESHOLDS))
    for kind in ("issue", "doc"):
        tr = [r for r in rows if r["kind"] == kind and is_train(r["case"])
              and (r["case"], r["target"]) not in explicit_pairs[kind]]
        t_truth = {p for p in truth[kind] if is_train(p[0]) and p not in explicit_pairs[kind]}
        if not tr or not t_truth:
            continue
        grid = [x / 100 for x in range(5, 99)]
        # upper: the lowest threshold whose 'inferred' precision on train reaches TARGET_PRECISION
        # (maximises recall at that precision); if none reaches it, the best F0.5.
        best_u, best_fb, ok_u = th[kind]["upper"], -1.0, None
        for u in grid:
            lab = label(tr, {kind: {"upper": u, "lower": 2.0}})
            pred = {k for k, v in lab.items() if v in ("inferred", "conflicting")}
            m = prf(pred, t_truth)
            p, r = m["precision"] or 0, m["recall"] or 0
            if ok_u is None and p >= TARGET_PRECISION and len(pred) >= 5:
                ok_u = u
            fb = (1.25 * p * r / (0.25 * p + r)) if p and r else 0
            if fb > best_fb:
                best_fb, best_u = fb, u
        best_u = ok_u if ok_u is not None else best_u
        best_l, best_f = best_u, -1.0
        for lo in [g for g in grid if g <= best_u]:
            lab = label(tr, {kind: {"upper": best_u, "lower": lo}})
            m = prf(set(lab), t_truth)
            if m["f1"] > best_f:
                best_f, best_l = m["f1"], lo
        th[kind] = {"upper": best_u, "lower": best_l}
    return th


def evaluate_links(labels: dict[tuple, str], explicit_keys: set[tuple], truth: dict[str, set],
                   kinds: dict[tuple, str], subset=None) -> dict:
    """Precision per label and recall per cumulative status set, per kind."""
    rep = {}
    for kind in ("issue", "doc"):
        t = {p for p in truth[kind] if subset is None or subset(p[0])}
        verified = {k for k in explicit_keys if kinds.get(k) == kind and (subset is None or subset(k[0]))}
        by_status = defaultdict(set)
        for k, s in labels.items():
            if kinds.get(k) == kind and (subset is None or subset(k[0])) and k not in verified:
                by_status[s].add(k)
        per_label = {"verified": prf(verified, t)}
        for s in ("inferred", "candidate", "conflicting"):
            per_label[s] = prf(by_status[s], t)
        cumulative = {
            "explicit_only": prf(verified, t),
            "explicit+inferred": prf(verified | by_status["inferred"], t),
            "explicit+inferred+candidate": prf(verified | by_status["inferred"] | by_status["candidate"]
                                               | by_status["conflicting"], t),
        }
        rep[kind] = {"per_label": per_label, "cumulative": cumulative}
    return rep


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------

UPSERT = """
insert into intel.record_link (from_source, from_id, to_source, to_id, link_type, status, confidence, evidence,
                               method, pipeline_ver)
values (%(from_source)s, %(from_id)s, %(to_source)s, %(to_id)s, %(link_type)s, %(status)s, %(confidence)s,
        %(evidence)s, %(method)s, %(pipeline_ver)s)
on conflict (from_source, from_id, to_source, to_id, link_type) do update set
  status = excluded.status, confidence = excluded.confidence, evidence = excluded.evidence,
  method = excluded.method, pipeline_ver = excluded.pipeline_ver
where intel.record_link.status not in ('confirmed', 'rejected')
"""


def write_links(conn, desired: list[dict]) -> dict:
    with conn.cursor() as cur:
        cur.execute("select link_id, from_source, from_id, to_source, to_id, link_type, status, method "
                    "from intel.record_link")
        existing = cur.fetchall()
    feedback_pairs = {(r[1], r[2], r[3], r[4]) for r in existing if r[6] in FEEDBACK}
    keep = [x for x in desired if (x["from_source"], x["from_id"], x["to_source"], x["to_id"]) not in feedback_pairs]
    keys = {(x["from_source"], x["from_id"], x["to_source"], x["to_id"], x["link_type"]) for x in keep}
    stale = [r[0] for r in existing if r[6] in MACHINE and r[7] != "user" and (r[1], r[2], r[3], r[4], r[5]) not in keys]
    with conn.cursor() as cur:
        for i in range(0, len(keep), 1000):
            cur.executemany(UPSERT, [dict(x, evidence=Jsonb(x["evidence"])) for x in keep[i:i + 1000]])
        if stale:
            cur.execute("delete from intel.record_link where link_id = any(%s) and status not in ('confirmed','rejected')",
                        (stale,))
    conn.commit()
    return {"written": len(keep), "skipped_due_to_feedback": len(desired) - len(keep), "deleted_stale": len(stale),
            "feedback_rows_preserved": sum(1 for r in existing if r[6] in FEEDBACK)}


def build_desired(d, explicit, labels, feats_by_key, th) -> list[dict]:
    issues = {i["key"]: i for i in d["issues"]}
    cases = {c["number"]: c for c in d["cases"]}
    desired: dict[tuple, dict] = {}

    def case_issue_type(case_id: str, issue_id: str, explicit_match: list | None) -> str:
        i, c = issues.get(issue_id), cases.get(case_id)
        if not i or not c:
            return "references"
        fixed = bool(i.get("fix_versions")) and i["issue_type"] == "Bug"
        res = (c.get("resolution_notes") or "") + " " + (c.get("resolution_code") or "")
        mentions_fix = issue_id in res or any(fv in res for fv in i.get("fix_versions") or []) or \
            re.search(r"\b(upgrad|patch|fix(ed)? in)", res, re.I)
        return "fixed_by" if fixed and mentions_fix and c["state"] in ("Resolved", "Closed") else "references"

    for (fs, fid, ts, tid), matches in explicit.items():
        if fs == "servicenow" and ts == "jira":
            lt = case_issue_type(fid, tid, matches)
        elif ts == "sharepoint":
            lt = "documented_in"
        else:
            lt = "references"
        desired[(fs, fid, ts, tid)] = dict(
            from_source=fs, from_id=fid, to_source=ts, to_id=tid, link_type=lt, status="verified", confidence=1.0,
            evidence={"matches": matches[:5], "match_count": len(matches)}, method="explicit",
            pipeline_ver=LINK_PIPELINE_VER)

    for (case, target), status in labels.items():
        f = feats_by_key[(case, target)]
        ts = f["to_source"]
        key = ("servicenow", case, ts, target)
        if key in desired:
            continue
        lt = case_issue_type(case, target, None) if ts == "jira" else "documented_in"
        desired[key] = dict(
            from_source="servicenow", from_id=case, to_source=ts, to_id=target, link_type=lt, status=status,
            confidence=f["score"], method="blocking+semantic", pipeline_ver=LINK_PIPELINE_VER,
            evidence={"signals": {"similarity": round(f["similarity"], 3), "rank": f["rank"],
                                  "version_score": f["version"],
                                  "category_match": bool(f["category"]), "days_apart": f["days"],
                                  "shared_codes": f["codes"], "fix_released_at_or_below_case_version": f["conflict"]},
                      "thresholds": th[f["kind"]], "model": "logistic(" + ", ".join(FEATURES) + ")",
                      "note": "candidate link from blocking + semantic similarity; confirm before relying on it"})
    return list(desired.values())


def similar_links(d: dict, emb_cases) -> list[dict]:
    """similar_to between cases: duplicate_of field (verified), exact duplicate text, near-duplicates."""
    from .index import find_duplicates
    out = {}
    for c in d["cases"]:
        if c.get("duplicate_of"):
            out[(c["number"], c["duplicate_of"])] = dict(
                from_source="servicenow", from_id=c["number"], to_source="servicenow", to_id=c["duplicate_of"],
                link_type="similar_to", status="verified", confidence=1.0, method="explicit",
                pipeline_ver=LINK_PIPELINE_VER,
                evidence={"matches": [{"span": f"duplicate_of = {c['duplicate_of']}",
                                       "location": {"source": "servicenow", "record": c["number"],
                                                    "field": "duplicate_of"}}], "match_count": 1})
    for g in find_duplicates(d["cases"]):
        for dup in g["duplicates"]:
            out.setdefault((dup, g["canonical"]), dict(
                from_source="servicenow", from_id=dup, to_source="servicenow", to_id=g["canonical"],
                link_type="similar_to", status="inferred", confidence=0.99, method="blocking+semantic",
                pipeline_ver=LINK_PIPELINE_VER, evidence={"signals": {"exact_duplicate_text": True}}))
    # near-duplicates: same customer, opened within 7 days, very high similarity
    by_cust = defaultdict(list)
    for c in d["cases"]:
        if c["number"] in emb_cases:
            by_cust[c["customer_id"]].append(c)
    for cs in by_cust.values():
        cs.sort(key=lambda c: c["opened_at"])
        for a_i, a in enumerate(cs):
            for b in cs[a_i + 1:]:
                if (b["opened_at"] - a["opened_at"]).days > 7:
                    break
                sim = float(emb_cases[a["number"]] @ emb_cases[b["number"]])
                if sim >= 0.93 and (b["number"], a["number"]) not in out:
                    out[(b["number"], a["number"])] = dict(
                        from_source="servicenow", from_id=b["number"], to_source="servicenow", to_id=a["number"],
                        link_type="similar_to", status="candidate", confidence=round(min(sim, 0.999), 3),
                        method="blocking+semantic", pipeline_ver=LINK_PIPELINE_VER,
                        evidence={"signals": {"similarity": round(sim, 3), "same_customer": True,
                                              "days_apart": (b["opened_at"] - a["opened_at"]).days}})
    return list(out.values())


def run(tune_thresholds: bool = True, quiet: bool = False) -> dict:
    t = Timer()
    out = print if not quiet else (lambda *a, **k: None)
    gt = load_ground_truth()
    with connect() as conn:
        d = load_sources(conn)
        with conn.cursor() as cur:
            cur.execute("select project_key, name, release_date, released from jira.version")
            d["versions"] = [dict(zip(("project_key", "name", "release_date", "released"), r)) for r in cur.fetchall()]
        emb_cases, emb_issues, emb_docs = load_embeddings(conn)
        t.lap("load")
        masker = Masker(collect_names(d))
        explicit, xstats = explicit_links(d, masker)
        t.lap("explicit")
        feats = candidate_features(d, emb_cases, emb_issues, emb_docs)
        t.lap("blocking+semantic")

        truth = gt_pairs(gt)
        explicit_pairs = {"issue": {(k[1], k[3]) for k in explicit if k[0] == "servicenow" and k[2] == "jira"},
                          "doc": {(k[1], k[3]) for k in explicit if k[0] == "servicenow" and k[2] == "sharepoint"}}
        th_path = REPORTS / "link_thresholds.json"
        if tune_thresholds and gt:
            model = fit_model(feats, truth)
        elif th_path.exists():
            saved = json.loads(th_path.read_text())
            model, th = saved.get("model", DEFAULT_MODEL), saved["thresholds"]
        else:
            model, th = DEFAULT_MODEL, DEFAULT_THRESHOLDS
        for f in feats:
            f["score"] = score(f, model)
        # An explicit reference wins: no inferred issue link for a case that already quotes an issue key.
        has_explicit_issue = {k[1] for k in explicit if k[0] == "servicenow" and k[2] == "jira"}
        feats = [f for f in feats if not (f["kind"] == "issue" and f["case"] in has_explicit_issue)]
        if tune_thresholds and gt:
            th = tune(feats, truth, explicit_pairs)
        labels = label(feats, th)
        t.lap("score")
        feats_by_key = {(f["case"], f["target"]): f for f in feats}
        desired = build_desired(d, explicit, labels, feats_by_key, th) + similar_links(d, emb_cases)
        wstats = write_links(conn, desired)
        t.lap("write")

    # evaluation against ground truth (pairs, ignoring link type)
    kinds = {}
    exp_keys = set()
    for k in explicit:
        if k[0] == "servicenow" and k[2] in ("jira", "sharepoint"):
            pk = (k[1], k[3])
            kinds[pk] = "issue" if k[2] == "jira" else "doc"
            exp_keys.add(pk)
    for f in feats:
        kinds[(f["case"], f["target"])] = f["kind"]
    evaluation = None
    if gt:
        evaluation = {
            "all": evaluate_links(labels, exp_keys, truth, kinds),
            "test_split": evaluate_links(labels, exp_keys, truth, kinds, subset=lambda c: not is_train(c)),
            "train_split": evaluate_links(labels, exp_keys, truth, kinds, subset=is_train),
        }
    counts = defaultdict(int)
    for x in desired:
        counts[f"{x['link_type']}:{x['status']}"] += 1
    result = {"explicit_stats": xstats, "candidate_pairs": len(feats), "thresholds": th,
              "links_by_type_status": dict(sorted(counts.items())), "write": wstats, "timings_s": t.marks,
              "evaluation": evaluation, "pipeline_ver": LINK_PIPELINE_VER}
    REPORTS.mkdir(parents=True, exist_ok=True)
    th_path.write_text(json.dumps({"thresholds": th, "model": model, "features": ["bias", *FEATURES],
                                   "tuned_on": "ground_truth train split (even case numbers)" if gt else "defaults"},
                                  indent=2))
    (REPORTS / "links.json").write_text(json.dumps(result, indent=2, default=str))
    out(json.dumps({k: v for k, v in result.items() if k != "evaluation"}, indent=2, default=str))
    if evaluation:
        for split in ("all", "test_split"):
            for kind in ("issue", "doc"):
                ev = evaluation[split][kind]
                out(f"[{split}] case-{kind}: " + "; ".join(
                    f"{lab} P={m['precision']} n={m['predicted']}" for lab, m in ev["per_label"].items()) + " | " +
                    "; ".join(f"{c} R={m['recall']} P={m['precision']}" for c, m in ev["cumulative"].items()))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-tune", action="store_true", help="use saved/default thresholds")
    a = ap.parse_args()
    run(tune_thresholds=not a.no_tune)


if __name__ == "__main__":
    main()
