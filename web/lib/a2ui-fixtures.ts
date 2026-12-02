// A2UI fixture surfaces (CS0012345 from TSD §4.3 and the SLA analytics from §4.4) used by the
// dev preview and tests. Shapes follow web/A2UI_NOTES.md.

type Op = Record<string, unknown>;

export const caseSurfaceOps: Op[] = [
  {
    version: "1.0",
    createSurface: {
      surfaceId: "fixture-case-CS0012345",
      components: [
        {
          id: "root",
          component: "Column",
          children: ["intro", "summary", "timeline", "eng1", "eng2", "doc", "similar", "hyp", "steps", "gaps", "follow"],
        },
      ],
    },
  },
  {
    version: "1.0",
    updateComponents: {
      surfaceId: "fixture-case-CS0012345",
      components: [
        { id: "intro", component: "Text", text: "Sign-in failures after session expiry match PORT-4821 [2]; the runbook workaround applies [3]." },
        {
          id: "summary",
          component: "CaseSummary",
          number: "CS0012345",
          priority: "P2",
          state: "In Progress",
          customer: "Halcyon Health",
          product: "Portal",
          version: "8.2.1",
          sla: "3h left",
          problem: "Users are signed out and cannot sign back in after session expiry.",
          cites: [1],
        },
        {
          id: "timeline",
          component: "Timeline",
          items: [
            { date: "2026-11-12", event: "Opened; 40 users affected", cites: [1] },
            { date: "2026-11-12", event: "Token configuration checked, no fault found", cites: [1] },
            { date: "2026-11-13", event: "Work note references PORT-4821", cites: [1, 2] },
          ],
        },
        {
          id: "eng1",
          component: "IssueCard",
          issue_key: "PORT-4821",
          title: "Refresh token rejected after idle timeout",
          status: "In Review",
          fix_version: "8.2.3",
          release_date: "2026-12-15",
          link: "verified",
          cites: [2],
        },
        {
          id: "eng2",
          component: "IssueCard",
          issue_key: "PORT-4790",
          title: "Idle timeout not honoured for SSO sessions",
          status: "Open",
          link: "inferred",
          link_id: 102,
          cites: [6],
        },
        {
          id: "doc",
          component: "DocumentCard",
          doc_id: "DOC-0042",
          title: "Authentication Runbook v3",
          applies_to: "Portal 8.x",
          note: "Section 4: temporary workaround — extend the idle timeout.",
          cites: [3],
        },
        {
          id: "similar",
          component: "SimilarCases",
          items: [
            { id: "CS0011902", summary: "Session drop when token refresh fails after inactivity", resolution: "Runbook workaround", redacted: false, similarity: 0.91, cites: [4] },
            { id: "CS0012011", summary: "Login loop after idle period", resolution: "Upgraded to patched build", redacted: false, similarity: 0.87, cites: [5] },
            { summary: "Users bounced to sign-in after a period of inactivity", resolution: "Extended idle timeout per runbook section 4", redacted: true, similarity: 0.84, cites: [] },
          ],
        },
        {
          id: "hyp",
          component: "Hypothesis",
          statement: "PORT-4821 (refresh token rejected after idle timeout) is the cause.",
          support: ["Same error and version 8.2.x [1]", "Explicit reference in a work note [1]"],
          against: ["The customer's identity provider differs from the one in the defect report"],
          cites: [1, 2],
        },
        {
          id: "steps",
          component: "NextSteps",
          items: [
            { action: "Apply the runbook workaround (extend idle timeout).", cites: [3] },
            { action: "Confirm the identity provider with the customer.", cites: [1] },
            { action: "Plan the upgrade once 8.2.3 ships (2026-12-15).", cites: [2] },
          ],
        },
        { id: "gaps", component: "Gaps", items: [] },
        {
          id: "follow",
          component: "FollowUp",
          items: [
            { label: "Draft L3 summary", message: "Draft the L3 escalation summary for CS0012345" },
            { label: "Other open cases", message: "Show other open cases with this error" },
            { label: "Fix date changed?", message: "Has PORT-4821's fix date changed?" },
          ],
        },
      ],
    },
  },
];

export const analyticsSurfaceOps: Op[] = [
  {
    version: "1.0",
    createSurface: {
      surfaceId: "fixture-sla-q3",
      components: [{ id: "root", component: "Column", children: ["head", "chart", "table", "basis", "gaps", "follow"] }],
    },
  },
  {
    version: "1.0",
    updateComponents: {
      surfaceId: "fixture-sla-q3",
      components: [
        { id: "head", component: "Title", text: "Q3 2026: 412 of 6,180 cases breached SLA (6.7%)" },
        {
          id: "chart",
          component: "Chart",
          chartType: "bar",
          xKey: "product",
          series: [
            { key: "cases", label: "Cases" },
            { key: "breached", label: "Breached" },
          ],
          data: [
            { product: "Portal", cases: 2950, breached: 236 },
            { product: "Billing", cases: 1870, breached: 112 },
            { product: "Reporting", cases: 1360, breached: 64 },
          ],
        },
        {
          id: "table",
          component: "Table",
          columns: ["Product", "Cases", "Breached", "Rate"],
          rows: [
            ["Portal", 2950, 236, "8.0%"],
            ["Billing", 1870, 112, "6.0%"],
            ["Reporting", 1360, 64, "4.7%"],
          ],
        },
        { id: "basis", component: "Text", size: "xs", text: "Exact counts from ServiceNow aggregation over cases you can see; 2026-07-01 to 2026-09-30 [1]." },
        { id: "gaps", component: "Gaps", items: ["SharePoint did not respond; runbook guidance was not checked."] },
        {
          id: "follow",
          component: "FollowUp",
          items: [
            { label: "What changed in August?", message: "What changed for Portal in August 2026?" },
            { label: "Breaches by group", message: "Show Q3 2026 SLA breaches by assignment group" },
          ],
        },
      ],
    },
  },
];
