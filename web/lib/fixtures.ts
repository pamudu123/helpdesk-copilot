import type { AgentState, Answer, Evidence } from "./types";

// Fixtures based on TSD §4.3 / §4.4 using the planted data in CONTRACTS.md §10.
// Used by tests and the /dev/preview page only.

export const fixtureEvidence: Evidence[] = [
  {
    n: 1,
    source: "servicenow",
    record_type: "case",
    id: "CS0012345",
    title: "Users signed out after session expiry",
    url: "/records/servicenow/CS0012345",
    updated_at: "2026-12-01T16:40:00Z",
    excerpt: "Users are signed out and cannot sign back in after session expiry. ~40 users affected.",
  },
  {
    n: 2,
    source: "jira",
    record_type: "issue",
    id: "PORT-4821",
    title: "Refresh token rejected after idle timeout",
    url: "/records/jira/PORT-4821",
    updated_at: "2026-11-28T10:00:00Z",
    link_status: "verified",
    link_id: 101,
  },
  {
    n: 3,
    source: "sharepoint",
    record_type: "document",
    id: "DOC-0042",
    title: "Authentication Runbook v3",
    url: "/records/sharepoint/DOC-0042",
    updated_at: "2026-10-02T08:00:00Z",
  },
  {
    n: 4,
    source: "servicenow",
    record_type: "case",
    id: "CS0011902",
    title: "Session drop when token refresh fails after inactivity",
    url: "/records/servicenow/CS0011902",
  },
  {
    n: 5,
    source: "servicenow",
    record_type: "case",
    id: "CS0012011",
    title: "Login loop after idle period",
    url: "/records/servicenow/CS0012011",
  },
  {
    n: 6,
    source: "jira",
    record_type: "issue",
    id: "PORT-4790",
    title: "Idle timeout not honoured for SSO sessions",
    url: "/records/jira/PORT-4790",
    link_status: "inferred",
    link_id: 102,
  },
];

export const fixtureState: AgentState = {
  use_history: true,
  sources_status: { servicenow: "ok", jira: "ok", sharepoint: "ok", history: "ok" },
  evidence: fixtureEvidence,
  progress: [
    { label: "Case read", status: "done" },
    { label: "Jira searched", status: "done" },
    { label: "Documents searched", status: "done" },
    { label: "Citations checked", status: "done" },
  ],
};

export const fixtureCaseAnswer: Answer = {
  kind: "case",
  title: "CS0012345 — sign-in fails after session expiry",
  summary: {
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
  timeline: [
    { date: "2026-11-12", event: "Opened; 40 users affected", cites: [1] },
    { date: "2026-11-12", event: "Token configuration checked, no fault found", cites: [1] },
    { date: "2026-11-13", event: "Work note references PORT-4821", cites: [1, 2] },
  ],
  engineering: [
    {
      key: "PORT-4821",
      title: "Refresh token rejected after idle timeout",
      status: "In Review",
      fix_version: "8.2.3",
      link: "verified",
      link_id: 101,
      cites: [2],
    },
    {
      key: "PORT-4790",
      title: "Idle timeout not honoured for SSO sessions",
      status: "Open",
      link: "inferred",
      link_id: 102,
      cites: [6],
    },
  ],
  knowledge: [
    {
      id: "DOC-0042",
      title: "Authentication Runbook v3",
      applies_to: "Portal 8.x",
      note: "Section 4: temporary workaround — extend the idle timeout.",
      cites: [3],
    },
  ],
  similar: [
    {
      id: "CS0011902",
      summary: "Session drop when token refresh fails after inactivity",
      resolution: "Applied runbook workaround (extended idle timeout)",
      redacted: false,
      similarity: 0.91,
      cites: [4],
    },
    {
      id: "CS0012011",
      summary: "Login loop after idle period",
      resolution: "Upgraded to patched build",
      redacted: false,
      similarity: 0.87,
      cites: [5],
    },
    {
      summary: "Users bounced to sign-in after a period of inactivity",
      resolution: "Extended idle timeout per runbook section 4",
      redacted: true,
      similarity: 0.84,
      cites: [],
    },
  ],
  hypotheses: [
    {
      statement: "PORT-4821 (refresh token rejected after idle timeout) is the cause.",
      support: ["Same error and version (8.2.x)", "Explicit reference in the case work note"],
      against: ["Customer identity provider differs from the one in the defect report"],
      cites: [1, 2],
    },
  ],
  next_steps: [
    { action: "Apply the runbook workaround (extend idle timeout).", cites: [3] },
    { action: "Confirm the identity provider with the customer.", cites: [1] },
    { action: "Plan the upgrade once 8.2.3 ships (release date 2026-12-15).", cites: [2] },
  ],
  table: {
    columns: ["Product", "Cases", "Breached", "Rate"],
    rows: [
      ["Portal", 2950, 236, "8.0%"],
      ["Billing", 1870, 112, "6.0%"],
      ["Reporting", 1360, 64, "4.7%"],
    ],
    note: "Exact counts from ServiceNow aggregation over cases you can see.",
  },
  chart: {
    type: "bar",
    x: "Product",
    labels: ["Portal", "Billing", "Reporting"],
    series: [
      { name: "Cases", values: [2950, 1870, 1360] },
      { name: "Breached", values: [236, 112, 64] },
    ],
  },
  draft: {
    audience: "L3",
    text:
      "Escalation: CS0012345 (Halcyon Health, Portal 8.2.1, P2)\n\n" +
      "Symptom: users signed out after session expiry cannot sign back in (~40 users).\n" +
      "Linked defect: PORT-4821 (In Review, fix 8.2.3).\n" +
      "Workaround: Authentication Runbook v3 §4 applied.\n" +
      "Ask: confirm 8.2.3 date and whether the customer IdP is affected.",
  },
  gaps: [],
};

export const fixtureDeniedAnswer: Answer = {
  kind: "case",
  title: "CS0013001 — invoice run failing nightly",
  summary: {
    number: "CS0013001",
    priority: "P1",
    state: "Open",
    customer: "Vantage Telecom",
    product: "Billing",
    version: "5.4",
    problem: "Invoice run failing nightly.",
    cites: [1],
  },
  engineering: [],
  knowledge: [],
  gaps: [
    "Jira SEC-207 — you do not have access to that project, so its content is not shown.",
    "SharePoint did not respond; runbook guidance could not be checked.",
  ],
};

export const fixtureScope = {
  question: "For which scope?",
  fields: [
    { name: "assignment_group", label: "Assignment group", options: ["All my groups", "Portal Support", "Billing Support"], default: "All my groups" },
    { name: "product", label: "Product", options: ["All products", "Portal", "Billing", "Reporting"], default: "All products" },
    { name: "quarter", label: "Quarter", options: ["Q3 2026", "Q2 2026", "Q4 2026"], default: "Q3 2026" },
  ],
};
