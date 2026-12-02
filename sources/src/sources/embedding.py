"""Query embeddings for the history server (OpenAI text-embedding-3-small, 1536 dims).

The OpenAI client is created lazily once. `OPENAI_API_KEY` comes from the environment (or the
git-ignored repo-root .env loaded by config); it is never logged.

Setting `SOURCES_FAKE_EMBEDDINGS=1` (tests, offline demos) swaps in `fake_embed`, a deterministic
hashed bag-of-words vector, so no network call is made. Fixture chunks use the same function.
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
import re
import threading
from collections.abc import Callable

DIMS = 1536
log = logging.getLogger("sources.embedding")

_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was", "were",
         "be", "after", "with", "it", "this", "that", "at", "by", "from", "as", "not", "can", "cannot"}


def fake_embed(text: str) -> list[float]:
    """Deterministic, normalised hashed bag-of-words (plus character trigrams) vector."""
    vec = [0.0] * DIMS
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]
    feats = list(words)
    for w in words:
        feats += [w[i:i + 3] for i in range(max(1, len(w) - 2))]
    for f in feats:
        h = int.from_bytes(hashlib.sha256(f.encode()).digest()[:8], "big")
        vec[h % DIMS] += 1.0 if (h >> 63) == 0 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class EmbeddingUnavailable(Exception):
    pass


class Embedder:
    def __init__(self, model: str):
        self.model = model
        self._client = None
        self._lock = threading.Lock()
        self._override: Callable[[str], list[float]] | None = (
            fake_embed if os.environ.get("SOURCES_FAKE_EMBEDDINGS") in ("1", "true", "on") else None
        )

    def set_override(self, fn: Callable[[str], list[float]] | None) -> None:
        self._override = fn

    def _get_client(self):
        if self._client is None:
            with self._lock:
                if self._client is None:
                    if not os.environ.get("OPENAI_API_KEY"):
                        raise EmbeddingUnavailable("OPENAI_API_KEY is not set")
                    from openai import OpenAI

                    self._client = OpenAI(timeout=10.0, max_retries=2)
        return self._client

    def embed_query(self, text: str) -> list[float]:
        """Returns a 1536-dim vector or raises EmbeddingUnavailable."""
        if self._override is not None:
            return self._override(text)
        try:
            resp = self._get_client().embeddings.create(model=self.model, input=[text[:8000]])
            vec = list(resp.data[0].embedding)
        except EmbeddingUnavailable:
            raise
        except Exception as exc:
            log.warning("embedding failed", extra={"fields": {"exc_type": type(exc).__name__}})
            raise EmbeddingUnavailable(type(exc).__name__) from None
        if len(vec) != DIMS:
            raise EmbeddingUnavailable(f"unexpected embedding size {len(vec)}")
        return vec


def to_pgvector(vec: list[float] | None) -> str | None:
    if vec is None:
        return None
    return "[" + ",".join(f"{v:.7g}" for v in vec) + "]"
