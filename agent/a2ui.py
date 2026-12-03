"""Deterministic trust check for `render_ui` (A2UI v1.0) tool calls — CONTRACTS §11.

Every component is checked before any of it reaches the UI — one component at a time while the
model streams (`RenderStream`, used by agui.py), or the whole call at once (`check_render_ui`,
used for the checkpointed message); both give exactly the same operations (`RenderChecker`):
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
- `Hypothesis.ruled_out` always lists the causes the user ruled out in this thread (added to the
  first Hypothesis of a surface);
- every created surface that shows records or numbers has a `Gaps` component (added and linked
  from `root` when missing; text-only surfaces such as a greeting get one only when something was removed), and
  removed citations are reported as lines in it. Gaps is always sent last, after every other
  component was checked.
Output form: createSurface without components, then one updateComponents per component (so the
CopilotKit runtime renders each card as soon as it is complete); `target` is always "chat".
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

def _apply_ruled_out(comp: dict[str, Any], ctx: _Ctx) -> None:
    """Add the thread's ruled-out causes that this Hypothesis does not list yet."""
    if not ctx.excluded:
        return
    cur = comp.get("ruled_out") if isinstance(comp.get("ruled_out"), list) else []
    listed = " ".join(str(x) for x in cur).lower()
    missing = [c for c in ctx.excluded if c.lower() not in listed]
    if missing:
        comp["ruled_out"] = [*cur, *(f"{c} (ruled out by you)" for c in missing)]


def _operations(args: dict[str, Any]) -> list[Any]:
    ops = args.get("operations")
    if isinstance(ops, str):
        try:
            ops = json.loads(ops)
        except ValueError:
            return []
    return ops if isinstance(ops, list) else []


_SURFACE_KINDS = ("createSurface", "updateComponents", "updateDataModel", "deleteSurface")
_OP_KINDS = (*_SURFACE_KINDS, "callRendererFunction")
_SPLIT_KINDS = ("createSurface", "updateComponents")
VERSION = "1.0"


