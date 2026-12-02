"""Mock Jira: projects, versions, issues, comments and links."""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta

from .vocab import ENGINEERS, NOW, PERIOD_END, PERIOD_START, PRODUCT_MANAGERS, PROJECTS, UTC, VERSIONS


def dt(y, m, d, h=10, mi=0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Hand-written issues (planted facts and theme bugs)
# ---------------------------------------------------------------------------

SPECIAL_ISSUES = [
    dict(key="PORT-4821", issue_type="Bug", summary="Refresh token rejected after idle timeout",
         description=(
             "## Summary\nAfter the idle timeout elapses, the Portal web client calls POST /oauth/token with the "
             "refresh token. Since 8.2.0 the token service rejects the refresh token with 401 invalid_grant even "
             "though the refresh token TTL (8h) has not been reached. The client then redirects to the login page, "
             "and the next login attempt fails until cookies are cleared because the stale refresh cookie is "
             "replayed.\n\n## Steps to reproduce\n1. Log in to Portal 8.2.x (tenant idle timeout = 15 min).\n"
             "2. Leave the browser idle for 16 minutes.\n3. Click any navigation link.\n\n"
             "**Expected:** access token silently renewed.\n**Actual:** 401 invalid_grant, redirect to login, "
             "login loop (AUTH-4012).\n\n## Environment\nReproduced with Okta as identity provider (OIDC). Not yet "
             "reproduced with Entra ID / ADFS.\n\n## Root cause (analysis)\nThe sliding refresh change (PORT-4688) "
             "marks the refresh token family as inactive when the idle timer fires, so the first refresh after idle "
             "is treated as a replay.\n\n## Workaround\nExtend tenant idle timeout and enable sliding refresh "
             "(Authentication Runbook v3, section 4)."),
         status="In Review", priority="High", components=["Authentication"],
         labels=["auth", "regression", "customer-impact", "8.2"], affects_versions=["8.2.0", "8.2.1", "8.2.2"],
         fix_versions=["8.2.3"], reporter="Grace Liu", assignee="Ivan Petrov",
         created_at=dt(2026, 7, 2, 9, 40), updated_at=dt(2026, 11, 27, 16, 5), resolved_at=None,
         comments=[
             ("Grace Liu", dt(2026, 7, 2, 10, 5), "Seen in three support cases this week (Portal 8.2.0). Linking to the sliding refresh story."),
             ("Ivan Petrov", dt(2026, 7, 9, 14, 20), "Reproduced locally with Okta dev tenant. Token family is revoked by the idle job; the refresh is then flagged as replay."),
             ("Rachel Stone", dt(2026, 8, 18, 11, 0), "Customer impact growing after 8.2.1 rollout. Raising priority to High. Support has a documented workaround (runbook v3 s.4)."),
             ("Ivan Petrov", dt(2026, 10, 30, 17, 45), "Fix implemented: idle job no longer revokes the token family, it only shortens the access token. PR #2231."),
             ("Noah Brooks", dt(2026, 11, 12, 9, 15), "Code review in progress. Need a regression test with Entra ID as IdP before merge."),
             ("Rachel Stone", dt(2026, 11, 27, 16, 5), "Targeting 8.2.3 (planned 15 Dec). Date not final until review and QA complete."),
         ]),
    dict(key="PORT-4688", issue_type="Story", summary="Sliding refresh for long-lived portal sessions",
         description="As a portal admin I want sessions to slide while users are active so that staff are not logged out during work.\n\nAcceptance criteria:\n- Access token renewed silently while active\n- Idle timeout configurable per tenant\n- Refresh token family invalidated on logout",
         status="Done", priority="Medium", components=["Authentication"], labels=["auth", "8.2"],
         affects_versions=[], fix_versions=["8.2.0"], reporter="Rachel Stone", assignee="Elena Rossi",
         created_at=dt(2026, 3, 30, 10, 0), updated_at=dt(2026, 6, 10, 15, 0), resolved_at=dt(2026, 6, 10, 15, 0),
         comments=[("Elena Rossi", dt(2026, 6, 2, 12, 0), "Merged. Idle job now revokes the refresh family after idle timeout."),
                   ("Grace Liu", dt(2026, 6, 9, 10, 0), "QA passed on staging.")]),
    dict(key="PORT-4790", issue_type="Task", summary="Add telemetry for token refresh failures",
         description="Emit a metric and structured log for every failed refresh (reason code, tenant, IdP) to size the impact of PORT-4821.",
         status="In Progress", priority="Medium", components=["Authentication", "API"], labels=["observability"],
         affects_versions=[], fix_versions=["8.2.3"], reporter="Ivan Petrov", assignee="Noah Brooks",
         created_at=dt(2026, 8, 20, 9, 0), updated_at=dt(2026, 11, 20, 9, 0), resolved_at=None,
         comments=[("Noah Brooks", dt(2026, 11, 20, 9, 0), "Dashboards ready in staging.")]),
    dict(key="PORT-3310", issue_type="Bug", summary="SAML assertions rejected when IdP clock is ahead (fixed 30s skew)",
         description="Portal validates NotBefore/NotOnOrAfter with a hardcoded 30 second tolerance. IdPs with clock drift (ADFS, on-prem) cause intermittent login failures with SAML-022.\n\nProposal: make allowed skew configurable (default 120s).",
         status="Done", priority="High", components=["Authentication"], labels=["sso", "saml"],
         affects_versions=["7.5.0", "7.5.1"], fix_versions=["7.6.0"], reporter="Dev Patel", assignee="Grace Liu",
         created_at=dt(2024, 6, 20, 11, 0), updated_at=dt(2024, 11, 18, 9, 0), resolved_at=dt(2024, 11, 4, 16, 0),
         comments=[("Grace Liu", dt(2024, 7, 1, 10, 0), "Confirmed: tolerance hardcoded in SamlValidator."),
                   ("Grace Liu", dt(2024, 11, 4, 16, 0), "Configurable skew merged for 7.6.0.")]),
    dict(key="PORT-3902", issue_type="Bug", summary="Password reset token consumed by email link scanners",
         description="Corporate mail scanners (e.g. Microsoft Safe Links) pre-fetch the reset URL with GET, which consumes the single-use token. Users then see 'link expired'.\n\nFix: require POST confirmation before consuming the token.",
         status="Done", priority="Medium", components=["Notifications", "Authentication"], labels=["email", "password-reset"],
         affects_versions=["7.6.0", "8.0.0"], fix_versions=["8.0.1"], reporter="Maria Lopez", assignee="Elena Rossi",
         created_at=dt(2025, 1, 28, 9, 30), updated_at=dt(2025, 5, 19, 9, 0), resolved_at=dt(2025, 5, 6, 14, 0),
         comments=[("Elena Rossi", dt(2025, 2, 10, 11, 0), "Reproduced with Safe Links on a test M365 tenant."),
                   ("Elena Rossi", dt(2025, 5, 6, 14, 0), "Interstitial confirmation page added. Ships in 8.0.1.")]),
    dict(key="PORT-4410", issue_type="Bug", summary="Ingress body size limit (10 MB) lower than documented attachment limit (25 MB)",
         description="Uploads between 10 and 25 MB fail with HTTP 413 at the ingress controller although the application accepts up to 25 MB.",
         status="Open", priority="Medium", components=["Attachments"], labels=["upload", "infra"],
         affects_versions=["8.1.0", "8.1.1", "8.2.0"], fix_versions=["8.3.0"], reporter="Sam O'Neill", assignee="Noah Brooks",
         created_at=dt(2025, 10, 14, 13, 0), updated_at=dt(2026, 10, 2, 10, 0), resolved_at=None,
         comments=[("Noah Brooks", dt(2025, 11, 3, 10, 0), "Needs infra change on shared ingress; scheduled for 8.3.0."),
                   ("Rachel Stone", dt(2026, 10, 2, 10, 0), "Still seeing cases. Keep in 8.3.0 scope.")]),
    dict(key="BILL-2051", issue_type="Bug", summary="Nightly invoice run aborts with lock timeout on accounts with >50k lines",
         description="Invoice aggregation locks invoice_line rows per account. Concurrent usage import holds row locks, so large accounts hit lock timeout and the batch aborts (BIL-5003).\n\nFix: lock in batches of 5,000 lines and skip-locked retry.",
         status="Done", priority="Highest", components=["Batch Jobs", "Invoicing"], labels=["batch", "performance"],
         affects_versions=["5.4.0", "5.4.1"], fix_versions=["5.4.2"], reporter="Tom Fischer", assignee="Kwame Mensah",
         created_at=dt(2026, 2, 24, 8, 30), updated_at=dt(2026, 10, 5, 9, 0), resolved_at=dt(2026, 9, 22, 17, 0),
         comments=[("Kwame Mensah", dt(2026, 3, 2, 10, 0), "Lock contention confirmed with pg_locks snapshot from customer DB."),
                   ("Sofia Duarte", dt(2026, 6, 15, 10, 0), "Workaround documented in Billing Batch Job Recovery runbook."),
                   ("Kwame Mensah", dt(2026, 9, 22, 17, 0), "Batched locking merged for 5.4.2.")]),
    dict(key="BILL-1642", issue_type="Bug", summary="Invoice-level tax rounding not supported (half-even)",
         description="Tax is rounded per line using half-up. Customers whose ERP rounds at invoice level with half-even see 0.01-0.03 differences.",
         status="Done", priority="Medium", components=["Tax", "Invoicing"], labels=["tax", "rounding"],
         affects_versions=["5.0.0", "5.1.0", "5.1.1"], fix_versions=["5.2.0"], reporter="Priya Raman", assignee="Sofia Duarte",
         created_at=dt(2024, 3, 18, 10, 0), updated_at=dt(2024, 10, 14, 9, 0), resolved_at=dt(2024, 9, 30, 12, 0),
         comments=[("Sofia Duarte", dt(2024, 9, 30, 12, 0), "Rounding mode INVOICE_HALF_EVEN added.")]),
    dict(key="BILL-1899", issue_type="Bug", summary="Client retry after payment timeout creates second capture",
         description="When the confirmation page times out the client retries with a fresh idempotency key; the gateway processes a second capture.",
         status="Done", priority="Highest", components=["Payments"], labels=["payments", "idempotency"],
         affects_versions=["5.2.0", "5.3.0"], fix_versions=["5.3.1"], reporter="Lena Novak", assignee="Raj Iyer",
         created_at=dt(2025, 3, 12, 9, 0), updated_at=dt(2025, 8, 25, 9, 0), resolved_at=dt(2025, 8, 11, 15, 0),
         comments=[("Raj Iyer", dt(2025, 8, 11, 15, 0), "Idempotency key now persisted per invoice attempt.")]),
    dict(key="REP-905", issue_type="Bug", summary="Synchronous export worker exceeds load balancer timeout for large reports",
         description="Exports over ~300s are cut by the load balancer (504). Move export to async streaming worker.",
         status="Done", priority="High", components=["Exports"], labels=["export", "performance"],
         affects_versions=["3.1.0", "3.2.0", "3.2.1"], fix_versions=["3.3.0"], reporter="Yuki Tanaka", assignee="Hannah Weiss",
         created_at=dt(2024, 9, 16, 10, 0), updated_at=dt(2025, 6, 2, 9, 0), resolved_at=dt(2025, 5, 20, 12, 0),
         comments=[("Hannah Weiss", dt(2025, 5, 20, 12, 0), "Streaming export worker merged.")]),
    dict(key="REP-1188", issue_type="Bug", summary="Export regression in 3.5.0: XLSX writer buffers whole result set",
         description="The new XLSX writer in 3.5.0 buffers the entire result set in memory; large exports time out or produce empty files.",
         status="In Progress", priority="High", components=["Exports"], labels=["export", "regression"],
         affects_versions=["3.5.0"], fix_versions=["3.5.1"], reporter="Omar Haddad", assignee="Raj Iyer",
         created_at=dt(2026, 9, 18, 11, 0), updated_at=dt(2026, 11, 25, 10, 0), resolved_at=None,
         comments=[("Raj Iyer", dt(2026, 10, 7, 10, 0), "Switching to streaming writer."),
                   ("Raj Iyer", dt(2026, 11, 25, 10, 0), "Fix in testing, planned for 3.5.1.")]),
    dict(key="REP-1120", issue_type="Bug", summary="Dashboard cache not invalidated on ETL completion for group-shared dashboards",
         description="Cache service ignores ETL completion events for the group namespace; falls back to 24h TTL.",
         status="Done", priority="Medium", components=["Dashboards"], labels=["cache"],
         affects_versions=["3.3.0", "3.4.0"], fix_versions=["3.4.1"], reporter="Marcus Hale", assignee="Hannah Weiss",
         created_at=dt(2025, 7, 1, 10, 0), updated_at=dt(2026, 3, 16, 9, 0), resolved_at=dt(2026, 3, 2, 12, 0),
         comments=[("Hannah Weiss", dt(2026, 3, 2, 12, 0), "Invalidation now covers all namespaces.")]),
    dict(key="REP-1311", issue_type="Bug", summary="Report scheduler stores UTC offset instead of IANA timezone (DST shift)",
         description="Schedules created in local time are stored as a fixed UTC offset, so every DST change shifts delivery by one hour.",
         status="Open", priority="Low", components=["Scheduler"], labels=["timezone", "dst"],
         affects_versions=["3.2.0", "3.3.0", "3.4.0", "3.5.0"], fix_versions=[], reporter="Yuki Tanaka", assignee=None,
         created_at=dt(2024, 10, 30, 10, 0), updated_at=dt(2026, 10, 28, 9, 0), resolved_at=None,
         comments=[("Hannah Weiss", dt(2025, 4, 1, 10, 0), "Requires schema change; not prioritised."),
                   ("Jade Thompson", dt(2026, 10, 28, 9, 0), "Cases again after October clock change. Consider for 3.6.")]),
]

SEC_ISSUES = [
    ("SEC-201", "Task", "Annual penetration test remediation tracking", "Done", dt(2024, 2, 5)),
    ("SEC-202", "Bug", "Verbose error page discloses framework version", "Done", dt(2024, 5, 14)),
    ("SEC-203", "Bug", "Customer admin shared credentials in case comment - rotation procedure", "Done", dt(2024, 9, 2)),
    ("SEC-204", "Bug", "Weak TLS ciphers enabled on legacy export endpoint", "Done", dt(2025, 1, 20)),
    ("SEC-205", "Task", "Secrets manager migration for batch services", "Done", dt(2025, 6, 9)),
    ("SEC-206", "Bug", "Session fixation possible on legacy login form", "Done", dt(2025, 11, 3)),
    ("SEC-207", "Bug", "Billing batch service account credential rotated without scheduler vault update", "In Progress", dt(2026, 11, 26, 7, 30)),
    ("SEC-208", "Task", "Review access logs for svc-billing-batch after rotation incident", "Open", dt(2026, 11, 27, 9, 0)),
    ("SEC-209", "Bug", "Rate limiting missing on password reset endpoint", "Open", dt(2026, 11, 28, 10, 0)),
]

SEC_DESCRIPTIONS = {
    "SEC-207": ("Automated credential rotation for svc-billing-batch ran on 2026-11-26. The scheduler still reads the "
                "previous secret version from the vault path, so the nightly invoice run fails at authentication "
                "(AUTHN_FAILED svc-billing-batch). Affects tenants on Billing 5.4.x using the shared scheduler.\n\n"
                "Containment: manual runs with temporary credential. Do not share details with customers until "
                "the incident review is complete."),
    "SEC-203": "Procedure followed: credential rotated, comment purged from case, customer informed through account manager.",
    "SEC-208": "Check for unexpected use of the old svc-billing-batch secret between 26 and 28 November.",
}

# ---------------------------------------------------------------------------
# Generic issue vocabulary
# ---------------------------------------------------------------------------

GENERIC = {
    "PORT": {
        "components": ["UI", "Notifications", "Admin Console", "API", "Accessibility", "Search", "Authentication", "Attachments"],
        "bugs": [
            "Profile page crashes when phone number field is empty", "Search results ignore status filter",
            "Admin console user list pagination skips records", "Screen reader cannot announce error banners",
            "API returns 500 when ticket subject exceeds 255 characters", "Date picker shows wrong week start for en-GB",
            "Notification preferences not saved for new accounts", "Dark mode renders unreadable table headers",
            "Ticket list sort by priority is alphabetical", "Export of ticket history omits attachments column",
            "Bulk close action times out for more than 200 tickets", "Avatar upload rotates portrait photos",
            "Webhook retries flood customer endpoint", "Locale switch resets unsaved form data",
            "Keyboard focus lost after closing modal dialog", "Role change requires logout to take effect",
            "Typeahead search slow on tenants with 100k tickets", "Email digest includes closed tickets",
            "CSV import fails on UTF-8 BOM", "Mobile layout hides the submit button",
            "Audit log timestamps shown in server timezone", "API pagination cursor expires too quickly",
        ],
        "stories": [
            "Allow admins to customise ticket categories", "Self-service MFA reset", "Tenant branding for login page",
            "Saved searches shared across team", "SCIM provisioning for user accounts", "Accessible colour palette",
            "Configurable data retention per tenant", "Ticket templates for common requests",
        ],
        "tasks": ["Upgrade frontend framework", "Rotate TLS certificates for portal ingress", "Load test 8.x release candidate",
                  "Remove deprecated v1 API endpoints", "Update third-party licence inventory"],
        "epics": ["Portal 8.x modernisation", "Accessibility WCAG 2.2 compliance", "Identity and access improvements"],
    },
    "BILL": {
        "components": ["Invoicing", "Payments", "Tax", "Batch Jobs", "Pricing", "Statements", "API"],
        "bugs": [
            "Credit note PDF shows original invoice number twice", "Proration wrong when plan changes mid-cycle",
            "Statement email attaches previous month's PDF", "Currency symbol missing for CHF invoices",
            "Discount codes applied after tax instead of before", "Usage import rejects files with Windows line endings",
            "Dunning emails sent to inactive billing contacts", "Invoice search does not match partial PO numbers",
            "API rounding of unit price to 2 decimals loses precision", "Payment method expiry reminders sent twice",
            "Invoice template ignores custom footer", "Batch job status page shows stale progress",
            "Refund reason codes not exported to ledger", "Pricing tier boundaries inclusive on wrong side",
            "Late fee calculated on disputed invoices", "Statement totals exclude pending credits",
            "Tax exemption certificate upload fails for PDF/A", "Invoice numbering gap after failed run",
        ],
        "stories": ["Support split invoices per cost centre", "Self-service payment method update", "E-invoicing (Peppol) output",
                    "Usage alerts when spend exceeds threshold", "Multi-currency price books", "Configurable dunning schedule"],
        "tasks": ["Migrate batch scheduler to new cluster", "Upgrade payment gateway SDK", "Archive invoices older than 7 years",
                  "PCI DSS annual review evidence"],
        "epics": ["Billing 5.x performance", "Payments reliability", "E-invoicing compliance"],
    },
    "REP": {
        "components": ["Exports", "Dashboards", "Scheduler", "Data Pipeline", "Charts", "Permissions"],
        "bugs": [
            "Pie chart labels overlap for small slices", "Row-level permissions ignored in drill-down",
            "Filter on custom field returns no rows", "Chart legend colours change between refreshes",
            "Data pipeline drops rows with null region", "Report builder loses column order on save",
            "Scheduled report email has broken image links", "Percentage column rounds to integer in export",
            "Dashboard tile shows NaN for empty periods", "Week numbers wrong around year end (ISO 8601)",
            "Drill-through opens wrong report version", "Share dialog lists deactivated users",
            "Cross-filter between widgets not applied on mobile", "Calculated field division by zero crashes widget",
            "Data pipeline retries create duplicate facts", "Large tables render slowly in Firefox",
        ],
        "stories": ["Natural language filters", "Report version history", "Embed dashboards in portal",
                    "Data dictionary for standard reports", "Alerting on KPI thresholds", "Excel template exports"],
        "tasks": ["Upgrade charting library", "Partition fact tables by month", "Add query timeout metrics"],
        "epics": ["Reporting 3.x self-service", "Data pipeline reliability"],
    },
}
QUALIFIERS = ["", " (regression)", " on Safari", " for large tenants", " after upgrade", " in EU region",
              " when locale is fr-FR", " for read-only roles", " under load", " intermittently"]

KEY_RANGES = {"PORT": (3001, 4990), "BILL": (1401, 2140), "REP": (801, 1390)}
GENERIC_COUNTS = {"PORT": 70, "BILL": 54, "REP": 54}

COMMENT_TEMPLATES = [
    "Reproduced on {ver}.", "Cannot reproduce on {ver}; need more details from support.",
    "PR #{pr} opened.", "PR #{pr} merged to main.", "QA verified on staging.", "Moved to next sprint.",
    "Linked {cases} support cases so far.", "Root cause identified, fix is small.", "Needs product decision.",
    "Added regression test.", "Documentation updated.", "Customer workaround communicated via support.",
    "Lowering priority; low customer impact.", "Blocked by infrastructure change.",
]


def _version_at(project: str, when: date) -> str:
    vs = [v for v, d in VERSIONS[project] if d <= when]
    return vs[-1] if vs else VERSIONS[project][0][0]


def _fix_version(project: str, when: date) -> str:
    for v, d in VERSIONS[project]:
        if d >= when:
            return v
    return VERSIONS[project][-1][0]


def build_jira(rng: random.Random):
    projects = [dict(key=k, name=n, restricted=r) for k, n, r in PROJECTS]
    versions = [dict(project_key=p, name=v, release_date=d, released=d <= NOW.date())
                for p, vs in VERSIONS.items() for v, d in vs]

    issues: list[dict] = []
    comments: list[dict] = []
    links: list[dict] = []

    for sp in SPECIAL_ISSUES:
        sp = dict(sp)
        cs = sp.pop("comments")
        sp["project_key"] = sp["key"].split("-")[0]
        issues.append(sp)
        for author, when, body in cs:
            comments.append(dict(issue_key=sp["key"], author=author, body=body, created_at=when))

    for key, itype, summary, status, created in SEC_ISSUES:
        resolved = created + timedelta(days=rng.randint(10, 60)) if status == "Done" else None
        updated = resolved or min(created + timedelta(days=rng.randint(0, 3), hours=rng.randint(1, 8)), NOW - timedelta(hours=2))
        issues.append(dict(
            key=key, project_key="SEC", issue_type=itype, summary=summary,
            description=SEC_DESCRIPTIONS.get(key, f"Security issue: {summary}. Restricted to the security response team."),
            status=status, priority="Highest" if key == "SEC-207" else rng.choice(["High", "Medium"]),
            components=["Security"], labels=["security", "restricted"], affects_versions=[], fix_versions=[],
            reporter=rng.choice(ENGINEERS["SEC"]), assignee=rng.choice(ENGINEERS["SEC"]),
            created_at=created, updated_at=updated, resolved_at=resolved))
    comments += [
        dict(issue_key="SEC-207", author="Bob Okafor", created_at=dt(2026, 11, 26, 9, 10),
             body="Confirmed: scheduler pulls secret version v41, vault now at v42. Nightly invoice runs failing for tenants on shared scheduler (incl. Vantage Telecom)."),
        dict(issue_key="SEC-207", author="Kwame Mensah", created_at=dt(2026, 11, 28, 14, 0),
             body="Temporary credential issued for manual runs. Permanent fix: scheduler to resolve 'latest' secret version. ETA next week."),
        dict(issue_key="SEC-207", author="Hannah Weiss", created_at=dt(2026, 12, 1, 11, 30),
             body="Incident review scheduled. Support to keep customer comms generic ('batch authentication issue')."),
    ]

    reserved = {i["key"] for i in issues}
    t0, t1 = PERIOD_START - timedelta(days=60), PERIOD_END
    for proj, (k0, k1) in KEY_RANGES.items():
        vocab = GENERIC[proj]
        n = GENERIC_COUNTS[proj]
        pool = ([("Bug", b) for b in vocab["bugs"]] * 3 + [("Story", s) for s in vocab["stories"]] * 2
                + [("Task", t) for t in vocab["tasks"]] + [("Epic", e) for e in vocab["epics"]])
        used: set[str] = set()
        made = []
        while len(made) < n:
            itype, base = rng.choice(pool)
            q = "" if itype in ("Epic", "Story", "Task") else rng.choice(QUALIFIERS)
            summary = base + q
            if summary in used:
                continue
            used.add(summary)
            created = t0 + timedelta(seconds=rng.randint(0, int((t1 - t0).total_seconds())))
            created = created.replace(hour=rng.randint(8, 18), minute=rng.randint(0, 59), second=0)
            made.append((created, itype, summary))
        made.sort()
        step = (k1 - k0) / n
        for i, (created, itype, summary) in enumerate(made):
            num = int(k0 + i * step + rng.randint(0, max(1, int(step) - 1)))
            key = f"{proj}-{num}"
            while key in reserved:
                num += 1
                key = f"{proj}-{num}"
            reserved.add(key)
            age = (NOW - created).days
            if itype == "Epic":
                status = "Done" if age > 400 else "In Progress"
            elif age > 120:
                status = rng.choices(["Done", "Won't Fix", "Open", "In Progress"], [76, 8, 10, 6])[0]
            else:
                status = rng.choices(["Open", "In Progress", "In Review", "Done"], [35, 30, 15, 20])[0]
            resolved = None
            if status in ("Done", "Won't Fix"):
                resolved = min(created + timedelta(days=rng.randint(2, 100), hours=rng.randint(0, 8)), NOW - timedelta(days=1))
            affects = [_version_at(proj, created.date())] if itype == "Bug" else []
            if status == "Done":
                fix = [_fix_version(proj, resolved.date())]
            elif status in ("In Progress", "In Review") or (status == "Open" and rng.random() < 0.4):
                fix = [_fix_version(proj, (NOW + timedelta(days=rng.randint(5, 80))).date())]
            else:
                fix = []
            comp = rng.sample(vocab["components"], k=rng.choice([1, 1, 2]))
            prio = rng.choices(["Highest", "High", "Medium", "Low"], [5, 25, 50, 20])[0]
            desc = _generic_description(rng, itype, summary, proj, created)
            issue = dict(key=key, project_key=proj, issue_type=itype, summary=summary, description=desc,
                         status=status, priority=prio, components=comp,
                         labels=rng.sample(["customer-impact", "tech-debt", "ux", "performance", "backend", "frontend", "triaged"], k=rng.randint(0, 2)),
                         affects_versions=affects, fix_versions=fix,
                         reporter=rng.choice(ENGINEERS[proj] + PRODUCT_MANAGERS), assignee=rng.choice(ENGINEERS[proj] + [None]),
                         created_at=created, updated_at=created, resolved_at=resolved)
            last = created
            end = resolved or (NOW - timedelta(hours=3))
            for _ in range(rng.choices([0, 1, 2, 3, 4, 5], [12, 22, 28, 20, 12, 6])[0]):
                when = created + timedelta(seconds=rng.randint(600, max(601, int((end - created).total_seconds()))))
                body = rng.choice(COMMENT_TEMPLATES).format(ver=affects[0] if affects else _version_at(proj, when.date()),
                                                            pr=rng.randint(1200, 2600), cases=rng.randint(1, 6))
                comments.append(dict(issue_key=key, author=rng.choice(ENGINEERS[proj] + PRODUCT_MANAGERS), body=body, created_at=when))
                last = max(last, when)
            issue["updated_at"] = max(last, resolved or last)
            issues.append(issue)

    # Links
    links += [
        dict(from_key="PORT-4821", to_key="PORT-4688", link_type="is caused by"),
        dict(from_key="PORT-4790", to_key="PORT-4821", link_type="relates to"),
        dict(from_key="SEC-207", to_key="BILL-2051", link_type="relates to"),
        dict(from_key="SEC-208", to_key="SEC-207", link_type="relates to"),
        dict(from_key="REP-1188", to_key="REP-905", link_type="relates to"),
        dict(from_key="PORT-3902", to_key="PORT-3310", link_type="relates to"),
    ]
    by_proj: dict[str, list[dict]] = {}
    for i in issues:
        by_proj.setdefault(i["project_key"], []).append(i)
    seen = {(l["from_key"], l["to_key"]) for l in links}
    for proj in ("PORT", "BILL", "REP"):
        lst = sorted(by_proj[proj], key=lambda i: i["key"])
        epics = [i for i in lst if i["issue_type"] == "Epic"]
        for i in lst:
            if i["issue_type"] in ("Story", "Task") and epics and rng.random() < 0.5:
                pair = (i["key"], rng.choice(epics)["key"])
                if pair not in seen:
                    seen.add(pair)
                    links.append(dict(from_key=pair[0], to_key=pair[1], link_type="relates to"))
        bugs = [i for i in lst if i["issue_type"] == "Bug"]
        for _ in range(20):
            a, b = rng.sample(bugs, 2)
            if (a["key"], b["key"]) in seen or (b["key"], a["key"]) in seen:
                continue
            seen.add((a["key"], b["key"]))
            links.append(dict(from_key=a["key"], to_key=b["key"],
                              link_type=rng.choices(["relates to", "blocks", "duplicates"], [6, 3, 2])[0]))

    issues.sort(key=lambda i: (i["project_key"], int(i["key"].split("-")[1])))
    comments.sort(key=lambda c: (c["issue_key"], c["created_at"]))
    return projects, versions, issues, comments, links


def _generic_description(rng, itype, summary, proj, created) -> str:
    ver = _version_at(proj, created.date())
    if itype == "Bug":
        return (f"## Problem\n{summary}.\n\n## Steps to reproduce\n1. Log in as tenant admin on {ver}.\n"
                f"2. Perform the action described.\n3. Observe the result.\n\n**Expected:** works as documented.\n"
                f"**Actual:** {summary.lower()}.\n\nFound by {'support' if rng.random() < 0.5 else 'QA'}.")
    if itype == "Story":
        return f"As a customer administrator I want: {summary.lower()}.\n\nAcceptance criteria to be refined with product."
    if itype == "Epic":
        return f"Epic: {summary}. Groups the stories and bugs for this initiative."
    return f"Task: {summary}."
