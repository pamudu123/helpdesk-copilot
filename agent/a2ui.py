"""Deterministic trust check for `render_ui` (A2UI v1.0) tool calls — CONTRACTS §11.

Runs on the whole argument object `{"target", "operations"}` before any of it reaches the UI:
- every `cites` array and every inline `[n]` in any string must be an evidence number in the
  thread's register; others are removed;
- items with `redacted: true` (SimilarCases) never carry an `id`;
- `IssueCard.link_id` must be a link id present in the register; otherwise it is removed;
- record links are relative `/records/...` (absolute record URLs are rewritten, other absolute
  URLs are removed);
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


class _Ctx:
    def __init__(self, evidence: Iterable[dict[str, Any]]):
        ev = [e for e in evidence if isinstance(e, dict)]
        self.valid = {int(e["n"]) for e in ev if isinstance(e.get("n"), int)}
        self.valid_links = {e["link_id"] for e in ev if isinstance(e.get("link_id"), int)}
        self.removed: set[int] = set()
        self.fixes: list[str] = []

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
    return out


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


def check_render_ui(args: Any, evidence: Iterable[dict[str, Any]]) -> tuple[dict[str, Any], list[int]]:
    """Return (checked_args, removed_citation_numbers). Never raises on odd input."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    args = copy.deepcopy(args) if isinstance(args, dict) else {}
    ctx = _Ctx(evidence)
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
    return lines


# Components that present records or computed numbers: an answer showing them always gets Gaps.
_EVIDENCE_COMPONENTS = frozenset({"CaseSummary", "Timeline", "IssueCard", "DocumentCard", "SimilarCases",
                                  "Hypothesis", "NextSteps", "DraftNote", "Table", "Chart"})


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
                target[key[-1]] = [str(x) for x in target[key[-1]]] + lines
                return
            gaps["items"] = lines
            return
        gaps["items"] = ([str(x) for x in items] if isinstance(items, list) else []) + lines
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
