// My queue, SLA risk and watched issues (CONTRACTS.md §8b). Shapes returned by the sources
// REST endpoints GET /queue and GET /watches; pure helpers used by the /queue page.

export type RiskReason = {
  kind: "sla_breached" | "sla_due" | "stale" | "reopened" | "waiting_on_issue";
  label: string;
  tone: "red" | "amber" | "slate" | "violet";
  issue_key?: string;
  issue_status?: string;
};

export type Risk = {
  score: number;
  level: "high" | "medium" | "low";
  reasons: RiskReason[];
  hours_left: number | null;
  target_hours: number;
  hours_since_update: number | null;
  last_activity_at: string | null;
};

export type QueueItem = {
  number: string;
  title: string;
  url: string;
  customer_id: string;
  customer_name?: string | null;
  product: string;
  version: string;
  priority: "P1" | "P2" | "P3" | "P4";
  state: string;
  assignment_group: string;
  assigned_to: string | null;
  assigned_to_me: boolean;
  sla_due_at: string | null;
  sla_breached: boolean;
  risk: Risk;
};

export type QueueResponse = {
  scope: "queue" | "visible";
  now: string;
  user: { display_name?: string | null; groups: string[] };
  items: QueueItem[];
  total: number;
  by_priority: Record<string, number>;
  by_level: Record<string, number>;
};

export type WatchChange = { field: string; label: string; before: string | null; after: string | null };

export type WatchItem = {
  issue_key: string;
  url: string;
  title?: string;
  available: boolean;
  watched_at: string;
  seen_at: string;
  seen: { status: string | null; fix_versions: string[]; release_date: string | null };
  live: { status: string | null; fix_versions: string[]; release_date: string | null; updated_at?: string | null } | null;
  changes: WatchChange[];
  changed: boolean;
};

export type WatchesResponse = { items: WatchItem[]; total: number; changed: number };

export const PRIORITY_COLORS: Record<string, string> = {
  P1: "#dc2626",
  P2: "#f97316",
  P3: "#2563eb",
  P4: "#94a3b8",
};

/** Hours as a short label: 2.4 -> "2h", 50 -> "2d 2h", 0.4 -> "24m", negatives use the absolute value. */
export function formatHours(hours: number): string {
  const h = Math.abs(hours);
  if (h < 1) return `${Math.max(1, Math.round(h * 60))}m`;
  if (h < 48) return `${Math.floor(h)}h`;
  const d = Math.floor(h / 24);
  const rest = Math.floor(h) % 24;
  return rest ? `${d}d ${rest}h` : `${d}d`;
}

/** "2h left" / "breached 5h ago" / "no SLA". */
export function slaLabel(hoursLeft: number | null): string {
  if (hoursLeft === null) return "no SLA";
  return hoursLeft <= 0 ? `breached ${formatHours(hoursLeft)} ago` : `${formatHours(hoursLeft)} left`;
}

/** Bar width (0-100 %) for the SLA bar: share of the priority's target still left. */
export function slaBarPercent(hoursLeft: number | null, targetHours: number): number {
  if (hoursLeft === null || targetHours <= 0) return 0;
  return Math.max(0, Math.min(100, (hoursLeft / targetHours) * 100));
}

export type DonutSegment = { key: string; value: number; color: string; dash: string; offset: number };

/** Stroke-dasharray segments for an SVG donut whose circle has circumference `circ`. Zero values are dropped. */
export function donutSegments(counts: Record<string, number>, circ: number, colors = PRIORITY_COLORS): DonutSegment[] {
  const entries = Object.entries(counts).filter(([, v]) => v > 0);
  const total = entries.reduce((s, [, v]) => s + v, 0);
  let acc = 0;
  return entries.map(([key, value]) => {
    const len = total ? (value / total) * circ : 0;
    const seg = { key, value, color: colors[key] ?? "#64748b", dash: `${len} ${circ - len}`, offset: -acc };
    acc += len;
    return seg;
  });
}

/** Chat message sent by "Investigate" (opens the chat at /?ask=...). */
export function investigateHref(caseNumber: string): string {
  return `/?ask=${encodeURIComponent(caseNumber)}`;
}

/** Only case IDs and short plain questions may be auto-sent from the URL. */
export function safeAsk(raw: string | null | undefined): string | null {
  const v = (raw ?? "").trim();
  if (!v || v.length > 200) return null;
  return /^[\w\s.,?:'"()#/-]+$/.test(v) ? v : null;
}
