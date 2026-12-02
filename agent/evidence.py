"""Evidence register, state reducers and the deterministic citation check.

Everything here is plain Python (no LLM): it is the code that decides what may be cited.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Iterable

SOURCES = ("servicenow", "jira", "sharepoint")
EXCERPT_MAX = 400
LINK_STATUSES = ("verified", "inferred", "candidate", "confirmed")
RESET = "__reset__"
CHILD_TYPES = ("journal", "comment")


# ---------------------------------------------------------------------------------------------
# Reducers (graph state channels)
# ---------------------------------------------------------------------------------------------

def _key(item: dict[str, Any]) -> tuple[str, str]:
    return (str(item.get("source")), str(item.get("id")))


def evidence_reducer(left: list[dict] | None, right: Any) -> list[dict]:
    """Append-only, deduped by (source, id). `n` is assigned here and only here: incoming `n`
    values (e.g. from a subagent's own register) are ignored. Re-registering an item can add
    link information but never renumbers it."""
    out = [dict(e) for e in (left or [])]
    if isinstance(right, dict) and RESET in right:
        out = []
        right = right[RESET]
    index = {_key(e): i for i, e in enumerate(out)}
    for item in right or []:
        if not isinstance(item, dict) or item.get("id") in (None, "") or item.get("source") not in SOURCES:
            continue
        k = _key(item)
        if k in index:
            existing = out[index[k]]
            # journal entries / comments carry their parent's id: the parent record wins the slot
            if existing.get("record_type") in CHILD_TYPES and item.get("record_type") not in CHILD_TYPES:
                for f in ("record_type", "title", "url", "updated_at", "excerpt"):
                    if item.get(f) is not None:
                        existing[f] = item[f]
            for f in ("link_status", "link_id"):
                if item.get(f) is not None and existing.get(f) is None:
                    existing[f] = item[f]
            continue
        new = {f: v for f, v in item.items() if f != "n"}
        new["n"] = len(out) + 1
        index[k] = len(out)
        out.append(new)
    return out


def progress_reducer(left: list[dict] | None, right: Any) -> list[dict]:
    """Ordered list of {label, status}; same label updates in place."""
    if isinstance(right, dict) and RESET in right:
        left, right = [], right[RESET]
    out = [dict(p) for p in (left or [])]
    pos = {p.get("label"): i for i, p in enumerate(out)}
    for p in right or []:
        if not isinstance(p, dict) or not p.get("label"):
            continue
        if p["label"] in pos:
            cur = out[pos[p["label"]]]
            # an error is never downgraded back to running by a parallel update
            if not (cur.get("status") == "error" and p.get("status") == "running"):
                cur["status"] = p.get("status", cur.get("status"))
        else:
            pos[p["label"]] = len(out)
            out.append({"label": p["label"], "status": p.get("status", "running")})
    return out


def _combine_status(a: str | None, b: str | None) -> str:
    if a in (None, "unused"):
        return b or "unused"
    if b in (None, "unused") or a == b:
        return a
    return "partial"  # any mix of ok / down / partial


def sources_status_reducer(left: dict | None, right: Any) -> dict:
    if isinstance(right, dict) and RESET in right:
        return dict(right[RESET] or {})
    out = dict(left or {})
    for k, v in (right or {}).items():
        out[k] = _combine_status(out.get(k), v)
    return out


def candidates_reducer(left: dict | None, right: Any) -> dict:
    """Index-sourced items awaiting live confirmation, keyed "source:id"."""
    if isinstance(right, dict) and RESET in right:
        return dict(right[RESET] or {})
    out = dict(left or {})
    for k, v in (right or {}).items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            merged = dict(out[k])
            merged.update({f: x for f, x in v.items() if x is not None})
            out[k] = merged
        else:
            out[k] = v
    return out


def initial_sources_status(include_history: bool) -> dict[str, str]:
    names = [*SOURCES, "history"] if include_history else list(SOURCES)
    return {n: "unused" for n in names}


# ---------------------------------------------------------------------------------------------
# Tool result parsing
# ---------------------------------------------------------------------------------------------

def parse_tool_payload(content: Any, artifact: Any = None) -> Any:
    """Return the JSON payload of an MCP tool result (structured content preferred)."""
    if isinstance(artifact, dict) and isinstance(artifact.get("structured_content"), dict):
        payload = artifact["structured_content"]
        if set(payload) == {"result"}:  # FastMCP wraps non-object returns
            payload = payload["result"]
        return payload
    text = content
    if isinstance(content, list):
        text = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    if isinstance(text, str):
        try:
            payload = json.loads(text)
        except (ValueError, TypeError):
            return None
        if isinstance(payload, dict) and set(payload) == {"result"}:
            payload = payload["result"]
        return payload
    return None


def is_evidence_item(obj: Any) -> bool:
    return isinstance(obj, dict) and obj.get("source") in SOURCES and "id" in obj and "record_type" in obj


def to_register_item(item: dict[str, Any]) -> dict[str, Any] | None:
    """Project a contract evidence item (CONTRACTS §7) onto the UI Evidence shape (§9)."""
    if not is_evidence_item(item) or item.get("id") in (None, ""):
        return None
    fields = item.get("fields") if isinstance(item.get("fields"), dict) else {}
    if fields.get("redacted"):
        return None
    excerpt = item.get("excerpt")
    if isinstance(excerpt, str) and len(excerpt) > EXCERPT_MAX:
        excerpt = excerpt[: EXCERPT_MAX - 1] + "…"
    out: dict[str, Any] = {
        "source": item["source"],
        "record_type": str(item.get("record_type") or ""),
        "id": str(item["id"]),
        "title": str(item.get("title") or item["id"]),
        "url": str(item.get("url") or f"/records/{item['source']}/{item['id']}"),
    }
    if item.get("updated_at"):
        out["updated_at"] = str(item["updated_at"])
    if excerpt:
        out["excerpt"] = excerpt
    status = fields.get("status") if item.get("record_type") == "link" else fields.get("link_status")
    if status in LINK_STATUSES:
        out["link_status"] = status
    if isinstance(fields.get("link_id"), int):
        out["link_id"] = fields["link_id"]
    return out


def payload_items(payload: Any) -> list[dict[str, Any]]:
    if is_evidence_item(payload):
        return [payload]
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        return [i for i in payload["items"] if isinstance(i, dict)]
    return []


def payload_error(payload: Any) -> dict[str, str] | None:
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        err = payload["error"]
        return {"code": str(err.get("code") or "source_unavailable"), "message": str(err.get("message") or "")}
    return None


def candidate_key(source: str, rid: str) -> str:
    return f"{source}:{rid}"


# ---------------------------------------------------------------------------------------------
# Citation check
# ---------------------------------------------------------------------------------------------

_CITE_RE = re.compile(r"\[(\d{1,4})\]")
_CITE_CONTAINERS = ("timeline", "engineering", "knowledge", "similar", "hypotheses", "next_steps")


def _clean_text(text: str, valid: set[int], removed: set[int]) -> str:
    def repl(m: re.Match[str]) -> str:
        n = int(m.group(1))
        if n in valid:
            return m.group(0)
        removed.add(n)
        return ""

    return _CITE_RE.sub(repl, text)


def _clean_cites(obj: dict[str, Any], valid: set[int], removed: set[int]) -> None:
    cites = obj.get("cites")
    clean: list[int] = []
    for c in cites if isinstance(cites, list) else []:
        try:
            n = int(c)
        except (TypeError, ValueError):
            continue
        if n in valid:
            if n not in clean:
                clean.append(n)
        else:
            removed.add(n)
    obj["cites"] = clean
    for k, v in list(obj.items()):
        if isinstance(v, str):
            obj[k] = _clean_text(v, valid, removed)
        elif isinstance(v, list) and k != "cites":
            obj[k] = [_clean_text(x, valid, removed) if isinstance(x, str) else x for x in v]


def check_answer(answer: Any, evidence: Iterable[dict[str, Any]]) -> tuple[dict[str, Any], list[int]]:
    """Validate an `Answer` (CONTRACTS §9) against the evidence register.

    - every `cites` entry and every inline `[n]` must be an `n` in the register; others are removed
    - a gap line is added naming the removed citations
    - `gaps` is always present
    - similar cases marked `redacted` never carry an id
    Returns (checked_answer, removed_numbers).
    """
    if isinstance(answer, str):
        try:
            answer = json.loads(answer)
        except ValueError:
            answer = {"kind": "topic", "title": "Answer",
                      "gaps": ["The answer could not be parsed as structured data."]}
    ans: dict[str, Any] = copy.deepcopy(answer) if isinstance(answer, dict) else {}
    valid = {int(e["n"]) for e in evidence if isinstance(e, dict) and isinstance(e.get("n"), int)}
    valid_links = {e.get("link_id") for e in evidence if isinstance(e, dict) and isinstance(e.get("link_id"), int)}
    removed: set[int] = set()

    # Models sometimes fill optional sections with empty placeholders; drop them.
    table, chart, draft = ans.get("table"), ans.get("chart"), ans.get("draft")
    if isinstance(table, dict) and not (table.get("columns") and table.get("rows")):
        ans.pop("table")
    if isinstance(chart, dict) and not (chart.get("series") and chart.get("labels")):
        ans.pop("chart")
    if isinstance(draft, dict) and not str(draft.get("text") or "").strip():
        ans.pop("draft")

    ans.setdefault("kind", "topic")
    if not isinstance(ans.get("title"), str):
        ans["title"] = str(ans.get("title") or "Answer")
    ans["title"] = _clean_text(ans["title"], valid, removed)

    if isinstance(ans.get("summary"), dict):
        _clean_cites(ans["summary"], valid, removed)
    for name in _CITE_CONTAINERS:
        items = ans.get(name)
        if items is None:
            continue
        if not isinstance(items, list):
            ans[name] = []
            continue
        ans[name] = [i for i in items if isinstance(i, dict)]
        for item in ans[name]:
            _clean_cites(item, valid, removed)
            if name == "similar" and item.get("redacted"):
                item.pop("id", None)
            if name == "engineering" and "link_id" in item and item.get("link_id") not in valid_links:
                item.pop("link_id", None)  # only link ids that came from the link table
    for name in ("table", "draft"):
        if isinstance(ans.get(name), dict):
            for k, v in list(ans[name].items()):
                if isinstance(v, str):
                    ans[name][k] = _clean_text(v, valid, removed)

    gaps = ans.get("gaps")
    gaps = [str(g) for g in gaps] if isinstance(gaps, list) else []
    if removed:
        nums = ", ".join(f"[{n}]" for n in sorted(removed))
        gaps.append(f"Citation check: removed {nums} — not an evidence item retrieved in this conversation.")
    ans["gaps"] = gaps
    return ans, sorted(removed)


def check_text(text: str, evidence: Iterable[dict[str, Any]]) -> tuple[str, list[int]]:
    valid = {int(e["n"]) for e in evidence if isinstance(e, dict) and isinstance(e.get("n"), int)}
    removed: set[int] = set()
    cleaned = _clean_text(text, valid, removed)
    if removed:
        nums = ", ".join(f"[{n}]" for n in sorted(removed))
        cleaned = cleaned.rstrip() + f"\n\n_Citation check: removed {nums} — not retrieved in this conversation._"
    return cleaned, sorted(removed)


def register_digest(evidence: list[dict[str, Any]], limit: int = 120) -> str:
    """Compact evidence list for the system prompt (ids and titles only, no excerpts)."""
    if not evidence:
        return "(empty — nothing has been retrieved in this conversation yet)"
    lines = []
    for e in evidence[-limit:]:
        link = f" · link {e['link_status']}" if e.get("link_status") else ""
        if isinstance(e.get("link_id"), int):
            link += f" (link_id {e['link_id']})"
        title = str(e.get("title", ""))[:90].replace("\n", " ")
        lines.append(f"[{e['n']}] {e['source']} {e['record_type']} {e['id']} — {title}{link}")
    if len(evidence) > limit:
        lines.insert(0, f"(showing the latest {limit} of {len(evidence)})")
    return "\n".join(lines)
