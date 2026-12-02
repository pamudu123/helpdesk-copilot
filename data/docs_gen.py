"""Mock SharePoint: sites and ~100 Markdown documents."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from .vocab import (CONTACTS, CUSTOMER_IDS, CUSTOMER_NAME, NOW, PRODUCT_PROJECT, SLA_HOURS, UTC, VERSIONS,
                    contact_email)

SITES = [
    dict(id="support-kb", name="Support Knowledge Base", url="https://aurelion.sharepoint.example/sites/support-kb"),
    dict(id="engineering", name="Engineering", url="https://aurelion.sharepoint.example/sites/engineering"),
    dict(id="customer-success", name="Customer Success", url="https://aurelion.sharepoint.example/sites/customer-success"),
]

AUTH_RUNBOOK_SLUG = "auth-runbook-v3"
AUTH_RUNBOOK_ID = "DOC-0042"


def d(y, m, dd, h=10) -> datetime:
    return datetime(y, m, dd, h, 0, tzinfo=UTC)


def _escalation_section(n: int, product: str) -> str:
    proj = PRODUCT_PROJECT.get(product, "PORT")
    return (f"## {n}. Escalation\n\n"
            f"{n}.1. If the workaround does not help within one business day, escalate to L3 (Engineering) with: "
            "case number, tenant id, product version, timestamps (UTC) of two failing attempts, and logs/HAR.\n"
            f"{n}.2. Search the {proj} Jira project for an existing defect before raising a new one. Link the case "
            "in the Jira issue description, not only in a comment.\n"
            f"{n}.3. P1 cases: page the on-call engineer via the incident bridge and follow the Major Incident "
            "Communication runbook.\n")


def _history(n: int, rows: list[tuple[str, str, str]]) -> str:
    out = f"## {n}. Revision history\n\n| Version | Date | Author | Change |\n|---|---|---|---|\n"
    for i, (dt_, au, ch) in enumerate(rows, 1):
        out += f"| {i}.0 | {dt_} | {au} | {ch} |\n"
    return out


def runbook(title, product, scope, purpose, symptoms, workaround_title, workaround, diagnosis, permanent, related, history) -> str:
    md = f"# {title}\n\n**Product:** {product}  \n**Applies to:** {scope}  \n**Owner:** Support Knowledge Team\n\n"
    md += f"## 1. Purpose\n\n{purpose}\n\n"
    md += f"## 2. Scope and applicability\n\nThis runbook applies to {product} {scope}. Check the customer's exact version in the case before applying any step. Steps marked *(admin)* need tenant administrator rights.\n\n"
    md += "## 3. Symptoms\n\n" + "\n".join(f"- {s}" for s in symptoms) + "\n\n"
    md += f"## 4. {workaround_title}\n\n" + "\n".join(f"4.{i}. {s}" for i, s in enumerate(workaround, 1)) + "\n\n"
    md += "## 5. Diagnosis\n\n" + "\n".join(f"5.{i}. {s}" for i, s in enumerate(diagnosis, 1)) + "\n\n"
    md += f"## 6. Permanent fix\n\n{permanent}\n\n"
    md += _escalation_section(7, product) + "\n"
    md += _comms_section(8, title, workaround_title) + "\n"
    md += _faq_section(9, product, scope) + "\n"
    md += "## 10. Related\n\n" + "\n".join(f"- {r}" for r in related) + "\n\n"
    md += _history(11, history)
    return md


def _comms_section(n: int, title: str, workaround_title: str) -> str:
    return (f"## {n}. Customer communication\n\n"
            f"{n}.1. First response (within the priority's response target):\n\n"
            "> Thank you for reporting this. We recognise the behaviour you describe and are checking it against a known "
            "issue. Could you send us the time (with timezone) of two recent occurrences, the number of people affected, "
            "and a browser network capture (HAR) or job log if available?\n\n"
            f"{n}.2. When proposing the workaround, explain that it is temporary, what it changes and any side effects "
            "(for example a longer timeout or reduced batch throughput). Reference this runbook by title "
            f"(\"{title}\", section 4: {workaround_title.lower()}) in the case work notes so the link is traceable.\n"
            f"{n}.3. Never share internal Jira comments, security project details or other customers' names. Say "
            "\"a known issue that engineering is fixing\" and give the planned version only if the Jira version is released "
            "or the release date has been confirmed by product management.\n"
            f"{n}.4. Before resolving, confirm with the customer that the workaround is in place and has held for at least one "
            "business day. Use resolution code *Solved (Workaround)* or *Solved (Permanently)* accordingly.\n")


def _faq_section(n: int, product: str, scope: str) -> str:
    return (f"## {n}. Frequently asked questions\n\n"
            f"**Does this affect all tenants on {product} {scope}?** No. It depends on configuration and usage patterns; "
            "check the symptoms in section 3 before applying anything.\n\n"
            "**Can the customer apply the workaround themselves?** Yes, if they have tenant administrator rights. Support "
            "can apply it with written approval recorded in the case.\n\n"
            "**Will the workaround be overwritten by an upgrade?** Configuration values are preserved during upgrades. "
            "Review them after the permanent fix is installed and revert to the customer's policy values if appropriate.\n\n"
            "**What if the customer is on an unsupported version?** Recommend an upgrade to a supported version (see the "
            "Version support matrix wiki page) and apply the workaround only as a short-term measure.\n")


def build_documents(rng: random.Random, issues: list[dict]) -> list[dict]:
    """Returns documents with ids assigned (DOC-0042 is the Authentication Runbook v3)."""
    docs: list[dict] = []

    def add(slug, site, library, title, doc_type, content, created, modified=None, product=None, scope=None,
            customer=None, restricted=False, author=None, ext="docx"):
        modified = modified or created + timedelta(days=rng.randint(0, 120))
        modified = max(created, min(modified, NOW - timedelta(hours=20)))
        fname = "".join(ch if ch.isalnum() else "_" for ch in title).strip("_")
        while "__" in fname:
            fname = fname.replace("__", "_")
        docs.append(dict(slug=slug, site_id=site, library=library, title=title, doc_type=doc_type,
                         file_name=f"{fname}.{ext}", content=content, product=product, version_scope=scope,
                         customer_id=customer, access_tag="sp:restricted" if restricted else None,
                         author=author or rng.choice(["Carol Jensen", "Dev Patel", "Priya Raman", "Yuki Tanaka", "Maria Lopez", "Marcus Hale"]),
                         created_at=created, modified_at=modified))

    # ---------------- Runbooks ----------------
    add(AUTH_RUNBOOK_SLUG, "support-kb", "Runbooks", "Authentication Runbook v3", "runbook", runbook(
        "Authentication Runbook v3", "Portal", "8.x (8.0.0 and later)",
        "Diagnose and work around sign-in, session and token problems in Portal 8.x. Supersedes Authentication Runbook v2 (7.x).",
        ["Users are signed out after a period of inactivity and cannot sign back in.",
         "Login loop: credentials accepted by the IdP, Portal returns to the login page.",
         "Browser shows AUTH-4012 'Unable to renew your session' or the token endpoint returns 401 invalid_grant.",
         "Clearing cookies or using a private window temporarily restores access."],
        "Temporary workaround: extend the idle timeout",
        ["Confirm the symptom matches section 3 and the tenant runs Portal 8.2.0, 8.2.1 or 8.2.2 (known defect PORT-4821).",
         "*(admin)* Open Admin Console > Security > Session Policy.",
         "Raise **Idle timeout** from the default 15 minutes to 60 minutes (maximum 120). Longer idle timeouts reduce how often the defective refresh path runs.",
         "Enable **Sliding refresh** (`auth.refresh.sliding = true`) so active users renew silently.",
         "Save; the change applies to new logins. Ask affected users to clear cookies for the portal domain once.",
         "Record in the case work notes: old/new idle timeout, time of change, and that this is a temporary workaround for PORT-4821.",
         "Plan to revert the idle timeout to the customer's policy value after upgrading to 8.2.3, where PORT-4821 is fixed."],
        ["Collect a HAR file covering the idle period and the failed renewal.",
         "Check POST /oauth/token responses: 401 with `error=invalid_grant` right after the idle timeout points to PORT-4821.",
         "Check the tenant's IdP (Okta, Entra ID, ADFS). PORT-4821 was reproduced with Okta; record the IdP in the case.",
         "Compare access token TTL, refresh token TTL and idle timeout in Session Policy. Misconfigured TTLs (refresh shorter than idle) cause similar symptoms and are fixed by correcting the policy.",
         "If the refresh succeeds but the user is still redirected, check third-party cookie blocking (see How-to: Portal cookies and browsers)."],
        "PORT-4821 (refresh token rejected after idle timeout) is fixed in Portal 8.2.3, planned release 15 December 2026. Until then use section 4. Patched build 8.2.2-hf1 is available from Engineering for P1 customers only.",
        ["Jira PORT-4821 — Refresh token rejected after idle timeout", "Jira PORT-4688 — Sliding refresh (8.2.0)",
         "Solution design: Token refresh and sliding sessions (8.2)", "Authentication Runbook v2 (7.x, superseded)"],
        [("2025-03-12", "Dev Patel", "First version for 8.0"), ("2026-07-15", "Alice Martin", "Added idle-timeout workaround (section 4) for PORT-4821"),
         ("2026-11-20", "Carol Jensen", "Updated fix version to 8.2.3")]),
        created=d(2025, 3, 12), modified=d(2026, 11, 20), product="Portal", scope="8.x", author="Dev Patel")

    add("auth-runbook-v2", "support-kb", "Runbooks", "Authentication Runbook v2", "runbook", runbook(
        "Authentication Runbook v2", "Portal", "7.x",
        "Troubleshoot login and session problems in Portal 7.x. **Superseded by v3 for 8.x tenants.**",
        ["Login fails after password change.", "Session ends earlier than configured.", "SSO users redirected to local login."],
        "Workaround: reset the session store",
        ["*(admin)* Admin Console > System > Sessions > Purge stale sessions.", "Ask the user to log in again.",
         "If the problem continues, check the session timeout in Settings > Security (7.x layout)."],
        ["Check portal server logs for SESSION_STORE_FULL.", "Confirm the browser accepts cookies."],
        "Upgrade to 8.x where the session store was replaced.",
        ["Authentication Runbook v3 (8.x)"], [("2023-09-01", "Dev Patel", "Initial"), ("2024-06-10", "Maria Lopez", "Session purge steps")]),
        created=d(2023, 9, 1), modified=d(2024, 6, 10), product="Portal", scope="7.x", author="Dev Patel")

    add("sso-saml-runbook", "support-kb", "Runbooks", "SSO and SAML Troubleshooting Runbook", "runbook", runbook(
        "SSO and SAML Troubleshooting Runbook", "Portal", "7.4 and later",
        "Resolve federated (SAML 2.0) login failures.",
        ["Error SAML-022 'Assertion NotBefore condition not met'.", "First SSO attempt fails, retry works.",
         "'Response expired' after authenticating at the IdP."],
        "Workaround: correct IdP clock drift",
        ["Ask the customer's IdP admin to check NTP synchronisation on all IdP servers.",
         "Compare IssueInstant in the SAML response with Portal server time (UTC). Drift above 30s fails on 7.5.x.",
         "On 7.6.0 and later, *(admin)* set Admin Console > SSO > Allowed clock skew to 120-180 seconds."],
        ["Capture the SAML response with a browser SAML tracer.", "Check NotBefore / NotOnOrAfter against server time.",
         "Validate the IdP signing certificate has not expired."],
        "PORT-3310: configurable clock skew delivered in 7.6.0.",
        ["Jira PORT-3310", "How-to: Configure SSO with Microsoft Entra ID", "How-to: Configure SSO with Okta"],
        [("2024-07-08", "Dev Patel", "Initial"), ("2024-11-25", "Sam O'Neill", "7.6.0 clock skew setting")]),
        created=d(2024, 7, 8), modified=d(2024, 11, 25), product="Portal", scope="7.4+", author="Sam O'Neill")

    add("email-delivery-runbook", "support-kb", "Runbooks", "Email Delivery Troubleshooting Runbook", "runbook", runbook(
        "Email Delivery Troubleshooting Runbook", "Portal", "7.x and 8.x",
        "Find out why notification, password reset and activation emails do not arrive.",
        ["Password reset email never arrives.", "Reset link reports 'expired' on first click.", "Emails delayed by hours."],
        "Workaround: allowlist the sender and exclude portal links from link rewriting",
        ["Ask the customer to allowlist notifications@portal.aurelion.example at their mail gateway.",
         "Ask them to exclude the portal domain from Safe Links / URL rewriting (link scanners consume one-time tokens before 8.0.1).",
         "Resend the email from Admin Console > Users > Resend activation."],
        ["Check the outbound mail log for the message id and remote MX response.", "Check SPF and DKIM results in the customer's message trace.",
         "If delivered but 'expired', a scanner consumed the token (PORT-3902)."],
        "PORT-3902 fixed in 8.0.1: reset tokens are consumed only after explicit confirmation.",
        ["Jira PORT-3902", "Wiki: Notification sender domains"], [("2025-02-03", "Maria Lopez", "Initial"), ("2025-05-26", "Maria Lopez", "8.0.1 fix")]),
        created=d(2025, 2, 3), modified=d(2025, 5, 26), product="Portal", scope="7.x-8.x", author="Maria Lopez")

    add("billing-batch-runbook", "support-kb", "Runbooks", "Billing Batch Job Recovery Runbook", "runbook", runbook(
        "Billing Batch Job Recovery Runbook", "Billing", "5.x",
        "Recover failed nightly invoice runs and prevent repeat failures.",
        ["Invoice run status FAILED at step 4 (line aggregation).", "Lock timeout or deadlock errors in the batch log (BIL-5003).",
         "Only small accounts invoiced; large accounts missing.", "Batch fails at start with AUTHN_FAILED."],
        "Workaround: re-run with reduced parallelism",
        ["*(admin)* Billing Admin > Batch > Runs: open the failed run and note failed account ids.",
         "Set batch parallelism to 4 (Settings > Batch > Worker threads).",
         "Re-run for failed accounts only ('Retry failed').",
         "Move the usage import schedule so it does not overlap the invoice window (e.g. 22:00).",
         "If the run fails at start with AUTHN_FAILED, do not retry repeatedly: escalate to Engineering on-call (credential issue)."],
        ["Download the batch log; search for 'lock timeout', 'deadlock', 'AUTHN_FAILED'.",
         "Count usage lines per failing account; >50k lines matches BILL-2051.", "Check whether a usage import was running at the same time."],
        "BILL-2051 fixed in 5.4.2 (batched locking). Authentication failures at batch start are handled by Engineering.",
        ["Jira BILL-2051", "Solution design: Billing batch architecture"], [("2026-03-05", "Tom Fischer", "Initial"), ("2026-10-08", "Priya Raman", "5.4.2 fix, AUTHN_FAILED note")]),
        created=d(2026, 3, 5), modified=d(2026, 10, 8), product="Billing", scope="5.x", author="Tom Fischer")

    add("export-runbook", "support-kb", "Runbooks", "Report Export Performance Runbook", "runbook", runbook(
        "Report Export Performance Runbook", "Reporting", "3.x",
        "Handle exports that time out, fail or return empty files.",
        ["HTTP 504 on export.", "Error REP-EXP-408.", "0-byte XLSX for large date ranges."],
        "Workaround: use asynchronous export",
        ["Ask the user to choose Export > 'Email me when ready' instead of direct download.",
         "For very large ranges, split by quarter.", "On 3.5.0, prefer CSV over XLSX until REP-1188 is fixed."],
        ["Check export worker logs for statement timeout.", "Note row count and date range.", "Check version: 3.1-3.2.1 (REP-905) or 3.5.0 (REP-1188)."],
        "REP-905 fixed in 3.3.0. REP-1188 (3.5.0 regression) planned for 3.5.1.",
        ["Jira REP-905", "Jira REP-1188"], [("2024-10-01", "Yuki Tanaka", "Initial"), ("2026-09-25", "Omar Haddad", "3.5.0 regression")]),
        created=d(2024, 10, 1), modified=d(2026, 9, 25), product="Reporting", scope="3.x", author="Yuki Tanaka")

    add("reporting-cache-runbook", "support-kb", "Runbooks", "Reporting Cache and Refresh Runbook", "runbook", runbook(
        "Reporting Cache and Refresh Runbook", "Reporting", "3.3 and later",
        "Fix dashboards that show stale data.",
        ["Dashboard shows yesterday's figures.", "Export shows newer numbers than dashboard.", "'Last refreshed' older than the ETL run."],
        "Workaround: flush the dashboard cache after ETL",
        ["*(admin)* Reporting Admin > Cache > Flush namespace 'group'.", "Schedule a flush 15 minutes after the ETL completes.",
         "Ask users to reload with cache bypass (Shift+Reload)."],
        ["Compare ETL completion time with dashboard 'last refreshed'.", "Check cache service logs for ETL completion events."],
        "REP-1120 fixed in 3.4.1.", ["Jira REP-1120"], [("2025-07-10", "Marcus Hale", "Initial"), ("2026-03-20", "Marcus Hale", "3.4.1 fix")]),
        created=d(2025, 7, 10), modified=d(2026, 3, 20), product="Reporting", scope="3.3+", author="Marcus Hale")

    for slug, title, product, scope, created, restricted in [
        ("incident-mgmt", "Major Incident Communication Runbook", None, None, d(2024, 1, 15), False),
        ("db-failover", "Database Failover Runbook", None, None, d(2024, 4, 2), True),
        ("tenant-provisioning", "Tenant Provisioning Runbook", "Portal", "8.x", d(2025, 4, 1), False),
        ("cert-renewal", "TLS Certificate Renewal Runbook", None, None, d(2024, 8, 19), False),
        ("usage-import", "Usage Import Failure Runbook", "Billing", "5.x", d(2025, 1, 9), False),
    ]:
        add(slug, "engineering" if restricted else "support-kb", "Runbooks", title, "runbook",
            _generic_runbook(rng, title, product or "All products", scope or "all versions", restricted),
            created=created, product=product, scope=scope, restricted=restricted)

    # ---------------- How-tos ----------------
    add("tax-rounding-howto", "support-kb", "How-To", "How to configure tax rounding rules", "how_to",
        "# How to configure tax rounding rules\n\n**Product:** Billing 5.x\n\nBilling calculates tax per line by default (half-up). "
        "Customers whose ERP rounds at invoice level see differences of 0.01-0.03.\n\n## Steps\n\n1. *(admin)* Billing Admin > Tax > Rounding.\n"
        "2. Choose **Line (half-up)** or **Invoice (half-even)**. Invoice-level half-even is available from 5.2.0 (BILL-1642).\n"
        "3. Changes apply to invoices generated after saving. Issue credit notes for historic differences if the customer requests.\n\n"
        "## Notes\n\n- On 5.0-5.1.1 only line rounding is available; the workaround is a manual adjustment line.\n- Document the change in the case.\n",
        created=d(2024, 4, 22), modified=d(2024, 10, 20), product="Billing", scope="5.x")
    add("scheduled-reports-howto", "support-kb", "How-To", "How to schedule reports in the right timezone", "how_to",
        "# How to schedule reports in the right timezone\n\n**Product:** Reporting 3.x\n\nThe scheduler stores the UTC offset at the time a schedule is "
        "saved (REP-1311). After a daylight-saving change, deliveries move by one hour.\n\n## Steps\n\n1. Open the schedule and set the **Timezone** field "
        "explicitly (e.g. Europe/London) instead of 'Browser default'.\n2. Re-save every schedule after each clock change until REP-1311 is fixed.\n"
        "3. Alternatively, schedule in UTC and tell recipients.\n\n## Bulk re-save\n\nAdmins can use Reporting Admin > Schedules > Select all > Re-save.\n",
        created=d(2024, 11, 12), modified=d(2026, 10, 30), product="Reporting", scope="3.2+")
    howtos = [
        ("How to configure SSO with Microsoft Entra ID", "Portal", "8.x"), ("How to configure SSO with Okta", "Portal", "7.x-8.x"),
        ("How to bulk import users from CSV", "Portal", "8.x"), ("How to set up webhooks", "Portal", "8.x"),
        ("How to export tickets to CSV", "Portal", "7.x-8.x"), ("How to work within API rate limits", "Portal", "8.x"),
        ("How to reset MFA for a user", "Portal", "8.x"), ("How to customise invoice templates", "Billing", "5.x"),
        ("How to share dashboards with groups", "Reporting", "3.x"), ("How to configure data retention", "Portal", "8.1+"),
        ("How to attach large files", "Portal", "8.x"), ("How to export the audit log", "Portal", "8.x"),
        ("How to issue credit notes", "Billing", "5.x"),
    ]
    for i, (title, product, scope) in enumerate(howtos):
        add(f"howto-{i}", "support-kb", "How-To", title, "how_to", _howto(rng, title, product, scope),
            created=d(2024, 2, 1) + timedelta(days=rng.randint(0, 900)), product=product, scope=scope)

    # ---------------- Release notes ----------------
    for proj, vs in VERSIONS.items():
        product = {"PORT": "Portal", "BILL": "Billing", "REP": "Reporting"}[proj]
        for v, rel in vs:
            rel_dt = datetime(rel.year, rel.month, rel.day, 9, tzinfo=UTC)
            draft = rel_dt > NOW
            if draft and v not in ("8.2.3", "3.5.1"):
                continue
            fixed = [i for i in issues if i["project_key"] == proj and v in i["fix_versions"]
                     and (i["status"] == "Done" or draft) and i["issue_type"] in ("Bug", "Story")]
            known = []
            if proj == "PORT" and v in ("8.2.1", "8.2.2"):
                known.append(("PORT-4821", "Refresh token rejected after idle timeout. Workaround: Authentication Runbook v3, section 4."))
            if proj == "PORT" and v == "8.2.0":
                pass
            if proj == "REP" and v == "3.5.0":
                known.append(("REP-1188", "Large XLSX exports may time out. Use CSV or asynchronous export."))
            if proj == "PORT" and v in ("8.1.0", "8.1.1", "8.2.0", "8.2.1", "8.2.2"):
                known.append(("PORT-4410", "Attachments over 10 MB rejected by the gateway (413)."))
            created = rel_dt - timedelta(days=7) if not draft else d(2026, 11, 24)
            title = f"{product} {v} Release Notes" + (" (DRAFT)" if draft else "")
            add(f"rn-{proj}-{v}", "engineering" if draft else "support-kb", "Release Notes", title, "release_note",
                _release_note(rng, product, v, rel, fixed, known, draft), created=created,
                modified=created + timedelta(days=rng.randint(0, 10)), product=product, scope=v, author="Rachel Stone" if proj == "PORT" else rng.choice(["Victor Almeida", "Jade Thompson"]),
                ext="md")

    # ---------------- Solution designs ----------------
    designs = [
        ("Solution design: Token refresh and sliding sessions (8.2)", "Portal", "8.2", False,
         "Introduces sliding refresh (PORT-4688). The idle job revokes the refresh token family when the idle timeout fires. "
         "Risk noted in review: a refresh arriving just after the idle job may be treated as replay — mitigated by grace window (not implemented in 8.2.0)."),
        ("Solution design: Billing batch architecture", "Billing", "5.x", False,
         "Nightly invoice run: extract usage, aggregate lines per account, price, tax, render. Aggregation locks invoice_line rows per account. "
         "Scheduler authenticates with service account svc-billing-batch whose secret is read from the vault at job start."),
        ("Solution design: Reporting cache layer", "Reporting", "3.3+", False,
         "Two-level cache (tile and query). Invalidation via ETL completion events per namespace (user, group, tenant)."),
        ("Solution design: Multi-region deployment", None, None, False, "Active-passive across EU and US regions; RPO 15 minutes, RTO 2 hours."),
        ("Solution design: SSO federation service", "Portal", "7.6+", False, "SAML 2.0 and OIDC federation; configurable clock skew; per-tenant IdP metadata refresh."),
        ("Solution design: Payment idempotency", "Billing", "5.3.1+", False, "Idempotency key per invoice payment attempt persisted before calling the gateway (BILL-1899)."),
        ("Solution design: Export service v2", "Reporting", "3.3+", False, "Streaming export worker with async delivery; XLSX writer change in 3.5.0 (see REP-1188)."),
        ("Solution design: Notification service", "Portal", "8.x", False, "Templated email/SMS; sender domain notifications@portal.aurelion.example; DKIM rotation quarterly."),
        ("Solution design: Data warehouse pipeline", "Reporting", "3.x", False, "Nightly ETL 02:00-04:30 UTC; late-arriving facts handled by daily reconciliation."),
        ("Solution design: Secrets rotation for service accounts", None, None, True,
         "Automated rotation every 90 days. Consumers must resolve the 'latest' version at runtime. Known gap: scheduler pins secret version (see SEC-207)."),
    ]
    for i, (title, product, scope, restricted, gist) in enumerate(designs):
        add(f"design-{i}", "engineering", "Designs", title, "solution_design", _design(rng, title, gist),
            created=d(2024, 3, 1) + timedelta(days=rng.randint(0, 950)) if i not in (0, 9) else (d(2026, 3, 20) if i == 0 else d(2026, 5, 4)),
            product=product, scope=scope, restricted=restricted, author=rng.choice(["Ivan Petrov", "Kwame Mensah", "Hannah Weiss", "Elena Rossi"]))

    # ---------------- Meeting notes ----------------
    meetings = [
        ("Support-Engineering sync 2026-07-08", d(2026, 7, 8), False,
         "- Spike of portal logout cases after 8.2.0 (8 this week). Engineering opened PORT-4821.\n- Support to document a workaround in Authentication Runbook v3.\n- Action: Alice Martin to update runbook section 4."),
        ("Support-Engineering sync 2026-08-19", d(2026, 8, 19), False,
         "- 8.2.1 rollout: logout/login-loop cases doubled. Breach risk on Portal P2s.\n- PORT-4821 priority raised to High.\n- Billing: BILL-2051 lock timeouts continue; workaround in batch runbook."),
        ("Support-Engineering sync 2026-11-25", d(2026, 11, 25), False,
         "- PORT-4821 in review, target 8.2.3 (15 Dec). Not firm.\n- New open logout cases at Brightwater, Kestrel, Orchid, Meridian.\n- Reporting: REP-1188 fix in testing."),
        ("CAB minutes 2026-10-14", d(2026, 10, 14), False, "- Approved: Billing 5.4.2 rollout to remaining tenants.\n- Deferred: ingress body size change (PORT-4410) to 8.3.0 window."),
        ("Post-incident review: billing batch credential rotation", d(2026, 12, 1), True,
         "- Incident SEC-207. Rotation of svc-billing-batch secret not picked up by scheduler.\n- Impact: nightly invoice runs failed for several tenants incl. Vantage Telecom (CS0013001).\n- Contact for Vantage: Brandon Hughes (brandon.hughes@example.com, +1 214 555 0110).\n- Actions: scheduler to resolve latest secret version; customer comms via account managers only."),
        ("QBR Halcyon Health 2026-Q3", d(2026, 10, 6), False,
         "- Attendees: Hannah Whitfield (Halcyon), Carol Jensen, account manager.\n- Concerns: logouts on ward PCs since 8.2; asked for fix date.\n- Halcyon IdP: Microsoft Entra ID."),
        ("QBR Kestrel Bank 2026-Q3", d(2026, 10, 9), False, "- Attendees: Fiona MacLeod (Kestrel).\n- Export performance on 3.5.0 raised; REP-1188 shared.\n- Renewal discussions in Q1."),
        ("QBR Meridian Energy 2026-Q3", d(2026, 10, 13), False, "- Attendees: Oliver Grant (Meridian).\n- Satisfied overall; asked for 8.2.3 timeline."),
        ("Support team weekly 2025-11-03", d(2025, 11, 3), False, "- Clock change: expect scheduled report cases (REP-1311). Use the timezone how-to.\n- Reminder: categories must use the standard list."),
        ("Support team weekly 2025-03-17", d(2025, 3, 17), False, "- Duplicate payment cases (BILL-1899) — route to Billing Support, P2 minimum.\n- New starter: Lena Novak."),
        ("Billing escalation call 2026-03-02", d(2026, 3, 2), False, "- Lock timeouts in nightly run after 5.4.0. BILL-2051.\n- Phone bridge: +44 20 7946 0999."),
        ("Security review 2024-09", d(2024, 9, 5), True, "- SEC-203: customer admin posted credentials in a case comment. Rotated, comment purged.\n- Reminder to support: never paste credentials."),
    ]
    for i, (title, created, restricted, body) in enumerate(meetings):
        cust = None
        if title.startswith("QBR"):
            cust = {"Halcyon": "CUST-001", "Kestrel": "CUST-003", "Meridian": "CUST-006"}[title.split()[1]]
        add(f"meeting-{i}", "customer-success" if cust else "engineering", "Meeting Notes", title, "meeting_notes",
            f"# {title}\n\n**Date:** {created.date().isoformat()}\n\n## Notes\n\n{body}\n\n## Next meeting\n\nSame time in two weeks.\n",
            created=created, modified=created + timedelta(days=1), customer=cust, restricted=restricted, ext="md")

    # ---------------- SOWs (restricted, per customer) ----------------
    sows = [("CUST-001", "SSO Integration Services", 48000), ("CUST-003", "Reporting Data Feed", 36500),
            ("CUST-005", "Billing Migration to 5.4", 72000), ("CUST-006", "Portal 8 Upgrade Assistance", 29000),
            ("CUST-002", "Custom Invoice Templates", 18500), ("CUST-004", "Dashboard Rollout", 22000)]
    for cust, scope_name, value in sows:
        add(f"sow-{cust}", "customer-success", "Contracts", f"SOW - {CUSTOMER_NAME[cust]} - {scope_name}", "sow",
            _sow(rng, cust, scope_name, value), created=d(2024, 1, 10) + timedelta(days=rng.randint(0, 800)),
            customer=cust, restricted=True, author="Jade Thompson")

    # ---------------- Customer documents ----------------
    idps = {"CUST-001": "Microsoft Entra ID", "CUST-002": "Okta", "CUST-003": "ADFS 2019 (on-premises)",
            "CUST-004": "Okta", "CUST-005": "Ping Identity", "CUST-006": "Microsoft Entra ID"}
    for cust in CUSTOMER_IDS:
        add(f"env-{cust}", "customer-success", "Customer Documents", f"{CUSTOMER_NAME[cust]} - Environment and Integration Record",
            "customer_doc", _env_record(rng, cust, idps[cust]), created=d(2024, 2, 1) + timedelta(days=rng.randint(0, 300)),
            modified=d(2026, 9, 1) + timedelta(days=rng.randint(0, 60)), customer=cust)
    for cust in ("CUST-001", "CUST-003", "CUST-006"):
        add(f"esc-{cust}", "customer-success", "Customer Documents", f"{CUSTOMER_NAME[cust]} - Escalation Contacts", "customer_doc",
            _escalation_contacts(cust), created=d(2025, 1, 15), customer=cust)

    # ---------------- Wiki ----------------
    sla_rows = "\n".join(f"| {p} | {h} hours ({h // 24} days) |" for p, h in SLA_HOURS.items())
    wiki = [
        ("SLA definitions", f"# SLA definitions\n\nResolution targets are measured in calendar hours from case opened to resolved.\n\n| Priority | Resolution target |\n|---|---|\n{sla_rows}\n\nA case is **breached** when it is resolved after its due time, or is still open past its due time.\n", False),
        ("Case category guidelines", "# Case category guidelines\n\nUse the standard categories: Authentication, Billing, Reporting, Notifications, Attachments, Integration.\n\nLegacy values still seen in ServiceNow: 'Login', 'log-in', 'Auth/SSO', 'Invoicing', 'Reports', 'report export'. Treat them as the standard category when reporting.\n", False),
        ("Glossary", "# Glossary\n\n- **IdP** — identity provider\n- **HAR** — browser network capture\n- **Idle timeout** — inactivity period after which a portal session ends\n- **Bill run** — nightly invoice batch\n- **ETL** — reporting data load\n", False),
        ("How to escalate to L3", "# How to escalate to L3\n\n1. Check runbooks and Jira for known defects.\n2. Collect version, tenant, timestamps, logs.\n3. Set assignment group to Engineering and add a work note with the summary.\n4. Reference the Jira key in a work note so links are traceable.\n", False),
        ("Version support matrix", "# Version support matrix\n\n| Product | Supported | End of support |\n|---|---|---|\n| Portal | 8.0-8.2 | 7.x ended 2025-12-31 |\n| Billing | 5.3-5.4 | 5.2 ends 2026-12-31 |\n| Reporting | 3.3-3.5 | 3.2 ended 2026-06-30 |\n", False),
        ("Jira workflow for support-raised defects", "# Jira workflow for support-raised defects\n\nOpen -> In Progress -> In Review -> Done (or Won't Fix). Fix version is set when the fix is merged; the release date in Jira is a plan, not a commitment, until the version is released.\n", False),
        ("Support on-call rota", "# Support on-call rota\n\n| Week | Primary | Phone |\n|---|---|---|\n| 48 | Dev Patel | +44 20 7946 0611 |\n| 49 | Maria Lopez | +44 20 7946 0612 |\n| 50 | Tom Fischer | +44 20 7946 0613 |\n\nPersonal numbers: do not share outside the support team.\n", True),
        ("Notification sender domains", "# Notification sender domains\n\nnotifications@portal.aurelion.example (SPF/DKIM signed). Customers should allowlist this sender.\n", False),
    ]
    for i, (title, body, restricted) in enumerate(wiki):
        add(f"wiki-{i}", "support-kb", "Wiki", title, "wiki", body, created=d(2024, 1, 5) + timedelta(days=rng.randint(0, 700)),
            restricted=restricted, ext="aspx")

    # ---------------- Assign ids: chronological, with the auth runbook fixed at DOC-0042 ----------------
    auth = next(x for x in docs if x["slug"] == AUTH_RUNBOOK_SLUG)
    others = sorted((x for x in docs if x is not auth), key=lambda x: (x["created_at"], x["slug"]))
    ordered = others[:41] + [auth] + others[41:]
    for i, doc in enumerate(ordered, 1):
        doc["id"] = f"DOC-{i:04d}"
    assert auth["id"] == AUTH_RUNBOOK_ID
    return ordered


# ---------------------------------------------------------------------------
# Body builders
# ---------------------------------------------------------------------------

def _generic_runbook(rng, title, product, scope, restricted) -> str:
    steps = {
        "Major Incident Communication Runbook": ["Open the incident bridge and name an incident manager.", "Post the first customer update within 30 minutes.", "Update every 60 minutes until resolved.", "Send the closure summary within 24 hours."],
        "Database Failover Runbook": ["Confirm primary is unavailable for more than 5 minutes.", "Promote the replica in the passive region.", "Update the connection secret and restart app pods.", "Verify writes; open a post-incident review."],
        "Tenant Provisioning Runbook": ["Create tenant in Admin Console with plan and region.", "Configure IdP metadata if SSO.", "Send welcome email to the customer admin.", "Record tenant id in the customer environment record."],
        "TLS Certificate Renewal Runbook": ["Check expiry dashboard 30 days ahead.", "Request certificate via internal PKI.", "Deploy to ingress in maintenance window.", "Verify chain with an external checker."],
        "Usage Import Failure Runbook": ["Check the import log for rejected rows.", "Fix file encoding / line endings and re-upload.", "Do not run imports during the invoice window.", "Notify finance if the import is late."],
    }[title]
    md = f"# {title}\n\n**Product:** {product}  \n**Applies to:** {scope}\n\n## 1. Purpose\n\nStandard procedure for: {title.replace(' Runbook', '').lower()}.\n\n"
    md += "## 2. Preconditions\n\n- Access to the admin console\n- Incident or case number recorded\n\n## 3. Procedure\n\n"
    md += "\n".join(f"3.{i}. {s}" for i, s in enumerate(steps, 1))
    md += "\n\n## 4. Verification\n\nConfirm the service is healthy and record the outcome in the case or incident.\n\n"
    md += "## 5. Rollback\n\nReverse the last step and escalate to the on-call engineer.\n\n"
    if restricted:
        md += "## 6. Credentials\n\nBreak-glass credentials are in the vault under ops/breakglass. Access is logged.\n\n"
    md += _history(7, [("2024-01-10", "Ivan Petrov", "Initial")])
    return md


def _howto(rng, title, product, scope) -> str:
    topic = title.replace("How to ", "")
    extra = ""
    if "large files" in title:
        extra = "\n## Limits\n\nThe documented attachment limit is 25 MB. Some tenants see failures above 10 MB because of a gateway limit (PORT-4410); split or compress files until 8.3.0.\n"
    if "Entra" in title:
        extra = "\n## Session settings\n\nWith Entra ID, keep the Portal idle timeout at or above the IdP session lifetime to avoid repeated prompts.\n"
    return (f"# {title}\n\n**Product:** {product} {scope}\n\nThis guide explains how to {topic}.\n\n## Before you start\n\n"
            "- You need tenant administrator rights.\n- Check the product version in Admin Console > About.\n\n## Steps\n\n"
            f"1. Open the admin console and go to the relevant settings page for {topic}.\n2. Review the current configuration and note it in the case.\n"
            "3. Apply the change and save.\n4. Test with a non-admin account.\n5. Tell the customer what changed.\n"
            f"{extra}\n## Troubleshooting\n\nIf the result is not as expected, check the audit log and contact Support.\n")


def _release_note(rng, product, v, rel, fixed, known, draft) -> str:
    md = f"# {product} {v} Release Notes{' (DRAFT)' if draft else ''}\n\n**Release date:** {rel.isoformat()}{' (planned, subject to change)' if draft else ''}\n\n"
    md += "## Highlights\n\n" + ("- Maintenance release with defect fixes.\n" if v.count(".") == 2 and not v.endswith(".0") else "- Feature release; see the solution designs for details.\n")
    md += "\n## Fixed issues\n\n"
    if fixed:
        md += "| Key | Summary |\n|---|---|\n" + "".join(f"| {i['key']} | {i['summary']} |\n" for i in sorted(fixed, key=lambda i: i["key"]))
    else:
        md += "No customer-facing defects in this release.\n"
    md += "\n## Known issues\n\n" + ("".join(f"- {k}: {t}\n" for k, t in known) if known else "None.\n")
    md += "\n## Upgrade notes\n\nBack up configuration before upgrading. Rolling upgrade supported from the previous minor version.\n"
    return md


def _design(rng, title, gist) -> str:
    return (f"# {title}\n\n## 1. Context\n\n{gist}\n\n## 2. Goals\n\n- Reliability\n- Operability\n- Backward compatibility\n\n"
            "## 3. Design\n\nComponents, data flow and failure modes are described below. Each component exposes health checks and metrics.\n\n"
            "### 3.1 Components\n\n- API layer: stateless, horizontally scaled behind the load balancer.\n"
            "- Worker layer: consumes jobs from the queue; retries with exponential backoff (max 5 attempts).\n"
            "- Storage: tenant-partitioned tables; configuration cached for 60 seconds.\n\n"
            "### 3.2 Configuration\n\nAll tunables are tenant-level settings exposed in the admin console, with safe defaults. "
            "Changing a setting is audited.\n\n### 3.3 Failure modes\n\n| Failure | Behaviour | Detection |\n|---|---|---|\n"
            "| Dependency timeout | Request fails fast with a retriable error | Error-rate alert |\n"
            "| Stale configuration | Old value used for up to 60s | Config version metric |\n"
            "| Credential problem | Job fails at start, no partial output | Auth failure alert |\n\n"
            "### 3.4 Observability\n\nStructured logs carry tenant id, request id and version. Dashboards per component; "
            "alerts route to the owning team's on-call rota.\n\n"
            "## 4. Risks and mitigations\n\n| Risk | Mitigation |\n|---|---|\n| Regression in edge cases | Feature flag and staged rollout |\n| Performance under load | Load test before release |\n\n"
            "## 5. Rollout\n\nStaged by tenant ring (internal, early adopters, all).\n\n## 6. Decision log\n\n- Approved by architecture board.\n")


def _sow(rng, cust, scope_name, value) -> str:
    c = CONTACTS[cust][0]
    return (f"# Statement of Work - {CUSTOMER_NAME[cust]}\n\n**Scope:** {scope_name}\n\n**Customer contact:** {c[0]} ({contact_email(c[0])}, {c[1]})\n\n"
            f"## Commercials\n\nFixed fee: GBP {value:,}. Payment 50% on signature, 50% on acceptance.\n\n## Deliverables\n\n1. Discovery workshop\n2. Configuration\n3. Testing support\n4. Handover\n\n"
            "## Assumptions\n\nCustomer provides test accounts and IdP access.\n\n## Signatures\n\nSigned by both parties.\n")


def _env_record(rng, cust, idp) -> str:
    c = CONTACTS[cust]
    return (f"# {CUSTOMER_NAME[cust]} - Environment and Integration Record\n\n| Item | Value |\n|---|---|\n| Customer | {CUSTOMER_NAME[cust]} ({cust}) |\n"
            f"| Identity provider | {idp} |\n| Portal tenant | {cust.lower()}-prod |\n| Billing region | {'EU' if cust in ('CUST-001', 'CUST-003', 'CUST-006') else 'US' if cust in ('CUST-002', 'CUST-005') else 'APAC'} |\n"
            f"| Primary admin | {c[0][0]} ({contact_email(c[0][0])}) |\n| Secondary admin | {c[1][0]} ({contact_email(c[1][0])}) |\n\n"
            "## Integrations\n\n- SSO via " + idp + "\n- Usage feed (SFTP, nightly)\n- Reporting data feed to customer warehouse\n\n## Notes\n\nKeep this record updated after every change.\n")


def _escalation_contacts(cust) -> str:
    rows = "".join(f"| {n} | {contact_email(n)} | {p} |\n" for n, p in CONTACTS[cust])
    return f"# {CUSTOMER_NAME[cust]} - Escalation Contacts\n\n| Name | Email | Phone |\n|---|---|---|\n{rows}\nUse in priority order for P1 incidents.\n"