def _body(op: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    for kind in _SURFACE_KINDS:
        if isinstance(op.get(kind), dict):
            return kind, op[kind]
    return None, None


def _first_kind(op: dict[str, Any]) -> str | None:
    """The first operation key in the op's own key order (the order the model streamed it in)."""
    return next((k for k in op if k in _OP_KINDS), None)


def _gap_lines(ctx: _Ctx) -> list[str]:
    lines = []
    if ctx.removed:
        nums = ", ".join(f"[{n}]" for n in sorted(ctx.removed))
        lines.append(f"Citation check: removed {nums} — not an evidence item retrieved in this conversation.")
    for note in ctx.notes:
        if note not in lines:
            lines.append(note)
    return lines


# Generic disclaimers the model pads Gaps with: they name no source, record or limit that was
# actually missing, so they are dropped (a Gaps card should only appear when something is missing).
_BOILERPLATE_GAP = re.compile(
    r"keyword searches? (can|may|might|could) miss"
    r"|differently[- ]worded"
    r"|described with different wording"
    r"|is still a placeholder"
    r"|^\s*no (matching )?(records|results|matches|issues|cases|documents)( were)? (found|returned)\b"
    r"|^\s*(the )?searches? (above )?returned no (matching )?(records|results|matches)"
    r"|^\s*no (\w+ )?search was run\b",
    re.IGNORECASE,
)


def _real_gaps(items: list[str]) -> list[str]:
    return [g for g in items if g.strip() and not _BOILERPLATE_GAP.search(g)]


def _not_yet_said(existing: list[str], lines: list[str]) -> list[str]:
    """Skip an access note the model already wrote ("CS0011902 was not found or you do not have access")."""
    out = []
    for line in lines:
        m = re.match(rf"(CS\d{{7}}): {_NO_ACCESS}", line)
        if m and any(m.group(1) in e.upper() and "access" in e.lower() for e in existing):
            continue
        out.append(line)
    return out


# Components that present records or computed numbers: an answer showing them always gets Gaps.
_EVIDENCE_COMPONENTS = frozenset({"CaseSummary", "Timeline", "IssueCard", "DocumentCard", "SimilarCases",
                                  "Hypothesis", "NextSteps", "DraftNote", "Table", "Chart",
                                  "CaseCompare"})


class _Surface:
    def __init__(self) -> None:
        self.created = False
        self.data_model: dict[str, Any] | None = None
        self.root: dict[str, Any] | None = None
        self.gaps: dict[str, Any] | None = None
        self.ids: list[str] = []
        self.follow_ups: set[str] = set()
        self.has_evidence = False
        self.hypothesis_seen = False  # ruled-out causes go on the first Hypothesis


def _uc(sid: str, components: list[dict[str, Any]]) -> dict[str, Any]:
    return {"version": VERSION, "updateComponents": {"surfaceId": sid, "components": components}}


class RenderChecker:
    """Checks a `render_ui` call one piece at a time, so each component can reach the UI as soon
    as it is complete and checked (progressive streaming, agui.py), while the whole-call check
    (`check_render_ui`, used for the checkpointed message) gives exactly the same operations.

    Canonical output: a createSurface / updateComponents op whose `surfaceId` comes before its
    `components` is split into one `updateComponents` op per component (createSurface keeps its
    other keys, without components). Each component is checked on its own. `Gaps` components are
    held back and emitted last by `finish()`, with a line for every removed citation; a surface
    that needs one and has none gets one, linked from `root` (CONTRACTS §11 trust rules).
    Any other op is checked and passed as one op.
    """

    def __init__(self, evidence: Iterable[dict[str, Any]], excluded: Iterable[str] = ()):
        self.ctx = _Ctx(evidence, excluded)
        self.surfaces: dict[str, _Surface] = {}

    @property
    def removed(self) -> list[int]:
        return sorted(self.ctx.removed)

    def _surface(self, sid: str) -> _Surface:
        if sid not in self.surfaces:
            self.surfaces[sid] = _Surface()
        return self.surfaces[sid]

    # -- pieces -----------------------------------------------------------------------------------
    def header(self, kind: str, sid: str, members: dict[str, Any]) -> list[dict[str, Any]]:
        """The keys of a split op that came before its `components` (incl. surfaceId)."""
        surf = self._surface(sid)
        if kind != "createSurface":
            return []
        body = copy.deepcopy(members)
        if "dataModel" in body:
            body["dataModel"] = _walk(body["dataModel"], self.ctx)
            if isinstance(body["dataModel"], dict):
                surf.data_model = copy.deepcopy(body["dataModel"])
        surf.created = True
        return [{"version": VERSION, "createSurface": body}]

    def component(self, sid: str, comp: Any) -> list[dict[str, Any]]:
        """One complete component of a split op."""
        kept = self._take(sid, comp)
        return [_uc(sid, [kept])] if kept is not None else []

    def trailing(self, kind: str, sid: str, members: dict[str, Any]) -> list[dict[str, Any]]:
        """Keys of a split op that came after its `components`: only a createSurface dataModel matters."""
        dm = members.get("dataModel")
        if kind != "createSurface" or not isinstance(dm, dict):
            return []
        dm = _walk(copy.deepcopy(dm), self.ctx)
        self._surface(sid).data_model = copy.deepcopy(dm)
        return [{"version": VERSION, "updateDataModel": {"surfaceId": sid, "path": "/", "value": dm}}]

    def whole(self, op: Any) -> list[dict[str, Any]]:
        """An op that is not split: checked and passed as one op."""
        if not isinstance(op, dict):
            return []
        op = copy.deepcopy(op)
        if _first_kind(op) == "callRendererFunction" and isinstance(op.get("callRendererFunction"), dict):
            cleaned = _walk(op["callRendererFunction"], self.ctx)
            if cleaned is None:
                return []
            op["callRendererFunction"] = cleaned
            return [op]
        kind, body = _body(op)
        if body is None:
            return [op]
        sid = body.get("surfaceId") if isinstance(body.get("surfaceId"), str) else None
        surf = self._surface(sid) if sid is not None else _Surface()
        if kind == "createSurface":
            surf.created = True
        if "dataModel" in body:
            body["dataModel"] = _walk(body["dataModel"], self.ctx)
            if isinstance(body["dataModel"], dict):
                surf.data_model = copy.deepcopy(body["dataModel"])
        if kind == "updateDataModel" and "value" in body:
            body["value"] = _walk(body["value"], self.ctx, str(body.get("path") or "").rsplit("/", 1)[-1] or None)
        if isinstance(body.get("components"), list):
            had = bool(body["components"])
            kept = []
            for c in body["components"]:
                k = self._take(sid, c) if sid is not None else (_walk(c, self.ctx) if isinstance(c, dict) else None)
                if k is not None:
                    kept.append(k)
            body["components"] = kept
            if not kept and had and kind == "updateComponents" and sid is not None and surf.gaps is not None:
                return []  # it only held the Gaps component, which finish() emits
            if kind == "createSurface" and not kept:
                body.pop("components")
        return [op]

    def _take(self, sid: str, comp: Any) -> dict[str, Any] | None:
        if not isinstance(comp, dict):
            return None
        c = _walk(copy.deepcopy(comp), self.ctx)
        if not isinstance(c, dict):
            return None
        surf = self._surface(sid)
        cid = c.get("id")
        if isinstance(cid, str):
            surf.ids.append(cid)
        name = c.get("component")
        if name in _EVIDENCE_COMPONENTS:
            surf.has_evidence = True
        if name == "Hypothesis" and not surf.hypothesis_seen:
            surf.hypothesis_seen = True
            _apply_ruled_out(c, self.ctx)
        if name == "FollowUp" and isinstance(cid, str):
            surf.follow_ups.add(cid)
        if name == "Gaps":
            surf.gaps = c  # held: emitted last, after every citation has been checked
            return None
        if cid == "root":
            surf.root = c
        return c

    # -- end of the call --------------------------------------------------------------------------
    def finish(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        lines = _gap_lines(self.ctx)
        for sid, surf in self.surfaces.items():
            add = lines if surf.created else []
            if surf.gaps is not None:
                out.extend(self._finish_gaps(sid, surf, surf.gaps, add))
                continue
            if not surf.created or (not add and not surf.has_evidence):
                continue  # a greeting / scope form needs no Gaps unless something was removed
            gid = "gaps"
            while gid in surf.ids:
                gid += "-x"
            comps: list[dict[str, Any]] = [{"id": gid, "component": "Gaps", "items": list(add)}]
            root = copy.deepcopy(surf.root) if surf.root is not None else None
            if root is not None:
                children = root.get("children")
                if isinstance(children, list):
                    follow = next((c for c in children if c in surf.follow_ups), None)
                    if follow is not None:
                        children.insert(children.index(follow), gid)
                    else:
                        children.append(gid)
                    comps.append(root)
                elif isinstance(root.get("child"), str):
                    wrapper = "root-content"
                    while wrapper in surf.ids:
                        wrapper += "-x"
                    comps.append({"id": wrapper, "component": "Column", "children": [root["child"], gid]})
                    root["child"] = wrapper
                    comps.append(root)
            out.append(_uc(sid, comps))
        return out

    def _finish_gaps(self, sid: str, surf: _Surface, gaps: dict[str, Any], add: list[str]) -> list[dict[str, Any]]:
        items = gaps.get("items")
        if isinstance(items, dict) and "@path" in items:
            key = str(items["@path"]).strip("/").split("/")
            target: Any = surf.data_model
            for part in key[:-1]:
                target = target.get(part) if isinstance(target, dict) else None
            if isinstance(target, dict) and isinstance(target.get(key[-1]), list):
                add = _not_yet_said([str(x) for x in target[key[-1]]], add)
                if not add:
                    return [_uc(sid, [gaps])]
                value = [str(x) for x in target[key[-1]]] + add  # emitted ops are never mutated
                return [{"version": VERSION, "updateDataModel": {"surfaceId": sid, "path": "/" + "/".join(key), "value": value}},
                        _uc(sid, [gaps])]
            return [_uc(sid, [{**gaps, "items": list(add)}])]
        existing = _real_gaps([str(x) for x in items]) if isinstance(items, list) else []
        return [_uc(sid, [{**gaps, "items": existing + _not_yet_said(existing, add)}])]

    # -- whole op ---------------------------------------------------------------------------------
    def feed_op(self, op: Any) -> list[dict[str, Any]]:
        """A complete op, split exactly as RenderStream splits it while it streams."""
        split = _split_plan(op)
        if split is None:
            return self.whole(op)
        kind, sid, before, comps, after = split
        out = self.header(kind, sid, before)
        for c in comps:
            out.extend(self.component(sid, c))
        out.extend(self.trailing(kind, sid, after))
        return out


def _split_plan(op: Any):
    """(kind, surfaceId, keys before components, components, keys after) or None (not split)."""
    if not isinstance(op, dict):
        return None
    kind = _first_kind(op)
    body = op.get(kind) if kind in _SPLIT_KINDS else None
    if not isinstance(body, dict):
        return None
    keys = list(body)
    if "surfaceId" not in keys or "components" not in keys:
        return None
    i, j = keys.index("surfaceId"), keys.index("components")
    if i > j or not isinstance(body["surfaceId"], str) or not isinstance(body["components"], list):
        return None
    return (kind, body["surfaceId"], {k: body[k] for k in keys[:j]}, body["components"],
            {k: body[k] for k in keys[j + 1:]})


def check_render_ui(args: Any, evidence: Iterable[dict[str, Any]],
                    excluded: Iterable[str] | None = None) -> tuple[dict[str, Any], list[int]]:
    """Return (checked_args, removed_citation_numbers). Never raises on odd input.
    `excluded`: causes the user ruled out in this thread (private state `excluded_causes`).

    The result is the canonical checked form (see RenderChecker); a progressive stream of the
    same call (RenderStream) emits exactly these operations, in this order."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    args = args if isinstance(args, dict) else {}
    checker = RenderChecker(evidence, excluded or ())
    out: list[dict[str, Any]] = []
    for op in _operations(args):
        out.extend(checker.feed_op(op))
    out.extend(checker.finish())
    return {"target": "chat", "operations": out}, checker.removed


# ---------------------------------------------------------------------------------------------
# Progressive streaming: parse the model's render_ui argument stream, check each component as
# soon as it is complete, and produce argument text for TOOL_CALL_ARGS that is always a prefix of
# json.dumps(check_render_ui(full_args)).
# ---------------------------------------------------------------------------------------------

_WS = " \t\r\n"


class _JsonScanner:
    """Minimal resumable JSON scanner reporting value start/end positions by path.

    on_start(path, kind, pos) for containers ("obj" / "arr"); on_end(path, start, end) for every
    value. Paths are tuples of object keys and array indexes. It is lenient: on malformed input it
    simply stops reporting (the caller then falls back to the complete arguments)."""

    def __init__(self, on_start, on_end):
        self.text = ""
        self.pos = 0
        self.stack: list[dict[str, Any]] = []
        self.mode = "value"  # value | string | prim | done | error
        self.on_start, self.on_end = on_start, on_end
        self._str: dict[str, Any] = {}
        self._prim_start = 0
        self._top_started = False

    def feed(self, chunk: str) -> None:
        self.text += chunk
        try:
            self._run()
        except Exception:  # noqa: BLE001 - never let a parser problem break the run
            self.mode = "error"

    def _path(self) -> tuple:
        return self.stack[-1]["child"] if self.stack else ()

    def _value_done(self, start: int, end: int) -> None:
        self.on_end(self._path(), start, end)
        if self.stack:
            self.stack[-1]["state"] = "comma_or_end"
        else:
            self.mode = "done"

    def _begin_value(self, ch: str, i: int) -> None:
        path = self._path()
        if ch == "{":
            self.on_start(path, "obj", i)
            self.stack.append({"kind": "obj", "path": path, "start": i, "state": "key_or_end", "child": None})
        elif ch == "[":
            self.on_start(path, "arr", i)
            self.stack.append({"kind": "arr", "path": path, "start": i, "state": "value_or_end", "idx": 0,
                               "child": path + (0,)})
        elif ch == '"':
            self.mode = "string"
            self._str = {"start": i, "key": False, "esc": False}
        else:
            self.mode = "prim"
            self._prim_start = i

    def _run(self) -> None:
        t = self.text
        while self.pos < len(t) and self.mode not in ("done", "error"):
            i, ch = self.pos, t[self.pos]
            if self.mode == "string":
                s = self._str
                if s["esc"]:
                    s["esc"] = False
                elif ch == "\\":
                    s["esc"] = True
                elif ch == '"':
                    self.mode = "value"
                    if s["key"]:
                        frame = self.stack[-1]
                        frame["child"] = frame["path"] + (json.loads(t[s["start"]:i + 1]),)
                        frame["state"] = "colon"
                    else:
                        self.pos += 1
                        self._value_done(s["start"], i + 1)
                        continue
                self.pos += 1
                continue
            if self.mode == "prim":
                if ch in _WS or ch in ",]}":
                    self.mode = "value"
                    self._value_done(self._prim_start, i)
                    continue  # the delimiter is read again in value mode
                self.pos += 1
                continue
            self.pos += 1
            if ch in _WS:
                continue
            if not self.stack:
                if self._top_started:
                    self.mode = "error"
                    return
                self._top_started = True
                self._begin_value(ch, i)
                continue
            frame = self.stack[-1]
            st = frame["state"]
            if frame["kind"] == "obj":
                if st in ("key_or_end", "key") and ch == '"':
                    self.mode = "string"
                    self._str = {"start": i, "key": True, "esc": False}
                elif ch == "}" and st in ("key_or_end", "comma_or_end"):
                    self.stack.pop()
                    self._value_done(frame["start"], i + 1)
                elif st == "colon" and ch == ":":
                    frame["state"] = "value"
                elif st == "value":
                    frame["state"] = "in_value"
                    self._begin_value(ch, i)
                elif st == "comma_or_end" and ch == ",":
                    frame["state"] = "key"
                else:
                    self.mode = "error"
            else:
                if ch == "]" and st in ("value_or_end", "comma_or_end"):
                    self.stack.pop()
                    self._value_done(frame["start"], i + 1)
                elif st in ("value_or_end", "value"):
                    frame["state"] = "in_value"
                    self._begin_value(ch, i)
                elif st == "comma_or_end" and ch == ",":
                    frame["idx"] += 1
                    frame["child"] = frame["path"] + (frame["idx"],)
                    frame["state"] = "value"
                else:
                    self.mode = "error"


class RenderStream:
    """Incremental check of one streamed `render_ui` call.

    push(delta) returns argument text that is safe to forward (only checked content); finish()
    returns the rest. Everything returned, concatenated, is json.dumps of the checked call and
    equals check_render_ui(full_arguments) whenever the operations streamed as a JSON array. When
    they did not (e.g. `operations` sent as a JSON string), nothing but the opening is forwarded
    until finish(), which then checks the complete arguments in one go."""

    PREFIX = '{"target": "chat", "operations": ['

    def __init__(self, evidence: Iterable[dict[str, Any]], excluded: Iterable[str] = ()):
        self.evidence = [e for e in evidence if isinstance(e, dict)]
        self.excluded = [str(x) for x in excluded]
        self.checker = RenderChecker(self.evidence, self.excluded)
        self.scanner = _JsonScanner(self._on_start, self._on_end)
        self.raw = ""
        self.ops: list[dict[str, Any]] = []  # checked ops forwarded so far
        self._pending: list[dict[str, Any]] = []
        self._op: dict[str, Any] = {}
        self._ops_streamed = False
        self.started = False
        self.finished = False

    # -- scanner callbacks ------------------------------------------------------------------------
    def _loads(self, start: int, end: int) -> Any:
        return json.loads(self.scanner.text[start:end])

    def _in_ops(self, path: tuple) -> bool:
        return self._ops_streamed and len(path) >= 2 and path[0] == "operations" and isinstance(path[1], int)

    def _on_start(self, path: tuple, kind: str, pos: int) -> None:
        if path == ("operations",) and kind == "arr" and not self._ops_streamed:
            self._ops_streamed = True
            return
        if not self._in_ops(path):
            return
        if len(path) == 2:
            self._op = {"kind": None, "members": {}, "split": None}
            return
        op = self._op
        if len(path) == 3 and op.get("kind") is None and path[2] in _OP_KINDS:
            op["kind"] = path[2]
            op["body_obj"] = kind == "obj"
            return
        if len(path) == 4 and path[2] == op.get("kind") and path[3] == "components" and op.get("split") is None:
            sid = op["members"].get("surfaceId")
            if kind == "arr" and op["kind"] in _SPLIT_KINDS and op.get("body_obj") and isinstance(sid, str):
                op["split"] = True
                self._pending.extend(self.checker.header(op["kind"], sid, dict(op["members"])))
            else:
                op["split"] = False

    def _on_end(self, path: tuple, start: int, end: int) -> None:
        if not self._in_ops(path):
            return
        op = self._op
        if len(path) == 2:
            value = self._loads(start, end)
            if op.get("split"):
                body = value.get(op["kind"]) if isinstance(value, dict) else None
                keys = list(body) if isinstance(body, dict) else []
                after = {k: body[k] for k in keys[keys.index("components") + 1:]} if "components" in keys else {}
                self._pending.extend(self.checker.trailing(op["kind"], op["members"]["surfaceId"], after))
            else:
                self._pending.extend(self.checker.whole(value))
            self._op = {}
            return
        if len(path) == 3 and op.get("kind") is None and path[2] in _OP_KINDS:
            op["kind"] = path[2]  # a scalar op body (invalid; passed whole)
            op["body_obj"] = False
            return
        if len(path) == 4 and path[2] == op.get("kind") and op.get("split") is None and path[3] != "components":
            op["members"][path[3]] = self._loads(start, end)
            return
        if len(path) == 5 and op.get("split") and path[2] == op.get("kind") and path[3] == "components":
            self._pending.extend(self.checker.component(op["members"]["surfaceId"], self._loads(start, end)))

    # -- public -----------------------------------------------------------------------------------
    def _emit(self, ops: list[dict[str, Any]]) -> str:
        parts = []
        for op in ops:
            parts.append((", " if self.ops else "") + json.dumps(op))
            self.ops.append(op)
        return "".join(parts)

    def push(self, delta: str) -> str:
        """Feed raw model argument text; return checked argument text to forward now."""
        if self.finished:
            return ""
        self.raw += delta
        self.scanner.feed(delta)
        out = ""
        if not self.started:
            self.started = True
            out = self.PREFIX
        pending, self._pending = self._pending, []
        return out + self._emit(pending)

    def finish(self) -> tuple[str, dict[str, Any], list[int]]:
        """(remaining argument text, checked args, removed citations)."""
        if self.finished:
            return "", {"target": "chat", "operations": self.ops}, self.checker.removed
        self.finished = True
        out = "" if self.started else self.PREFIX
        self.started = True
        if not self._ops_streamed:
            checked, removed = check_render_ui(self.raw, self.evidence, self.excluded)
            out += self._emit(checked["operations"])
            return out + "]}", {"target": "chat", "operations": self.ops}, removed
        pending, self._pending = self._pending, []
        out += self._emit(pending + self.checker.finish())
        return out + "]}", {"target": "chat", "operations": self.ops}, self.checker.removed
