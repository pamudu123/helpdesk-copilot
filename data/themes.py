"""Recurring problem themes.

Each theme is written with deliberately varied wording (synonyms, different symptom descriptions,
different error codes) so keyword search misses many members while semantic search finds them.
Placeholders: {bug} (Jira key), {doc} (runbook id), {doctitle}, {version}, {n} (a count),
{minutes}, {time}.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Theme:
    key: str
    product: str
    category_area: str
    # (start, end, count) windows when theme cases are opened
    windows: list[tuple[date, date, int]]
    # versions customers report from (must be released before the case opens; filtered at runtime)
    versions: list[str]
    # [(bug key, active_from)] — the bug a case maps to is the latest one whose active_from <= opened
    bugs: list[tuple[str, date]]
    runbook: str | None           # document slug
    priorities: dict[str, int]
    shorts: list[str]
    symptoms: list[str]
    details: list[str]
    errors: list[str]
    impacts: list[str]
    notes: list[str]               # investigation work notes (no bug key)
    customer_comments: list[str]
    resolutions: list[tuple[str, str]]  # (resolution_code, notes)
    explicit_rate: float = 0.4
    breach_shift: float = 0.15
    anchor: str | None = None


# ---------------------------------------------------------------------------
# Session expiry (Portal 8.2.x) — built mostly by hand in generate.py around CS0012345.
# Two vocabularies: the general one (may say "session", "sign in") and a CLEAN one used for the
# six planted resolved cases, which share no lexeme with CS0012345's short description
# (user, sign, back, session, expiri, cannot).
# ---------------------------------------------------------------------------

SE_SHORTS = [
    "Session timed out and staff now get access denied",
    "Users forced to sign in again every few minutes, then rejected",
    "Token refresh error after inactivity (AUTH-4012)",
    "Frequent forced logouts on Portal 8.2 since upgrade",
    "Cannot log back in once the session expires",
    "Idle timeout throws people to login page; re-login fails",
    "Portal session drops and login loop follows",
    "HTTP 401 invalid_grant when returning to Portal from idle",
    "Session expiry kicks out agents mid-shift",
]
SE_SYMPTOMS = [
    "Our users are signed out of the portal after a short idle period and the login page then refuses their credentials.",
    "After roughly 15 minutes of inactivity the session ends and signing in again fails with an error.",
    "People are bounced to the login screen and stuck in a loop: enter password, page reloads, back to login.",
    "Staff who leave the portal open get logged out, and re-authenticating does not work until they clear cookies.",
    "When the session expires, the refresh call fails and the user is left on a blank page with an error toast.",
]
SE_ERRORS = [
    "Browser dev tools show POST /oauth/token returning 401 with error=invalid_grant.",
    "Error shown: AUTH-4012 'Unable to renew your session'.",
    "The network trace shows the refresh token being rejected ('refresh token is no longer valid').",
    "Console log: TokenRefreshError: 401 Unauthorized.",
    "We see 'invalid_grant: token inactive' in the HAR file.",
]
SE_DETAILS = [
    "Started right after we moved to {version}.",
    "Private/incognito windows work, normal browser profiles do not.",
    "Happens on Chrome and Edge alike.",
    "Clearing cookies is the only way to get in again.",
    "Our IdP admin confirms nothing changed on their side.",
]
SE_IMPACTS = [
    "Around {n} people are affected each shift.",
    "This is disrupting our call centre; {n} agents affected.",
    "Business impact is high: front-desk staff cannot work.",
    "{n} users reported it this morning alone.",
]
SE_NOTES = [
    "Reproduced on customer's tenant: idle 15 min, refresh call returns 401 invalid_grant. Token TTLs look standard.",
    "Checked tenant auth config (access token 15 min, refresh 8h, idle timeout 15 min). Nothing unusual.",
    "HAR reviewed: refresh token rejected immediately after idle timeout even though refresh TTL not reached.",
    "Asked customer for HAR file and the IdP they use. Possibly related to the 8.2 sliding refresh change.",
    "Behaviour matches other Portal 8.2 tenants this month. Suspect regression in token refresh.",
]
SE_COMMENTS = [
    "Is there any update? Staff are still being thrown out several times a day.",
    "HAR file attached as requested. Please treat it as confidential.",
    "We can do a screen share tomorrow morning if that helps.",
    "Users are getting frustrated, please escalate.",
]
SE_RESOLUTIONS = [
    ("Solved (Workaround)", "Applied workaround from Authentication Runbook v3 section 4: idle timeout extended from 15 to 60 minutes and sliding refresh enabled. Customer confirmed stable."),
    ("Solved (Workaround)", "Extended idle timeout per runbook section 4; issue no longer reported. Permanent fix expected in 8.2.3."),
    ("Solved (Workaround)", "Workaround in place (longer idle timeout). Customer accepted until the patched release is available."),
]

# Clean vocabulary for the six planted resolved cases (verified against the DB stemmer in tests).
SE_CLEAN_SHORTS = [
    "Portal kicks staff to the login screen following an idle period, login loop",
    "Re-authentication fails with 401 following inactivity timeout",
    "Agents bounced to the login page at lunch, password no longer accepted",
    "Logged off once idle for 15 minutes, login rejected (invalid_grant)",
    "Portal access lost when away from desk; credentials refused on return",
    "Forced logout on 8.2 when idle, login page loops",
]
SE_CLEAN_SYMPTOMS = [
    "Several of our staff are thrown to the login page once they have been idle for roughly fifteen minutes.",
    "Anyone who leaves the portal untouched for a while is logged off, and the login form then refuses correct credentials.",
    "Idle agents land on the login screen; entering the password just reloads the same screen.",
    "Following a short period of inactivity, the portal shows the login page and will not accept a valid password.",
    "Staff returning from a break find the portal logged off; logging in again fails repeatedly.",
    "Our team is logged off when idle and gets stuck in a login loop.",
]
SE_CLEAN_ERRORS = [
    "Browser console shows POST /oauth/token -> 401 invalid_grant.",
    "Error banner: AUTH-4012 'Unable to renew credentials'.",
    "The HAR file shows the refresh token rejected by the token endpoint.",
    "Console: TokenRefreshError 401 Unauthorized.",
]
SE_CLEAN_DETAILS = [
    "Clearing cookies or using a private window lets them log in again.",
    "Started following the upgrade to {version}.",
    "Same behaviour on Chrome, Edge and Firefox.",
    "Our identity provider team sees successful logins on their side.",
]
SE_CLEAN_IMPACTS = [
    "Affects about {n} people on the night shift.",
    "Roughly {n} agents hit this daily.",
    "Our front desk is losing time every hour because of it.",
]
SE_CLEAN_RES_WORKAROUND = [
    "Applied the temporary workaround from Authentication Runbook v3 section 4: idle timeout raised from 15 to 60 minutes and sliding refresh enabled. Customer confirmed no further logouts over 3 days.",
    "Runbook v3 section 4 workaround applied (idle timeout 60 min, sliding refresh on). Problem no longer reproducible; customer agreed to close.",
    "Raised idle timeout to 45 minutes and enabled sliding refresh as per Authentication Runbook v3 section 4. Customer reports stable since the change.",
    "Followed Authentication Runbook v3 section 4 (temporary workaround). Idle timeout now 60 minutes; customer happy to close pending the permanent fix in 8.2.3.",
    "Workaround from runbook section 4 applied by customer admin during their change window; no recurrence in a week.",
]
SE_CLEAN_RES_UPGRADE = "Customer moved to patched build 8.2.2-hf1 provided by Engineering (contains the token refresh fix); problem no longer reproducible."


THEMES: list[Theme] = [
    Theme(
        key="sso-clock-skew", product="Portal", category_area="sso",
        windows=[(date(2024, 6, 3), date(2025, 2, 25), 14)],
        versions=["7.4.1", "7.5.0", "7.5.1", "7.6.0"],
        bugs=[("PORT-3310", date(2024, 1, 1))], runbook="sso-saml-runbook",
        priorities={"P1": 1, "P2": 5, "P3": 4},
        shorts=[
            "SAML login fails intermittently with 'assertion not yet valid'",
            "SSO rejects logins for some staff in the morning",
            "Single sign-on error NotBefore condition failed",
            "Federated login broken for part of the workforce",
            "IdP-initiated logins bounce with error SAML-022",
            "Clock skew error when signing in through ADFS",
            "SSO works on retry only, first attempt always fails",
            "Login via corporate identity provider returns 'Response expired'",
            "Staff cannot use SSO from the Leeds office",
            "SAML response rejected - timestamp outside allowed window",
        ],
        symptoms=[
            "Logins through our identity provider fail for a subset of users with an assertion validity error.",
            "The first SSO attempt of the day fails, a second attempt a minute later works.",
            "Users coming from one office get an error page after authenticating at the IdP.",
            "SAML logins fail intermittently; local accounts are fine.",
        ],
        details=[
            "Our IdP is ADFS 2019 on-premises.",
            "We use Okta as IdP; other apps are not affected.",
            "Seems worse right after 8am when everyone logs in.",
            "The servers in that office may have clock drift, our infra team is checking.",
            "We recently migrated the IdP to a new server.",
        ],
        errors=[
            "Error code SAML-022: Assertion NotBefore condition not met.",
            "Message: 'The SAML response is not yet valid'.",
            "Log entry: Conditions/NotOnOrAfter in the past (skew 94s).",
            "Portal shows 'Federation error - response expired'.",
        ],
        impacts=["About {n} staff cannot log in at shift start.", "{n} users affected.", "Executive team affected."],
        notes=[
            "Compared IdP assertion timestamps with server time: 70-120s skew. Portal allows only 30s tolerance.",
            "Asked customer to confirm NTP config on ADFS hosts.",
            "Reproduced with an assertion issued 60s in the future: rejected by Portal.",
            "Allowed clock skew is hardcoded in 7.5.x; engineering aware.",
        ],
        customer_comments=[
            "Our infra team synced NTP but it still happens occasionally.",
            "Can you increase the tolerance on your side?",
            "Thanks, the workaround helped, keeping the case open for a few days.",
        ],
        resolutions=[
            ("Solved (Workaround)", "Customer fixed NTP drift on IdP hosts per SSO/SAML runbook; logins stable."),
            ("Solved (Permanently)", "Upgraded to 7.6.0 which makes clock skew tolerance configurable (set to 180s)."),
            ("Solved (Workaround)", "Configured allowed skew via support flag; permanent setting available from 7.6.0."),
        ],
        explicit_rate=0.35,
    ),
    Theme(
        key="password-reset-email", product="Portal", category_area="email",
        windows=[(date(2025, 1, 13), date(2025, 7, 25), 12)],
        versions=["7.6.0", "8.0.0"],
        bugs=[("PORT-3902", date(2024, 12, 1))], runbook="email-delivery-runbook",
        priorities={"P2": 3, "P3": 6, "P4": 2},
        shorts=[
            "Password reset emails not arriving",
            "Forgot-password link never received",
            "Reset link says expired immediately",
            "Users not getting the account recovery mail",
            "Reset password mail lands hours late",
            "Password recovery token invalid on first click",
            "No email when clicking 'Forgot password'",
            "Credential reset message missing for Outlook users",
            "Reset emails blocked - SPF failure",
        ],
        symptoms=[
            "Users request a password reset but the email never shows up, not even in junk.",
            "The reset email arrives but the link reports that it has expired.",
            "Reset mails are delayed by two to six hours.",
            "Only users on our Microsoft 365 tenant are missing the reset email.",
        ],
        details=[
            "Our mail gateway is Mimecast.",
            "Link is opened by Outlook safe-links scanning before the user clicks it.",
            "Started after the {version} upgrade.",
            "Gmail addresses receive it fine.",
        ],
        errors=[
            "Message trace shows 'SPF softfail' for notifications sender.",
            "Page says: 'This link has expired (TOKEN_USED)'.",
            "Bounce: 550 5.7.1 message rejected by policy.",
        ],
        impacts=["{n} users locked out.", "Helpdesk is resetting passwords manually.", "New starters cannot activate accounts."],
        notes=[
            "Mail logs show the message delivered to customer MX; likely scanner consuming one-time link.",
            "Safe-links pre-fetch consumes the single-use token. Known pattern on 7.6/8.0.",
            "Checked SPF/DKIM for notifications domain - DKIM key rotated last week.",
            "Asked customer to allowlist notifications sender in gateway.",
        ],
        customer_comments=[
            "Allowlisted the sender, will monitor.",
            "Still seeing it for some users.",
            "Can you resend the activation emails for the new starters?",
        ],
        resolutions=[
            ("Solved (Workaround)", "Customer excluded portal links from safe-links rewriting per email delivery runbook."),
            ("Solved (Permanently)", "Upgraded to 8.0.1: reset tokens now survive link scanners (GET no longer consumes token)."),
            ("Solved (Workaround)", "Sender allowlisted at mail gateway; delivery confirmed."),
        ],
    ),
    Theme(
        key="attachment-upload", product="Portal", category_area="attachments",
        windows=[(date(2025, 10, 6), date(2026, 11, 24), 10)],
        versions=["8.1.0", "8.1.1", "8.2.0", "8.2.1", "8.2.2"],
        bugs=[("PORT-4410", date(2025, 9, 1))], runbook=None,
        priorities={"P3": 6, "P4": 3},
        shorts=[
            "Attachments over 10 MB fail to upload",
            "Upload spinner never finishes for large PDFs",
            "Error 413 when attaching scanned documents",
            "Cannot add files bigger than a few megabytes",
            "Document upload aborts at 99%",
            "Large file attach gives 'Request entity too large'",
            "Evidence files rejected by portal",
            "Attaching CAD drawings fails",
        ],
        symptoms=[
            "Uploading larger files to a ticket fails, small files are fine.",
            "The upload progress bar reaches the end and then shows a generic error.",
            "Scanned PDFs (15-30 MB) cannot be attached.",
        ],
        details=[
            "The documented limit is 25 MB.",
            "Behind our corporate proxy only.",
            "Happens on {version}.",
        ],
        errors=["HTTP 413 Request Entity Too Large.", "Console: upload chunk failed (status 413).", "Error UPL-007."],
        impacts=["Field teams have to email documents instead.", "{n} users affected."],
        notes=[
            "Ingress body size limit is 10 MB while app limit says 25 MB. Mismatch.",
            "Reproduced with a 12 MB PDF: rejected at the gateway, not the app.",
            "Customer can split files as a workaround.",
        ],
        customer_comments=["Is a fix planned?", "Splitting files is not practical for drawings."],
        resolutions=[
            ("Solved (Workaround)", "Advised compressing/splitting files below 10 MB until gateway limit is raised."),
            ("Known Error", "Known defect; customer informed. Closing as known error, fix planned for 8.3.0."),
        ],
        explicit_rate=0.5,
    ),
    Theme(
        key="invoice-run-failure", product="Billing", category_area="invoice",
        windows=[(date(2026, 2, 16), date(2026, 11, 27), 18)],
        versions=["5.4.0", "5.4.1", "5.4.2"],
        bugs=[("BILL-2051", date(2026, 2, 1))], runbook="billing-batch-runbook",
        priorities={"P1": 3, "P2": 6, "P3": 3},
        shorts=[
            "Nightly invoice run failed",
            "Invoices not generated overnight",
            "Billing batch aborted with lock timeout",
            "Monthly bill run stopped half way",
            "No invoices produced for large accounts",
            "Scheduled invoicing job errors at 02:00",
            "Invoice generation job stuck in RUNNING",
            "Bill run incomplete - customers missing invoices",
            "Overnight billing cycle crashed (ORA-00060 style deadlock)",
            "Invoicing batch took 9 hours and was killed",
        ],
        symptoms=[
            "The overnight invoice job failed and no invoices were created for most accounts.",
            "The batch runs for hours then aborts; only small accounts get invoices.",
            "This morning the invoice run status shows FAILED at step 4 (line aggregation).",
            "Our month-end bill run did not complete.",
        ],
        details=[
            "We have several accounts with more than 50,000 usage lines.",
            "Re-running manually during the day completes.",
            "Started after upgrading to {version}.",
            "Job log attached.",
        ],
        errors=[
            "Job log: 'could not obtain lock on row in relation invoice_line' (lock timeout).",
            "Error BIL-5003 batch step aggregation exceeded max runtime.",
            "Deadlock detected while updating invoice_header.",
        ],
        impacts=["Invoices to {n} accounts delayed.", "Cash collection delayed, finance escalating.", "Month-end close at risk."],
        notes=[
            "Batch log shows lock wait timeouts on invoice_line for accounts with >50k lines.",
            "Re-ran batch with reduced parallelism (4 threads): completed in 3h.",
            "Database shows concurrent usage import overlapping with invoice window.",
            "Moved usage import to 22:00 to avoid overlap.",
        ],
        customer_comments=[
            "Finance needs invoices out today, please prioritise.",
            "Manual re-run completed, thanks. Need a permanent fix.",
            "Failed again last night.",
        ],
        resolutions=[
            ("Solved (Workaround)", "Reduced batch parallelism and moved usage import window per Billing Batch Job Recovery runbook."),
            ("Solved (Permanently)", "Upgraded to 5.4.2 which batches invoice line locking; nightly run stable."),
            ("Solved (Workaround)", "Manual re-run of failed accounts, then parallelism set to 4."),
        ],
        breach_shift=0.3,
        anchor="CS0013001",
    ),
    Theme(
        key="tax-rounding", product="Billing", category_area="tax",
        windows=[(date(2024, 3, 4), date(2024, 12, 13), 12)],
        versions=["5.0.0", "5.1.0", "5.1.1", "5.2.0"],
        bugs=[("BILL-1642", date(2024, 2, 1))], runbook="tax-rounding-howto",
        priorities={"P2": 3, "P3": 6, "P4": 3},
        shorts=[
            "VAT total off by one cent on invoices",
            "Tax amount differs from our ERP by small amounts",
            "Rounding discrepancy in invoice tax lines",
            "Invoice total does not equal sum of lines",
            "Penny differences on VAT summary",
            "GST calculation slightly wrong for multi-line invoices",
            "Auditors flagged tax rounding mismatch",
            "Line-level vs invoice-level tax rounding inconsistent",
        ],
        symptoms=[
            "Invoice tax totals are off by 0.01 compared with the sum of line taxes.",
            "Our ERP reconciliation fails because tax amounts differ by a few cents.",
            "Multi-line invoices show a different VAT total from what we calculate.",
        ],
        details=["Mostly on invoices with more than 20 lines.", "We use 20% standard rate.", "Seen since {version}."],
        errors=["Reconciliation report: 312 invoices with delta 0.01-0.03.", "Tax summary 1,204.57 vs lines 1,204.58."],
        impacts=["Finance team has to correct manually.", "Audit finding raised."],
        notes=[
            "Billing rounds per line (half-up) while customer ERP rounds per invoice (half-even).",
            "Tenant tax rounding mode is LINE; customer expects INVOICE.",
            "Engineering confirms banker's rounding not supported before 5.2.",
        ],
        customer_comments=["Can we change the rounding mode ourselves?", "Need credit notes for affected invoices."],
        resolutions=[
            ("Solved (Workaround)", "Changed tax rounding mode to invoice level per how-to guide; future invoices match."),
            ("Solved (Permanently)", "Upgraded to 5.2.0 which supports half-even rounding at invoice level."),
        ],
    ),
    Theme(
        key="duplicate-charge", product="Billing", category_area="payments",
        windows=[(date(2025, 3, 3), date(2025, 10, 10), 11)],
        versions=["5.2.0", "5.3.0", "5.3.1"],
        bugs=[("BILL-1899", date(2025, 2, 15))], runbook=None,
        priorities={"P1": 2, "P2": 6, "P3": 3},
        shorts=[
            "Customers charged twice for the same invoice",
            "Duplicate card payments captured",
            "Double debit after payment page timeout",
            "Payment taken two times on retry",
            "Gateway shows two captures for one order",
            "End customers complaining about double charges",
            "Refund needed - payment processed twice",
        ],
        symptoms=[
            "Some end customers were charged twice when the payment page timed out and they retried.",
            "We see two successful captures in the gateway for a single invoice.",
            "Double charges appeared after the payment provider had a slow day.",
        ],
        details=["Gateway is Stripe.", "Gateway is Adyen.", "Happens when the confirmation page takes > 30s."],
        errors=["Gateway log: two capture requests 31s apart, different idempotency keys.", "Payment status DUPLICATE_SUSPECTED."],
        impacts=["{n} end customers affected, refunds required.", "Complaints on social media."],
        notes=[
            "Retry after client timeout generates a new idempotency key - gateway treats as new payment.",
            "Listed affected transactions for refund (sent to customer securely).",
        ],
        customer_comments=["Please send us the list of affected payments.", "Refunds completed on our side."],
        resolutions=[
            ("Solved (Workaround)", "Refunded duplicates; increased gateway timeout to 60s."),
            ("Solved (Permanently)", "Upgraded to 5.3.1: idempotency key reused across client retries."),
        ],
        breach_shift=0.25,
    ),
    Theme(
        key="report-export-timeout", product="Reporting", category_area="export",
        windows=[(date(2024, 9, 9), date(2025, 6, 20), 12), (date(2026, 9, 10), date(2026, 11, 26), 8)],
        versions=["3.1.0", "3.2.0", "3.2.1", "3.3.0", "3.5.0"],
        bugs=[("REP-905", date(2024, 8, 1)), ("REP-1188", date(2026, 9, 1))], runbook="export-runbook",
        priorities={"P2": 4, "P3": 6, "P4": 2},
        shorts=[
            "Large report export times out",
            "PDF export of annual report never completes",
            "CSV download fails with 504",
            "Export button spins forever on big date ranges",
            "Gateway timeout exporting transaction report",
            "Cannot download yearly figures as Excel",
            "Report generation aborted after 5 minutes",
            "XLSX export returns empty file for large data",
            "Export job errors: query exceeded time limit",
        ],
        symptoms=[
            "Exporting a report with a full year of data times out.",
            "Downloads of big reports fail with a gateway timeout.",
            "PDF exports above ~200 pages never finish.",
            "The export produces a 0-byte file when the date range is large.",
        ],
        details=["Smaller ranges (one month) work.", "Started after moving to {version}.", "Scheduled exports also fail."],
        errors=["HTTP 504 Gateway Timeout.", "Error REP-EXP-408: export exceeded 300s.", "statement timeout in export worker."],
        impacts=["Board pack due Friday.", "Regulatory report blocked.", "{n} analysts affected."],
        notes=[
            "Export worker runs synchronously; requests over 300s are cut by the load balancer.",
            "Suggested async export (email link) as workaround.",
            "Query plan shows full scan on fact table for large ranges.",
        ],
        customer_comments=["Async export works but takes 40 minutes.", "We need this for the board pack."],
        resolutions=[
            ("Solved (Workaround)", "Customer switched to asynchronous export as per export performance runbook."),
            ("Solved (Permanently)", "Fixed by upgrade (streaming export worker)."),
            ("Solved (Workaround)", "Split export into quarterly ranges."),
        ],
        breach_shift=0.2,
    ),
    Theme(
        key="dashboard-stale-data", product="Reporting", category_area="dashboard",
        windows=[(date(2025, 6, 16), date(2026, 3, 27), 13)],
        versions=["3.3.0", "3.4.0", "3.4.1"],
        bugs=[("REP-1120", date(2025, 6, 1))], runbook="reporting-cache-runbook",
        priorities={"P2": 3, "P3": 7, "P4": 2},
        shorts=[
            "Dashboards showing yesterday's numbers",
            "Data on dashboard not refreshing",
            "KPI tiles stuck on old values",
            "Charts out of date despite new data loaded",
            "Dashboard cache not invalidated after nightly load",
            "Figures differ between dashboard and export",
            "Real-time widget lagging by 24h",
            "Stale metrics on executive overview",
        ],
        symptoms=[
            "Dashboards still show the previous day's figures even though the data load finished.",
            "Exports show current numbers but the dashboard tiles are old.",
            "KPI widgets only update after we manually clear the cache.",
        ],
        details=["Data load completes at 04:30.", "Since {version}.", "Only dashboards shared to groups."],
        errors=["Last refreshed timestamp shows 23h ago.", "Cache key unchanged after ETL completion event."],
        impacts=["Management making decisions on stale figures.", "{n} dashboards affected."],
        notes=[
            "ETL completion event not received by cache service; TTL fallback 24h.",
            "Manual cache flush resolves until next day.",
            "Group-shared dashboards use a separate cache namespace that is not invalidated.",
        ],
        customer_comments=["Flushing every morning is not sustainable.", "Thanks, refreshed now."],
        resolutions=[
            ("Solved (Workaround)", "Scheduled cache flush after ETL per reporting cache runbook."),
            ("Solved (Permanently)", "Upgraded to 3.4.1; cache invalidated on ETL completion."),
        ],
    ),
    Theme(
        key="scheduled-report-dst", product="Reporting", category_area="schedule",
        windows=[(date(2024, 10, 28), date(2024, 11, 15), 3), (date(2025, 3, 10), date(2025, 4, 4), 3),
                 (date(2025, 10, 27), date(2025, 11, 18), 4), (date(2026, 3, 9), date(2026, 4, 3), 3),
                 (date(2026, 10, 26), date(2026, 11, 20), 3)],
        versions=["3.2.0", "3.2.1", "3.3.0", "3.4.0", "3.4.1", "3.5.0"],
        bugs=[("REP-1311", date(2024, 10, 1))], runbook="scheduled-reports-howto",
        priorities={"P3": 6, "P4": 4},
        shorts=[
            "Scheduled reports arriving an hour late",
            "Morning report emails come at 9 instead of 8",
            "Report subscriptions shifted after clock change",
            "Daily digest delivered at wrong time",
            "Schedules off by one hour since the weekend",
            "Timezone problem with report scheduler",
            "Weekly KPI mail sent early",
        ],
        symptoms=[
            "Since the clocks changed, all scheduled report emails arrive an hour off.",
            "Subscriptions fire at the wrong local time after daylight saving ended.",
            "Our 07:00 report now arrives at 06:00.",
        ],
        details=["Schedules were created in local time.", "Server-side schedules are stored in UTC.", "Version {version}."],
        errors=["Schedule shows next run 07:00 UTC instead of 07:00 Europe/London.", "No error, just wrong time."],
        impacts=["Shift managers get figures too late.", "Minor annoyance."],
        notes=[
            "Scheduler stores UTC offset at creation time rather than the IANA timezone.",
            "Workaround: re-save schedules after the clock change or use explicit timezone field.",
        ],
        customer_comments=["Re-saved all 40 schedules, painful.", "Will this happen again in spring?"],
        resolutions=[
            ("Solved (Workaround)", "Re-saved schedules with explicit timezone per scheduled reports how-to."),
            ("Solved (Workaround)", "Adjusted schedule times manually; customer aware it recurs at DST."),
        ],
        breach_shift=0.0,
    ),
]

THEME_BY_KEY = {t.key: t for t in THEMES}
