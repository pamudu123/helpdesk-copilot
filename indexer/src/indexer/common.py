"""Shared helpers: DB connections, user impersonation, embedding model, constants."""
from __future__ import annotations

import contextlib
import json
import os
import re
import time
from pathlib import Path
from typing import Iterator, Sequence

import psycopg

PIPELINE_VER = "idx-1.1-oai3s"
LINK_PIPELINE_VER = "link-1.0"
DEFAULT_DSN = "postgresql://postgres@127.0.0.1:54329/app"

ROOT = Path(__file__).resolve().parents[3]          # repo root
INDEXER_DIR = Path(__file__).resolve().parents[2]   # indexer/
REPORTS = Path(os.environ.get("INDEXER_REPORTS") or INDEXER_DIR / "reports")
GROUND_TRUTH = ROOT / "data" / "ground_truth.json"

USERS = {
    "alice": "11111111-1111-4111-8111-111111111111",
    "bob": "22222222-2222-4222-8222-222222222222",
    "carol": "33333333-3333-4333-8333-333333333333",
}

PROJECT_PRODUCT = {"PORT": "Portal", "BILL": "Billing", "REP": "Reporting"}
PRODUCT_PROJECT = {v: k for k, v in PROJECT_PRODUCT.items()}


def dsn() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DSN)


def connect(autocommit: bool = False) -> psycopg.Connection:
    """Service connection (ingestion job). Never used to answer user requests."""
    return psycopg.connect(dsn(), autocommit=autocommit)


@contextlib.contextmanager
def as_user(conn: psycopg.Connection, user_uuid: str) -> Iterator[psycopg.Cursor]:
    """Run queries the way the sources server does: SET LOCAL ROLE authenticated + JWT claims."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("set local role authenticated")
            cur.execute("select set_config('request.jwt.claims', %s, true)",
                        (json.dumps({"sub": user_uuid, "role": "authenticated"}),))
            yield cur


EMBED_DIMS = 1536
EMBED_MAX_TOKENS = 8000          # model limit is 8191 tokens per input
EMBED_BATCH = 512                # inputs per request (API allows up to 2048)
EMBED_PRICE_PER_M = 0.02         # USD per 1M tokens, text-embedding-3-small (OpenAI pricing page; not re-verified)

_env_loaded = False
_client = None
_enc = None
USAGE = {"tokens": 0, "requests": 0}


def load_env() -> None:
    """Load the git-ignored repo-root .env without overriding variables already set."""
    global _env_loaded
    if not _env_loaded:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=False)
        _env_loaded = True


def _encoding():
    global _enc
    if _enc is None:
        try:
            import tiktoken
            _enc = tiktoken.get_encoding("cl100k_base")
        except Exception:  # offline: fall back to a character cut
            _enc = False
    return _enc


def truncate_tokens(text: str, limit: int = EMBED_MAX_TOKENS) -> str:
    enc = _encoding()
    if not enc:
        return text[: limit * 3]
    toks = enc.encode(text, disallowed_special=())
    return text if len(toks) <= limit else enc.decode(toks[:limit])


def fake_embedding(text: str) -> list[float]:
    """Deterministic hashed bag-of-words vector (tests / offline fixture runs only)."""
    import hashlib
    import math
    v = [0.0] * EMBED_DIMS
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        h = int.from_bytes(hashlib.md5(w.encode()).digest()[:4], "little")
        v[h % EMBED_DIMS] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _use_fake() -> bool:
    load_env()
    return os.environ.get("EMBED_FAKE", "") == "1"


def _openai():
    global _client
    if _client is None:
        load_env()
        from openai import OpenAI
        if not os.environ.get("OPENAI_API_KEY"):
            raise SystemExit("OPENAI_API_KEY is not set (expected in repo-root .env); set EMBED_FAKE=1 for offline runs")
        _client = OpenAI(max_retries=0, timeout=120)
    return _client


def _embed_request(batch: list[str]) -> list[list[float]]:
    import openai
    delay = 2.0
    for attempt in range(8):
        try:
            resp = _openai().embeddings.create(model=embed_model(), input=batch)
            USAGE["tokens"] += resp.usage.total_tokens
            USAGE["requests"] += 1
            return [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
        except (openai.RateLimitError, openai.APIConnectionError, openai.APITimeoutError,
                openai.InternalServerError) as e:
            if attempt == 7:
                raise
            print(f"embedding request retry {attempt + 1} after {type(e).__name__}; sleeping {delay:.0f}s")
            time.sleep(delay)
            delay = min(delay * 2, 60)
        except openai.APIStatusError as e:
            if e.status_code >= 500 and attempt < 7:
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            raise
    raise RuntimeError("unreachable")


def pipeline_ver() -> str:
    """Fake (offline/test) vectors get their own pipeline version so a real run re-embeds them."""
    return PIPELINE_VER + ("-fake" if _use_fake() else "")


def embed_model() -> str:
    load_env()
    return os.environ.get("EMBED_MODEL") or "text-embedding-3-small"


def embed_texts(texts: Sequence[str], batch_size: int = EMBED_BATCH) -> list[list[float]]:
    """Same model for documents and queries (no query prefix)."""
    if not texts:
        return []
    if _use_fake():
        return [fake_embedding(t) for t in texts]
    out: list[list[float]] = []
    clean = [truncate_tokens(t) if t.strip() else "(empty)" for t in texts]
    enc = _encoding()
    batch: list[str] = []
    btok = 0
    for t in clean:
        n = len(enc.encode(t, disallowed_special=())) if enc else len(t) // 3
        if batch and (len(batch) >= batch_size or btok + n > 250_000):   # API caps tokens per request
            out.extend(_embed_request(batch))
            batch, btok = [], 0
        batch.append(t)
        btok += n
    if batch:
        out.extend(_embed_request(batch))
    return out


def embed_documents(texts: Sequence[str], batch_size: int = EMBED_BATCH) -> list[list[float]]:
    return embed_texts(texts, batch_size)


def embed_queries(texts: Sequence[str]) -> list[list[float]]:
    return embed_texts(texts)


def vec_literal(v: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def parse_vec(s: str | None):
    import numpy as np
    if s is None:
        return None
    return np.array([float(x) for x in s.strip("[]").split(",")], dtype=np.float32)


def ground_truth_path() -> Path:
    return Path(os.environ.get("GROUND_TRUTH") or GROUND_TRUTH)


def load_ground_truth() -> dict | None:
    p = ground_truth_path()
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


class Timer:
    def __init__(self):
        self.marks: dict[str, float] = {}
        self._t = time.perf_counter()

    def lap(self, name: str) -> float:
        now = time.perf_counter()
        self.marks[name] = round(now - self._t, 3)
        self._t = now
        return self.marks[name]
