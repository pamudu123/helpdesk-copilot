"""Deterministic trust check for `render_ui` (A2UI v1.0) tool calls — CONTRACTS §11.

Runs on the whole argument object `{"target", "operations"}` before any of it reaches the UI:
- every `cites` array and every inline `[n]` in any string must be an evidence number in the
  thread's register; others are removed;
- items with `redacted: true` (SimilarCases) never carry an `id`;
- `IssueCard.link_id` must be a link id present in the register; otherwise it is removed;
- record links are relative `/records/...` (absolute record URLs are rewritten, other absolute
  URLs are removed);
- `CaseCompare` sides must be ServiceNow cases in the register (retrieved and accessible in this
  thread); any other side is shown only as "not found or you do not have access" and the
  shared/different lists are dropped; linked issues not in the register are removed;
- customer-facing `DraftNote`s never name other case numbers (replaced by "another case") and get
  a Gaps warning when they name internal Jira keys;
- `Hypothesis.ruled_out` always lists the causes the user ruled out in this thread;
- every created surface that shows records or numbers has a `Gaps` component (added and linked
  from `root` when missing; text-only surfaces such as a greeting get one only when something was removed), and
  removed citations are reported as lines in it.
Handles createSurface / updateComponents / updateDataModel, `operations` sent as a JSON string,
and `{"@path": ...}` bindings (bound values are checked where they live, in the data model).
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Iterable
from urllib.parse import urlparse

_CITE_RE = re.compile(r"\[(\d{1,4})\]")
_URL_KEYS = {"url", "href", "src", "link_url", "record_url"}
_LINK_LABELS = {"verified", "inferred", "candidate", "none", "confirmed"}
_CASE_RE = re.compile(r"\bCS\d{7}\b", re.I)
_JIRA_RE = re.compile(r"\b(?:PORT|BILL|REP|SEC)-\d+\b", re.I)
_NO_ACCESS = "not found or you do not have access"


class _Ctx:
    def __init__(self, evidence: Iterable[dict[str, Any]], excluded: Iterable[str] = ()):
        ev = [e for e in evidence if isinstance(e, dict)]
        self.valid = {int(e["n"]) for e in ev if isinstance(e.get("n"), int)}
        self.valid_links = {e["link_id"] for e in ev if isinstance(e.get("link_id"), int)}
        self.records = {(str(e.get("source")), str(e.get("id")).upper()) for e in ev if e.get("id")}
        self.excluded = [str(x) for x in excluded if isinstance(x, str) and x.strip()]
        self.removed: set[int] = set()
        self.fixes: list[str] = []
        self.notes: list[str] = []  # reported as Gaps lines

    def has(self, source: str, rid: Any) -> bool:
        return isinstance(rid, str) and (source, rid.strip().upper()) in self.records

    def clean_text(self, text: str) -> str:
        def repl(m: re.Match[str]) -> str:
            n = int(m.group(1))
            if n in self.valid:
                return m.group(0)
            self.removed.add(n)
            return ""

        return _CITE_RE.sub(repl, text)

    def clean_cites(self, value: Any) -> Any:
        if isinstance(value, dict):  # a binding: the bound list is checked in the data model
            return value
        out: list[int] = []
        for c in value if isinstance(value, list) else []:
            try:
                n = int(c)
            except (TypeError, ValueError):
                continue
            if n in self.valid:
                if n not in out:
                    out.append(n)
            else:
                self.removed.add(n)
        return out

    def clean_url(self, value: str) -> str | None:
        if value.startswith("/records/"):
            return value
        parsed = urlparse(value)
        if parsed.scheme in ("http", "https") and parsed.path.startswith("/records/"):
            self.fixes.append("rewrote an absolute record link to a relative one")
            return parsed.path
        if parsed.scheme or value.startswith("//"):
            self.fixes.append("removed an external link")
            return None
        return value


def _walk(node: Any, ctx: _Ctx, key: str | None = None) -> Any:
    """Recursively clean any JSON value (component props, items, data model values)."""
    if isinstance(node, str):
        if key in _URL_KEYS:
            return ctx.clean_url(node)
        return ctx.clean_text(node)
    if isinstance(node, list):
        out = []
        for item in node:
            cleaned = _walk(item, ctx, key)
            if cleaned is not None or item is None:
                out.append(cleaned)
        return out
    if not isinstance(node, dict):
        return node
    if "@path" in node and len(node) == 1:
        return node  # binding
    if node.get("@call") == "openUrl":
        args = node.get("args") if isinstance(node.get("args"), dict) else {}
        url = args.get("url")
        if isinstance(url, str):
            fixed = ctx.clean_url(url)
            if fixed is None:
                return None
            node = {**node, "args": {**args, "url": fixed}}
    out: dict[str, Any] = {}
    for k, v in node.items():
        if k == "cites":
            out[k] = ctx.clean_cites(v)
            continue
        if k in ("id", "component", "@path", "@call", "surfaceId", "catalogId", "path", "version", "children", "child"):
            out[k] = v
            continue
        cleaned = _walk(v, ctx, k)
        if cleaned is None and v is not None:
            continue  # e.g. an onClick whose external link was removed
        out[k] = cleaned
    if node and not out:
        return None  # everything inside was removed (e.g. an event that only opened an external link)
    if out.get("redacted") is True and "id" in out and "component" not in out:
        out.pop("id", None)  # redacted similar case: never identified
    if out.get("component") == "IssueCard" and "link_id" in out:
        if not (isinstance(out["link_id"], int) and out["link_id"] in ctx.valid_links):
            out.pop("link_id", None)
    if out.get("component") == "CaseCompare":
        _check_compare(out, ctx)
    if out.get("component") == "DraftNote":
        _check_draft(out, ctx)
    return out


# -- CaseCompare --------------------------------------------------------------------------------

def _check_compare(comp: dict[str, Any], ctx: _Ctx) -> None:
    """Both sides must be cases retrieved (so accessible) in this thread; anything else is hidden."""
    hidden = False
    for side_key in ("left", "right"):
        raw = comp.get(side_key)
        side = dict(raw) if isinstance(raw, dict) else {}
        number = side.get("number").strip() if isinstance(side.get("number"), str) else ""
        if side.get("redacted") is True or side.get("unavailable") is True or not ctx.has("servicenow", number):
            label = number.upper() if _CASE_RE.fullmatch(number) else "A case"
            comp[side_key] = {"number": label, "unavailable": True}
            ctx.notes.append(f"{label}: {_NO_ACCESS} — not compared.")
            hidden = True
            continue
        issues = side.get("linked_issues")
        if isinstance(issues, list):
            kept = []
            for key in issues:
                if isinstance(key, str) and ctx.has("jira", key):
                    kept.append(key)
                elif isinstance(key, str):
                    ctx.notes.append(f"Linked issue {key} of {number}: {_NO_ACCESS}, or not read in this conversation — not shown.")
            side["linked_issues"] = kept
        comp[side_key] = side
    if hidden:
        # what the two cases share or differ in would describe the hidden case
        comp["shared"] = []
        comp["different"] = []


# -- DraftNote ----------------------------------------------------------------------------------

def _customer_facing(comp: dict[str, Any]) -> bool:
    kind = str(comp.get("kind") or "").lower()
    if kind:
        return kind == "customer_update"
    return "customer" in str(comp.get("audience") or "").lower()


def _check_draft(comp: dict[str, Any], ctx: _Ctx) -> None:
    text = comp.get("text")
    if not isinstance(text, str) or not _customer_facing(comp):
        return
    own = comp.get("case_number") if isinstance(comp.get("case_number"), str) else ""
    if not own:
        first = _CASE_RE.search(text)
        own = first.group(0) if first else ""
    own = own.strip().upper()
    others: list[str] = []

    def repl(m: re.Match[str]) -> str:
        if m.group(0).upper() == own:
            return m.group(0)
        others.append(m.group(0).upper())
        return "another case"

    comp["text"] = _CASE_RE.sub(repl, text)
    if others:
        ctx.notes.append("Customer draft: removed other case numbers (" + ", ".join(sorted(set(others)))
                         + ") — a customer update never names other cases.")
    keys = sorted({k.upper() for k in _JIRA_RE.findall(comp["text"])})
    if keys:
        ctx.notes.append("Customer draft names internal Jira issue(s) " + ", ".join(keys)
                         + " — prefer \"a fix is planned in version X\" before sending.")


# -- Hypothesis: causes the user ruled out ------------------------------------------------------

def _apply_ruled_out(ops: list[dict[str, Any]], sid: str, ctx: _Ctx) -> None:
    if not ctx.excluded:
        return
    hyps = [c for c in _components_of(ops, sid) if c.get("component") == "Hypothesis"]
    if not hyps:
        return
    listed = " ".join(str(x) for h in hyps if isinstance(h.get("ruled_out"), list) for x in h["ruled_out"]).lower()
    missing = [c for c in ctx.excluded if c.lower() not in listed]
    if missing:
        first = hyps[0]
        cur = first.get("ruled_out") if isinstance(first.get("ruled_out"), list) else []
        first["ruled_out"] = [*cur, *(f"{c} (ruled out by you)" for c in missing)]


def _operations(args: dict[str, Any]) -> list[Any]:
    ops = args.get("operations")
    if isinstance(ops, str):
        try:
            ops = json.loads(ops)
        except ValueError:
            return []
    return ops if isinstance(ops, list) else []


def _body(op: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    for kind in ("createSurface", "updateComponents", "updateDataModel", "deleteSurface"):
        if isinstance(op.get(kind), dict):
            return kind, op[kind]
    return None, None


def check_render_ui(args: Any, evidence: Iterable[dict[str, Any]],
                    excluded: Iterable[str] | None = None) -> tuple[dict[str, Any], list[int]]:
    """Return (checked_args, removed_citation_numbers). Never raises on odd input.
    `excluded`: causes the user ruled out in this thread (private state `excluded_causes`)."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    args = copy.deepcopy(args) if isinstance(args, dict) else {}
    ctx = _Ctx(evidence, excluded or ())
    ops = [op for op in _operations(args) if isinstance(op, dict)]

    created: list[str] = []
    for op in ops:
        kind, body = _body(op)
        if body is None:
            continue
        if kind == "createSurface" and isinstance(body.get("surfaceId"), str):
            created.append(body["surfaceId"])
        if isinstance(body.get("components"), list):
            body["components"] = [_walk(c, ctx) for c in body["components"] if isinstance(c, dict)]
        if "dataModel" in body:
            body["dataModel"] = _walk(body["dataModel"], ctx)
        if kind == "updateDataModel" and "value" in body:
            body["value"] = _walk(body["value"], ctx, str(body.get("path") or "").rsplit("/", 1)[-1] or None)

    for sid in created:
        _apply_ruled_out(ops, sid, ctx)
    for sid in created:
        _ensure_gaps(ops, sid, ctx)

    args["operations"] = ops
    if "target" not in args or not isinstance(args.get("target"), str):
        args["target"] = "chat"
    return args, sorted(ctx.removed)


