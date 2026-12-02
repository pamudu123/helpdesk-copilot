"""Evidence items, list envelopes, errors and small parsing helpers (CONTRACTS.md section 7)."""
from __future__ import annotations

import base64
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

EXCERPT_MAX = 600
SOURCES = ("servicenow", "jira", "sharepoint")


class ToolFailure(Exception):
    """Raised inside tool logic; converted to {"error": {...}} by the runtime."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def bad_request(message: str) -> ToolFailure:
    return ToolFailure("bad_request", message)


def not_found(what: str = "record") -> ToolFailure:
    # Same wording whether the record does not exist or the user may not see it.
    return ToolFailure("not_found_or_denied", f"{what} not found or not accessible")


def error(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}


def iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return iso(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def excerpt(*parts: str | None, limit: int = EXCERPT_MAX) -> str:
    text = " ".join(p.strip() for p in parts if p and p.strip())
    text = re.sub(r"\s+", " ", text)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > limit * 0.7:
        cut = cut[:space]
    return cut.rstrip() + "…"


def record_url(source: str, record_id: str | None) -> str | None:
    return f"/records/{source}/{record_id}" if record_id else None


def evidence(
    source: str,
    record_type: str,
    record_id: str | None,
    title: str | None,
    updated_at: Any = None,
    excerpt_text: str | None = None,
    fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "source": source,
        "record_type": record_type,
        "id": record_id,
        "title": title or "",
        "url": record_url(source, record_id),
        "updated_at": iso(updated_at),
        "excerpt": excerpt(excerpt_text) if excerpt_text else "",
        "fields": jsonable(fields or {}),
    }


def envelope(
    items: list[dict[str, Any]],
    total: int | None = None,
    next_cursor: str | None = None,
    coverage_note: str | None = None,
    truncated: bool | None = None,
) -> dict[str, Any]:
    if truncated is None:
        truncated = next_cursor is not None
    return {
        "items": items,
        "total": total,
        "truncated": bool(truncated),
        "next_cursor": next_cursor,
        "coverage_note": coverage_note,
    }


# --- cursors (opaque offsets) ---------------------------------------------------------------

def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"o:{offset}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode()).decode()
        if not raw.startswith("o:"):
            raise ValueError
        offset = int(raw[2:])
        if offset < 0:
            raise ValueError
        return offset
    except Exception:
        raise bad_request("invalid cursor; pass the next_cursor value from a previous result") from None


def page(rows: list[dict[str, Any]], offset: int, limit: int) -> tuple[list[dict[str, Any]], str | None]:
    """rows were fetched with LIMIT limit+1; returns (rows, next_cursor)."""
    if len(rows) > limit:
        return rows[:limit], encode_cursor(offset + limit)
    return rows, None


# --- argument normalisation -----------------------------------------------------------------

def clamp(value: int | None, default: int, lo: int, hi: int) -> int:
    if value is None:
        return default
    return max(lo, min(hi, int(value)))


def parse_ts(value: str | None, name: str) -> datetime | None:
    """Accepts YYYY-MM-DD or full ISO-8601; naive values are treated as UTC."""
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        raise bad_request(f"{name} must be an ISO-8601 date such as 2026-09-01") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def norm(value: str | None) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


CASE_NUMBER_RE = re.compile(r"^CS\d{4,10}$")
ISSUE_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-\d{1,7}$")
DOC_ID_RE = re.compile(r"^DOC-\d{1,8}$")


def norm_id(value: str | None, kind: str) -> str:
    v = (norm(value) or "").upper()
    if not v:
        raise bad_request(f"{kind} is required")
    return v
