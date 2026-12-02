"""Fixed vocabulary: customers, people, products, versions, SLA targets and the demo users.

Everything here is constant. Randomness lives in generate.py and always uses seeded RNGs.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

UTC = timezone.utc

SEED = 20261202

PERIOD_START = datetime(2023, 12, 1, tzinfo=UTC)
PERIOD_END = datetime(2026, 11, 30, 23, 59, tzinfo=UTC)
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)          # "now" for the demo
ACTIVITY_CUTOFF = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)  # last journal activity allowed

# Resolution SLA targets in calendar hours (documented in the "SLA definitions" wiki page).
SLA_HOURS = {"P1": 24, "P2": 72, "P3": 120, "P4": 240}

# ---------------------------------------------------------------------------
# Customers (CONTRACTS §10)
# ---------------------------------------------------------------------------

CUSTOMERS = [
    # id, name, tier, region, contact domain slug, phone style
    ("CUST-001", "Halcyon Health", "Gold", "EMEA"),
    ("CUST-002", "Brightwater Logistics", "Silver", "North America"),
    ("CUST-003", "Kestrel Bank", "Gold", "EMEA"),
    ("CUST-004", "Orchid Retail", "Bronze", "APAC"),
    ("CUST-005", "Vantage Telecom", "Silver", "North America"),
    ("CUST-006", "Meridian Energy", "Gold", "EMEA"),
]
CUSTOMER_IDS = [c[0] for c in CUSTOMERS]
CUSTOMER_NAME = {c[0]: c[1] for c in CUSTOMERS}
CUSTOMER_REGION = {c[0]: c[3] for c in CUSTOMERS}
# Relative case volume per customer.
CUSTOMER_WEIGHT = {"CUST-001": 22, "CUST-002": 17, "CUST-003": 20, "CUST-004": 12, "CUST-005": 15, "CUST-006": 14}

# Fake customer contacts (fictional people, @example.com addresses, fictional phone ranges).
CONTACTS = {
    "CUST-001": [("Hannah Whitfield", "+44 20 7946 0132"), ("Dr. Imran Qureshi", "+44 20 7946 0871"),
                 ("Lucy Barrow", "+44 161 496 0455"), ("Gareth Pryce", "+44 20 7946 0219")],
    "CUST-002": [("Megan Ostrowski", "+1 312 555 0147"), ("Daniel Reyes", "+1 312 555 0198"),
                 ("Tyler Brandt", "+1 773 555 0123"), ("Aisha Coleman", "+1 312 555 0164")],
    "CUST-003": [("Fiona MacLeod", "+44 131 496 0702"), ("Stefan Kowalski", "+44 20 7946 0555"),
                 ("Ruth Adeyemi", "+44 20 7946 0388"), ("Callum Reid", "+44 131 496 0911")],
    "CUST-004": [("Mei Lin Tan", "+61 2 5550 1182"), ("Arjun Mehta", "+61 3 5550 4471"),
                 ("Chloe Nguyen", "+61 2 5550 9023"), ("Liam O'Connor", "+61 7 5550 3318")],
    "CUST-005": [("Brandon Hughes", "+1 214 555 0110"), ("Natalie Kim", "+1 214 555 0186"),
                 ("Marcus Webb", "+1 469 555 0131"), ("Priscilla Ortiz", "+1 214 555 0172")],
    "CUST-006": [("Oliver Grant", "+44 117 496 0623"), ("Sinead Byrne", "+44 117 496 0407"),
                 ("Tomasz Zielinski", "+44 20 7946 0944"), ("Elaine Hargreaves", "+44 117 496 0280")],
}


def contact_email(name: str) -> str:
    clean = name.replace("Dr. ", "").replace("'", "").lower()
    parts = clean.split()
    return f"{parts[0]}.{parts[-1]}@example.com"


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------

DEMO_USERS = [
    {
        "id": "11111111-1111-4111-8111-111111111111", "email": "alice@aurelion.example",
        "display_name": "Alice Martin", "title": "Support Engineer", "role": "support_engineer",
        "customers": ["CUST-001", "CUST-002", "CUST-003", "CUST-004", "CUST-005"],
        "tags": [], "groups": ["Portal Support"],
    },
    {
        "id": "22222222-2222-4222-8222-222222222222", "email": "bob@aurelion.example",
        "display_name": "Bob Okafor", "title": "L3 Engineer", "role": "l3_engineer",
        "customers": ["CUST-001", "CUST-002", "CUST-003", "CUST-004", "CUST-005", "CUST-006"],
        "tags": ["sn:restricted", "jira:SEC", "sp:restricted"], "groups": ["Engineering"],
    },
    {
        "id": "33333333-3333-4333-8333-333333333333", "email": "carol@aurelion.example",
        "display_name": "Carol Jensen", "title": "Team Lead", "role": "team_lead",
        "customers": ["CUST-001", "CUST-002", "CUST-003"],
        "tags": [], "groups": ["Portal Support", "Billing Support"],
    },
]

GROUPS = {"Portal": "Portal Support", "Billing": "Billing Support", "Reporting": "Reporting Support"}
ENGINEERING_GROUP = "Engineering"

SUPPORT_STAFF = {
    "Portal Support": ["Alice Martin", "Dev Patel", "Maria Lopez", "Sam O'Neill", "Carol Jensen"],
    "Billing Support": ["Tom Fischer", "Priya Raman", "Lena Novak", "Carol Jensen"],
    "Reporting Support": ["Yuki Tanaka", "Omar Haddad", "Marcus Hale"],
    "Engineering": ["Bob Okafor", "Ivan Petrov", "Grace Liu"],
}
ENGINEERS = {
    "PORT": ["Ivan Petrov", "Grace Liu", "Noah Brooks", "Elena Rossi"],
    "BILL": ["Kwame Mensah", "Sofia Duarte", "Raj Iyer"],
    "REP": ["Hannah Weiss", "Noah Brooks", "Raj Iyer", "Elena Rossi"],
    "SEC": ["Bob Okafor", "Hannah Weiss", "Kwame Mensah"],
}
PRODUCT_MANAGERS = ["Rachel Stone", "Victor Almeida", "Jade Thompson"]

# ---------------------------------------------------------------------------
# Products, Jira projects and versions
# ---------------------------------------------------------------------------

PRODUCT_PROJECT = {"Portal": "PORT", "Billing": "BILL", "Reporting": "REP"}
PROJECT_PRODUCT = {v: k for k, v in PRODUCT_PROJECT.items()}
PROJECTS = [
    ("PORT", "Customer Portal", False),
    ("BILL", "Billing Platform", False),
    ("REP", "Reporting & Analytics", False),
    ("SEC", "Security Response", True),
]
PRODUCT_WEIGHT = {"Portal": 45, "Billing": 30, "Reporting": 25}

# (name, release date, released?) — "released" is relative to NOW (2026-12-02).
VERSIONS = {
    "PORT": [
        ("7.4.0", date(2023, 10, 2)), ("7.4.1", date(2024, 1, 22)), ("7.5.0", date(2024, 5, 13)),
        ("7.5.1", date(2024, 8, 5)), ("7.6.0", date(2024, 11, 18)), ("8.0.0", date(2025, 3, 10)),
        ("8.0.1", date(2025, 5, 19)), ("8.1.0", date(2025, 9, 15)), ("8.1.1", date(2026, 1, 26)),
        ("8.2.0", date(2026, 6, 15)), ("8.2.1", date(2026, 8, 10)), ("8.2.2", date(2026, 10, 19)),
        ("8.2.3", date(2026, 12, 15)), ("8.3.0", date(2027, 3, 1)),
    ],
    "BILL": [
        ("5.0.0", date(2023, 11, 6)), ("5.1.0", date(2024, 4, 8)), ("5.1.1", date(2024, 7, 1)),
        ("5.2.0", date(2024, 10, 14)), ("5.3.0", date(2025, 4, 7)), ("5.3.1", date(2025, 8, 25)),
        ("5.4.0", date(2026, 2, 9)), ("5.4.1", date(2026, 6, 1)), ("5.4.2", date(2026, 10, 5)),
        ("5.5.0", date(2027, 1, 25)),
    ],
    "REP": [
        ("3.0.0", date(2023, 9, 11)), ("3.1.0", date(2024, 3, 4)), ("3.2.0", date(2024, 9, 9)),
        ("3.2.1", date(2024, 12, 2)), ("3.3.0", date(2025, 6, 2)), ("3.4.0", date(2025, 11, 17)),
        ("3.4.1", date(2026, 3, 16)), ("3.5.0", date(2026, 9, 7)), ("3.5.1", date(2026, 12, 7)),
    ],
}


def released(release: date) -> bool:
    return release <= NOW.date()


# Release-driven case spikes: (product, start, days, volume multiplier, extra breach log-mean)
SPIKES = [
    ("Portal", date(2026, 6, 15), 21, 2.5, 0.5),   # 8.2.0
    ("Portal", date(2026, 8, 10), 14, 4.0, 1.0),   # 8.2.1 — the August breach cluster
    ("Billing", date(2026, 2, 9), 21, 2.0, 0.35),   # 5.4.0
    ("Reporting", date(2026, 9, 7), 14, 1.6, 0.25),  # 3.5.0
]

# Messy category spellings per area (raw source values; the indexer normalises them).
CATEGORY_VARIANTS = {
    "auth": [("Login", "Session"), ("log-in", "timeout"), ("Authentication", "Session Management"),
             ("Auth/SSO", "Token"), ("Access", "Login issue"), ("authentication", "SSO")],
    "sso": [("Auth/SSO", "SAML"), ("SSO", "SAML"), ("Authentication", "Federation"), ("Login", "SSO"),
            ("log-in", "single sign on")],
    "email": [("Notifications", "Email"), ("notification", "e-mail"), ("Login", "Password reset"),
              ("Account", "Password Reset"), ("Email", "Delivery")],
    "attachments": [("Attachments", "Upload"), ("Documents", "Upload"), ("Portal UI", "File upload"),
                    ("attachment", "upload error")],
    "portal_general": [("Portal UI", "Navigation"), ("Portal", "General"), ("UI", "Display"),
                       ("Configuration", "Settings"), ("Access", "Permissions"), ("Account", "Profile"),
                       ("Integration", "API"), ("portal ui", "performance")],
    "invoice": [("Billing", "Invoice Run"), ("Invoicing", "Batch"), ("invoice", "nightly job"),
                ("Billing - Invoices", "Scheduled Jobs"), ("Batch Jobs", "Invoicing")],
    "tax": [("Billing", "Tax"), ("Tax", "Rounding"), ("Invoicing", "VAT"), ("billing", "tax calc")],
    "payments": [("Payments", "Card"), ("Billing", "Payments"), ("payment", "duplicate"),
                 ("Billing - Payments", "Gateway")],
    "billing_general": [("Billing", "General"), ("Invoicing", "Templates"), ("Billing - Invoices", "Adjustments"),
                        ("Pricing", "Plans"), ("Account", "Billing contact"), ("Integration", "API")],
    "export": [("Reports", "Export"), ("Reporting", "Export"), ("report export", "PDF"), ("Analytics", "Download"),
               ("Reporting", "Performance")],
    "dashboard": [("Dashboards", "Data refresh"), ("Reporting", "Dashboards"), ("Analytics", "Stale data"),
                  ("Reports", "Cache")],
    "schedule": [("Reports", "Scheduling"), ("Reporting", "Scheduler"), ("scheduled reports", "timing"),
                 ("Analytics", "Subscriptions")],
    "reporting_general": [("Reporting", "General"), ("Reports", "Data"), ("Analytics", "Charts"),
                          ("Dashboards", "Layout"), ("Access", "Permissions"), ("Integration", "Data feed")],
}
