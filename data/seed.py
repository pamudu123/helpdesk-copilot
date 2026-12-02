"""Seed the mock source tables and demo users.

    uv run --project data python -m data.seed [--database-url URL]

Truncates the app access tables, servicenow, jira and sharepoint tables, plus intel.chunk and
intel.record_link (stale after a reseed), then inserts everything with COPY in one transaction.
app.run_log and intel.category_map are left alone. Also rewrites data/ground_truth.json.
"""
from __future__ import annotations

import argparse
import os
import time

import psycopg

from .generate import build, write_ground_truth

DEFAULT_URL = "postgresql://postgres@127.0.0.1:54329/app"

# Insert order respects foreign keys. Columns listed explicitly (identity/default columns omitted).
TABLES: list[tuple[str, list[str]]] = [
    ("app.app_user", ["id", "email", "display_name", "title", "role"]),
    ("app.user_customer", ["user_id", "customer_id"]),
    ("app.user_tag", ["user_id", "tag"]),
    ("app.user_group", ["user_id", "group_name"]),
    ("servicenow.customer", ["id", "name", "tier", "region"]),
    ("servicenow.case", ["number", "customer_id", "contact_name", "contact_email", "product", "version", "category",
                         "subcategory", "priority", "state", "assignment_group", "assigned_to", "short_description",
                         "description", "resolution_code", "resolution_notes", "opened_at", "resolved_at", "closed_at",
                         "sla_due_at", "sla_breached", "csat", "duplicate_of", "updated_at"]),
    ("servicenow.journal", ["case_number", "kind", "restricted", "author", "body", "created_at"]),
    ("jira.project", ["key", "name", "restricted"]),
    ("jira.version", ["project_key", "name", "release_date", "released"]),
    ("jira.issue", ["key", "project_key", "issue_type", "summary", "description", "status", "priority", "components",
                    "labels", "affects_versions", "fix_versions", "reporter", "assignee", "created_at", "updated_at",
                    "resolved_at"]),
    ("jira.comment", ["issue_key", "author", "body", "created_at"]),
    ("jira.issue_link", ["from_key", "to_key", "link_type"]),
    ("sharepoint.site", ["id", "name", "url"]),
    ("sharepoint.document", ["id", "site_id", "library", "title", "doc_type", "file_name", "content", "product",
                             "version_scope", "customer_id", "access_tag", "author", "created_at", "modified_at"]),
]

TRUNCATE = [
    "intel.record_link", "intel.chunk",
    "servicenow.journal", "servicenow.case", "servicenow.customer",
    "jira.issue_link", "jira.comment", "jira.issue", "jira.version", "jira.project",
    "sharepoint.document", "sharepoint.site",
    "app.user_group", "app.user_tag", "app.user_customer", "app.app_user",
]


def seed(url: str, data: dict | None = None, verbose: bool = True) -> dict:
    data = data or build()
    t0 = time.perf_counter()
    counts = {}
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE " + ", ".join(TRUNCATE) + " RESTART IDENTITY CASCADE")
            for table, cols in TABLES:
                rows = data["tables"][table]
                with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as copy:
                    for r in rows:
                        copy.write_row([r[c] for c in cols])
                counts[table] = len(rows)
        conn.commit()
    if verbose:
        for t, n in counts.items():
            print(f"{t:24s} {n:6d}")
        print(f"seeded in {time.perf_counter() - t0:.2f}s")
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_URL))
    args = ap.parse_args(argv)
    data = build()
    write_ground_truth(data["ground_truth"])
    seed(args.database_url, data)


if __name__ == "__main__":
    main()
