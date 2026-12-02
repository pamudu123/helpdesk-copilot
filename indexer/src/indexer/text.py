"""Pure text functions: normalisation, masking, public summaries, chunking, reference extraction,
category mapping. No database access here, so everything is unit-testable."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Iterable

# ---------------------------------------------------------------------------
# Normalisation and hashing
# ---------------------------------------------------------------------------

_WS = re.compile(r"\s+")


def normalise(text: str | None) -> str:
    """Lower-case, collapse whitespace, strip punctuation noise; used for exact-duplicate hashing."""
    if not text:
        return ""
    t = text.lower()
    t = re.sub(r"[^\w\s.\-]", " ", t)
    return _WS.sub(" ", t).strip()


def sha(*parts: str | None) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update((p or "").encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def approx_tokens(text: str) -> int:
    """Rough BERT word-piece estimate: ~1.3 tokens per whitespace word."""
    return int(len(text.split()) * 1.3) + 1


# ---------------------------------------------------------------------------
# Masking personal data
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
# Phone candidates: optional +CC, optional (area), then digits with separators. Filtered by digit count.
PHONE_CAND_RE = re.compile(r"(?<![\w\-./])(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{1,5}\)[\s.\-]?)?\d[\d\s.\-]{5,}\d(?![\w\-/])")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
VERSION_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){1,3}$")
SECRET_RE = re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_\-]?key|access[_\-]?token|bearer)(\s*[:=]\s*|\s+)(?=\S*[\d_\-])\S{6,}")
URL_RE = re.compile(r"https?://\S+")
IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
CUST_ID_RE = re.compile(r"\bCUST-\d{3}\b")
CASE_RE = re.compile(r"\bCS\d{7}\b")
DOC_RE = re.compile(r"\bDOC-\d{3,6}\b")

# Words that look like names but must survive masking (products, months, common words, tech terms).
NAME_STOPWORDS = {
    "portal", "billing", "reporting", "bill", "jira", "sharepoint", "servicenow", "support", "engineering",
    "team", "lead", "customer", "user", "users", "admin", "system", "service", "case", "issue", "release",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "will", "mark", "grant", "chase", "rich", "page", "case", "hope", "faith", "joy", "summer", "winter",
    "the", "and", "for", "with", "from", "after", "before", "error", "token", "session", "login", "sso",
    "invoice", "report", "export", "api", "sql", "auth", "level", "group", "desk", "ops", "analyst",
}


def _phone_ok(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    if not (9 <= len(digits) <= 15):
        return False
    st = s.strip()
    if DATE_RE.match(st) or VERSION_RE.match(st):
        return False
    return True


def mask_phones(text: str) -> str:
    return PHONE_CAND_RE.sub(lambda m: "[PHONE]" if _phone_ok(m.group(0)) else m.group(0), text)


@dataclass
class Masker:
    """Masks emails, phone numbers, secrets and known person names.

    `names` are full names collected from contact fields, assignees, journal/comment authors,
    reporters and document authors. Full names are masked everywhere; their individual parts are
    masked when they appear capitalised as whole words and are not stop words.
    """
    names: Iterable[str] = ()
    _full: re.Pattern | None = field(default=None, init=False, repr=False)
    _parts: re.Pattern | None = field(default=None, init=False, repr=False)

    def __post_init__(self):
        full, parts = set(), set()
        for n in self.names:
            n = (n or "").strip()
            if not n or "@" in n:
                continue
            full.add(n)
            for p in re.split(r"[\s.\-']+", n):
                if len(p) >= 3 and p[0].isupper() and p.lower() not in NAME_STOPWORDS:
                    parts.add(p)
        if full:
            alts = sorted((re.escape(x) for x in full), key=len, reverse=True)
            self._full = re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)", re.IGNORECASE)
        if parts:
            alts = sorted((re.escape(x) for x in parts), key=len, reverse=True)
            self._parts = re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)")
        self.names = tuple(sorted(full))

    def mask(self, text: str | None) -> str:
        if not text:
            return ""
        t = EMAIL_RE.sub("[EMAIL]", text)
        t = SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[SECRET]", t)
        t = mask_phones(t)
        if self._full:
            t = self._full.sub("[NAME]", t)
        if self._parts:
            t = self._parts.sub("[NAME]", t)
        return t


# ---------------------------------------------------------------------------
# Public (cross-customer) summary
# ---------------------------------------------------------------------------

GENERIC_ORG_WORDS = {"bank", "health", "energy", "retail", "telecom", "logistics", "group", "inc", "ltd",
                     "plc", "corp", "company", "the", "and"}


def customer_scrubber(customers: dict[str, str]) -> re.Pattern | None:
    """Regex matching every customer name and its distinctive words (e.g. 'Halcyon')."""
    terms = set()
    for name in customers.values():
        if not name:
            continue
        terms.add(name)
        for w in re.split(r"[\s\-]+", name):
            if len(w) >= 4 and w.lower() not in GENERIC_ORG_WORDS:
                terms.add(w)
                terms.add(w + "'s")
    if not terms:
        return None
    alts = sorted((re.escape(x) for x in terms), key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)", re.IGNORECASE)


def scrub_public(text: str, masker: Masker, cust_re: re.Pattern | None) -> str:
    t = masker.mask(text)
    t = URL_RE.sub("[URL]", t)
    t = IP_RE.sub("[IP]", t)
    t = CUST_ID_RE.sub("[CUSTOMER]", t)
    t = CASE_RE.sub("[CASE]", t)
    if cust_re is not None:
        t = cust_re.sub("[CUSTOMER]", t)
    # domain-ish tokens like halcyon-health.example could carry the customer name
    t = re.sub(r"\b[\w\-]+\.(?:example|com|net|org|co\.uk|io)\b", "[DOMAIN]", t)
    return _WS.sub(" ", t).strip()


def _first_sentence(text: str | None, limit: int = 220) -> str:
    if not text:
        return ""
    s = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]
    return s[:limit]


def public_summary(case: dict, masker: Masker, cust_re: re.Pattern | None, category: str | None) -> str:
    """Technical summary safe across customers: symptom, product/version, resolution.

    Uses only the short description, the first sentence of the description and the resolution;
    everything goes through masking plus customer-name/ID/case-number/URL scrubbing.
    """
    symptom = scrub_public(case.get("short_description") or "", masker, cust_re)
    detail = scrub_public(_first_sentence(case.get("description")), masker, cust_re)
    parts = [f"Symptom: {symptom.rstrip('.')}."]
    if detail and normalise(detail) != normalise(symptom):
        parts.append(f"Detail: {detail.rstrip('.')}.")
    pv = " ".join(x for x in (case.get("product"), case.get("version")) if x)
    if pv:
        parts.append(f"Product: {pv}.")
    if category:
        parts.append(f"Category: {category}.")
    res_notes = scrub_public(_first_sentence(case.get("resolution_notes"), 300), masker, cust_re)
    if case.get("resolution_code") or res_notes:
        code = case.get("resolution_code") or "Resolved"
        parts.append(f"Resolution ({code}): {res_notes.rstrip('.') or 'see case'}.")
    else:
        parts.append("Resolution: not yet resolved.")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def group_entries(entries: list[str], max_tokens: int = 500) -> list[str]:
    """Pack time-ordered entries into groups of about max_tokens; an oversize entry is split by words."""
    groups: list[str] = []
    cur: list[str] = []
    cur_tok = 0
    for e in entries:
        tok = approx_tokens(e)
        if tok > max_tokens:
            if cur:
                groups.append("\n".join(cur))
                cur, cur_tok = [], 0
            groups.extend(split_words(e, max_tokens, overlap=0))
            continue
        if cur and cur_tok + tok > max_tokens:
            groups.append("\n".join(cur))
            cur, cur_tok = [], 0
        cur.append(e)
        cur_tok += tok
    if cur:
        groups.append("\n".join(cur))
    return groups


def split_words(text: str, max_tokens: int, overlap: float = 0.1) -> list[str]:
    words = text.split()
    per = max(1, int(max_tokens / 1.3))
    step = max(1, per - int(per * overlap))
    out = []
    for i in range(0, len(words), step):
        out.append(" ".join(words[i:i + per]))
        if i + per >= len(words):
            break
    return out


HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


@dataclass
class DocChunk:
    heading: str
    text: str


def _blocks(lines: list[str]) -> list[tuple[str, bool]]:
    """Split section body into paragraphs; Markdown tables are kept whole (is_table=True)."""
    blocks: list[tuple[str, bool]] = []
    buf: list[str] = []
    in_table = False

    def flush():
        nonlocal buf
        if buf and any(x.strip() for x in buf):
            blocks.append(("\n".join(buf).strip(), in_table))
        buf = []

    for ln in lines:
        is_tab = ln.lstrip().startswith("|")
        if is_tab != in_table:
            flush()
            in_table = is_tab
        if not ln.strip() and not in_table:
            flush()
            continue
        buf.append(ln)
    flush()
    return blocks


def chunk_markdown(content: str, max_tokens: int = 500, overlap: float = 0.1) -> list[DocChunk]:
    """Split by Markdown heading; long sections become ~max_tokens windows with `overlap` carried over.
    Tables are never split."""
    sections: list[tuple[str, list[str]]] = []
    path: list[str] = []
    cur_lines: list[str] = []
    cur_head = ""
    for ln in content.splitlines():
        m = HEADING_RE.match(ln)
        if m:
            if any(x.strip() for x in cur_lines) or (cur_head and not sections):
                sections.append((cur_head, cur_lines))
            elif cur_head:
                sections.append((cur_head, []))
            level = len(m.group(1))
            path = path[: level - 1] + [m.group(2).strip()]
            cur_head = " > ".join(path)
            cur_lines = []
        else:
            cur_lines.append(ln)
    sections.append((cur_head, cur_lines))

    out: list[DocChunk] = []
    ov_tokens = int(max_tokens * overlap)
    for head, lines in sections:
        blocks = _blocks(lines)
        if not blocks:
            continue
        window: list[str] = []
        wtok = 0
        for text, is_table in blocks:
            pieces = [text] if (is_table or approx_tokens(text) <= max_tokens) else split_words(text, max_tokens, overlap)
            for piece in pieces:
                ptok = approx_tokens(piece)
                if window and wtok + ptok > max_tokens:
                    out.append(DocChunk(head, "\n\n".join(window)))
                    prev = " ".join(window).split()
                    carry_words = int(ov_tokens / 1.3)
                    carry = " ".join(prev[-carry_words:]) if carry_words and not is_table else ""
                    window = [carry] if carry else []
                    wtok = approx_tokens(carry) if carry else 0
                window.append(piece)
                wtok += ptok
        if window:
            out.append(DocChunk(head, "\n\n".join(window)))
    return out


# ---------------------------------------------------------------------------
# Explicit references
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Ref:
    kind: str     # jira | servicenow | sharepoint
    id: str
    span: str     # matched text with a little context
    start: int


def extract_refs(text: str | None, jira_projects: Iterable[str] = ("PORT", "BILL", "REP", "SEC"),
                 context: int = 60) -> list[Ref]:
    if not text:
        return []
    keys = "|".join(sorted(map(re.escape, jira_projects), key=len, reverse=True))
    pats = [("jira", re.compile(rf"\b(?:{keys})-\d{{1,6}}\b")), ("servicenow", CASE_RE), ("sharepoint", DOC_RE)]
    out: list[Ref] = []
    seen = set()
    for kind, pat in pats:
        for m in pat.finditer(text):
            rid = m.group(0)
            if (kind, rid) in seen:
                continue
            seen.add((kind, rid))
            a, b = max(0, m.start() - context), min(len(text), m.end() + context)
            out.append(Ref(kind, rid, _WS.sub(" ", text[a:b]).strip(), m.start()))
    return out


# ---------------------------------------------------------------------------
# Category mapping (inconsistent spellings -> controlled list)
# ---------------------------------------------------------------------------

CONTROLLED_CATEGORIES = [
    ("Authentication", ("auth", "login", "log in", "logon", "sign in", "signin", "sign on", "sso", "session",
                         "password", "token", "mfa", "saml", "oauth", "credential", "federation")),
    ("Access & Permissions", ("access", "permission", "role", "entitlement", "privilege", "rbac", "security")),
    ("Account & Profile", ("account", "profile", "user admin", "admin console")),
    ("Billing & Invoicing", ("bill", "invoic", "payment", "charge", "tax", "vat", "pricing", "credit note", "card",
                              "plan", "subscription", "statement", "adjustment", "rounding", "gateway")),
    ("Reporting & Analytics", ("report", "export", "dashboard", "analytics", "csv", "pdf", "chart")),
    ("Batch & Scheduling", ("batch", "nightly", "job", "schedul", "timing", "cron")),
    ("Attachments & Files", ("attach", "upload", "download", "document", "file")),
    ("Integration & API", ("integrat", "api", "webhook", "sync", "connector", "interface", "feed", "import")),
    ("Performance", ("perf", "slow", "latency", "timeout", "time out", "speed", "hang", "lag", "cache")),
    ("Notifications", ("email", "notification", "alert", "mail", "delivery", "template")),
    ("Data Quality", ("data", "duplicate", "missing", "incorrect", "mismatch", "corrupt")),
    ("Installation & Upgrade", ("install", "upgrade", "patch", "deploy", "migration", "update")),
    ("Configuration", ("config", "setting", "setup", "set up")),
    ("User Interface", ("ui", "ux", "display", "layout", "screen", "browser", "page", "render", "navigation",
                        "search", "portal")),
    ("How-to / Question", ("how to", "howto", "question", "query", "advice", "training", "request", "info",
                           "general")),
    ("Defect", ("bug", "defect", "error", "crash", "fail", "broken", "exception")),
]


def standard_category(value: str | None) -> str:
    v = normalise(value).replace("_", " ").replace("-", " ").replace("/", " ")
    v = _WS.sub(" ", v)
    if not v:
        return "Uncategorised"
    for std, keys in CONTROLLED_CATEGORIES:
        for k in keys:
            if (len(k) <= 3 and re.search(rf"\b{re.escape(k)}\b", v)) or (len(k) > 3 and k in v):
                return std
    return "Other"


# ---------------------------------------------------------------------------
# Version helpers
# ---------------------------------------------------------------------------

def vtuple(v: str | None) -> tuple[int, ...]:
    if not v:
        return ()
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def version_in_scope(version: str | None, scope: str | None) -> bool | None:
    """True/False if decidable, None if scope is empty. Supports '8.x', '8.2', '8.2.0-8.2.2', '8.2.1'."""
    if not scope:
        return None
    vt = vtuple(version)
    if not vt:
        return None
    s = scope.strip()
    for part in re.split(r"[,;]", s):
        part = part.strip()
        if not part:
            continue
        if "-" in part and re.match(r"^\d[\d.]*\s*-\s*\d[\d.]*$", part):
            a, b = (vtuple(x) for x in part.split("-"))
            if a <= vt[: len(a)] + vt[len(a):] and vt[: len(b)] <= b:
                return True
            continue
        if part.endswith("+"):
            lo = vtuple(part[:-1])
            if lo and vt[: len(lo)] >= lo:
                return True
            continue
        pt = vtuple(part.replace("x", "").replace("*", ""))
        if pt and vt[: len(pt)] == pt:
            return True
    return False
