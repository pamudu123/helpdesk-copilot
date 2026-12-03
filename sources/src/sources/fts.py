"""Full-text query relaxation shared by the keyword search tools.

`websearch_to_tsquery` treats a quoted phrase as exact adjacency ("SAML login failures" becomes
saml <-> login <-> failur), so a natural phrasing often matches nothing while the same words
unquoted match the right record. A search that finds nothing is therefore retried with looser
forms of the same text: first without phrase quotes (every word still required), then any of
the words. The level is picked by an existence check, so every page of one search uses the
same query and pagination stays consistent.
"""
from __future__ import annotations

import re
from typing import Any

from psycopg import Connection


def relaxed_queries(q: str) -> list[str]:
    """`q` itself, then the same text without phrase quotes, then any of its words (OR)."""
    q = q.strip()
    out = [q]
    unquoted = re.sub(r"\s+", " ", q.replace('"', " ")).strip()
    if unquoted and unquoted not in out:
        out.append(unquoted)
    words = [w for w in unquoted.split(" ") if w and w.lower() != "or" and not w.startswith("-")]
    if len(words) > 1:
        any_word = " OR ".join(words)
        if any_word not in out:
            out.append(any_word)
    return out


def pick_query(conn: Connection, q: str, exists_sql: str, params: dict[str, Any]) -> tuple[str, str | None]:
    """The first form of `q` that matches anything, and a note when it is not `q` itself.
    `exists_sql` selects a row when the tsquery `%(q)s` matches with the tool's filters applied;
    when no form matches, `q` itself is used (no note)."""
    cands = relaxed_queries(q)
    for i, cand in enumerate(cands):
        if conn.execute(exists_sql, {**params, "q": cand}).fetchone():
            if i == 0:
                return cand, None
            how = "any of these words" if i == len(cands) - 1 and " OR " in cand else "all of these words, not as an exact phrase"
            return cand, (f"No exact match for {q!r}; showing matches for {cand!r} ({how}). "
                          "Check each result's relevance before citing it.")
    return q, None
