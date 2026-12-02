// Shared types — mirror CONTRACTS.md §9. Keep in sync with the agent.

export type SourceName = "servicenow" | "jira" | "sharepoint";
export type StatusSource = SourceName | "history";
export type SourceStatus = "unused" | "ok" | "down" | "partial";

export type ProgressStep = { label: string; status: "running" | "done" | "error" };

export type Evidence = {
  n: number;
  source: SourceName;
  record_type: string;
  id: string;
  title: string;
  url: string;
  updated_at?: string;
  excerpt?: string;
  link_status?: "verified" | "inferred" | "candidate" | "confirmed";
  link_id?: number;
};

export type AgentState = {
  use_history?: boolean;
  progress?: ProgressStep[];
  sources_status?: Partial<Record<StatusSource, SourceStatus>>;
  evidence?: Evidence[];
};

export type LinkKind = "verified" | "inferred" | "candidate";

export type Answer = {
  kind: "case" | "topic" | "analytics" | "similar" | "draft";
  title: string;
  summary?: {
    number: string;
    priority: string;
    state: string;
    customer?: string;
    product: string;
    version: string;
    sla?: string;
    problem: string;
    cites: number[];
  };
  timeline?: { date: string; event: string; cites: number[] }[];
  engineering?: {
    key: string;
    title: string;
    status: string;
    fix_version?: string;
    link: LinkKind;
    link_id?: number;
    cites: number[];
  }[];
  knowledge?: { id: string; title: string; applies_to?: string; note?: string; cites: number[] }[];
  similar?: {
    id?: string | null; // null for redacted other-customer items
    summary: string;
    resolution?: string;
    redacted: boolean;
    similarity?: number;
    cites: number[];
  }[];
  hypotheses?: { statement: string; support: string[]; against: string[]; ruled_out?: string[]; cites: number[] }[];
  next_steps?: { action: string; cites: number[] }[];
  table?: { columns: string[]; rows: (string | number)[][]; note?: string };
  chart?: {
    type: "bar" | "line";
    x: string;
    series: { name: string; values: number[] }[];
    labels: string[];
  };
  draft?: { audience: string; text: string; kind?: DraftKind; tone?: DraftTone; case_number?: string };
  gaps: string[];
};

export type DraftKind = "customer_update" | "l3_escalation" | "internal_note";
export type DraftTone = "formal" | "friendly" | "brief";

export type ScopeField = { name: string; label: string; options: string[]; default?: string };
export type AskScopeArgs = { question: string; fields: ScopeField[] };

export const AGENT_NAME = "case_intel";