def _components_of(ops: list[dict[str, Any]], sid: str) -> list[dict[str, Any]]:
    out = []
    for op in ops:
        kind, body = _body(op)
        if body is not None and body.get("surfaceId") == sid and isinstance(body.get("components"), list):
            out.extend(c for c in body["components"] if isinstance(c, dict))
    return out


def _data_model(ops: list[dict[str, Any]], sid: str) -> dict[str, Any] | None:
    for op in ops:
        kind, body = _body(op)
        if kind == "createSurface" and body.get("surfaceId") == sid and isinstance(body.get("dataModel"), dict):
            return body["dataModel"]
    return None


def _gap_lines(ctx: _Ctx) -> list[str]:
    lines = []
    if ctx.removed:
        nums = ", ".join(f"[{n}]" for n in sorted(ctx.removed))
        lines.append(f"Citation check: removed {nums} — not an evidence item retrieved in this conversation.")
    for note in ctx.notes:
        if note not in lines:
            lines.append(note)
    return lines


# Components that present records or computed numbers: an answer showing them always gets Gaps.
_EVIDENCE_COMPONENTS = frozenset({"CaseSummary", "Timeline", "IssueCard", "DocumentCard", "SimilarCases",
                                  "Hypothesis", "NextSteps", "DraftNote", "Table", "Chart",
                                  "CaseCompare"})


def _not_yet_said(existing: list[str], lines: list[str]) -> list[str]:
    """Skip an access note the model already wrote ("CS0011902 was not found or you do not have access")."""
    out = []
    for line in lines:
        m = re.match(rf"(CS\d{{7}}): {_NO_ACCESS}", line)
        if m and any(m.group(1) in e.upper() and "access" in e.lower() for e in existing):
            continue
        out.append(line)
    return out


def _ensure_gaps(ops: list[dict[str, Any]], sid: str, ctx: _Ctx) -> None:
    comps = _components_of(ops, sid)
    lines = _gap_lines(ctx)
    gaps = next((c for c in comps if c.get("component") == "Gaps"), None)
    if gaps is not None:
        items = gaps.get("items")
        if isinstance(items, dict) and "@path" in items:
            dm = _data_model(ops, sid)
            key = str(items["@path"]).strip("/").split("/")
            target = dm
            for part in key[:-1]:
                target = target.get(part) if isinstance(target, dict) else None
            if isinstance(target, dict) and isinstance(target.get(key[-1]), list):
                existing = [str(x) for x in target[key[-1]]]
                target[key[-1]] = existing + _not_yet_said(existing, lines)
                return
            gaps["items"] = lines
            return
        existing = [str(x) for x in items] if isinstance(items, list) else []
        gaps["items"] = existing + _not_yet_said(existing, lines)
        return

    # No Gaps component. A surface that shows no records or numbers (a greeting, a scope form)
    # needs none unless the check removed something; otherwise add one and reference it from
    # root (before FollowUp when present).
    if not lines and not any(c.get("component") in _EVIDENCE_COMPONENTS for c in comps):
        return
    # No Gaps component: add one and reference it from root (before FollowUp when present).
    ids = {c.get("id") for c in comps}
    gid = "gaps"
    while gid in ids:
        gid += "-x"
    new = {"id": gid, "component": "Gaps", "items": lines}
    host = None
    for op in ops:
        kind, body = _body(op)
        if body is not None and body.get("surfaceId") == sid and kind in ("createSurface", "updateComponents"):
            host = body
    if host is None:
        return
    host.setdefault("components", []).append(new)
    root = next((c for c in comps if c.get("id") == "root"), None)
    if root is None:
        return
    children = root.get("children")
    if isinstance(children, list):
        follow = next((c.get("id") for c in comps if c.get("component") == "FollowUp" and c.get("id") in children), None)
        if follow is not None:
            children.insert(children.index(follow), gid)
        else:
            children.append(gid)
    elif isinstance(root.get("child"), str):
        # single-child root: wrap the existing child and the gaps in a Column
        wrapper_id = "root-content"
        old_child = root["child"]
        host["components"].append({"id": wrapper_id, "component": "Column", "children": [old_child, gid]})
        root["child"] = wrapper_id
