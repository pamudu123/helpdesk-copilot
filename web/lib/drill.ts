// Drill-down and export helpers for analytics answers (CONTRACTS §11 "Interactive charts").
// Pure functions are unit tested; the fetch goes to /api/analytics/cases, which adds the
// user's bearer server-side, so every list covers only cases the user may see.

import { z } from "zod";

export const GROUP_DIMS = ["product", "priority", "state", "assignment_group", "customer_id", "category", "month", "week"] as const;

export const drillFilters = z
  .object({
    product: z.string().nullish(),
    state: z.string().nullish(),
    priority: z.string().nullish(),
    sla_breached: z.boolean().nullish(),
    opened_after: z.string().nullish(),
    opened_before: z.string().nullish(),
    assignment_group: z.string().nullish(),
    customer_id: z.string().nullish(),
    category: z.string().nullish(),
    subcategory: z.string().nullish(),
    version: z.string().nullish(),
    text: z.string().nullish(),
    month: z.string().nullish(),
    week: z.string().nullish(),
    open_only: z.boolean().nullish(),
  })
  .describe("Exact ServiceNow filters (same names as servicenow_aggregate_cases / list_cases filters)");
export type DrillFilters = z.infer<typeof drillFilters>;

export const drillSpec = z
  .object({
    filters: drillFilters.nullish().describe("The exact filters passed to the aggregation tool"),
    groupBy: z.enum(GROUP_DIMS).nullish().describe("Dimension the chart's xKey values stand for (the aggregation group_by)"),
    seriesFilters: z
      .record(z.string(), drillFilters)
      .nullish()
      .describe('Extra filter per series key, e.g. {"breached": {"sla_breached": true}}'),
    categoryFilters: z
      .record(z.string(), drillFilters)
      .nullish()
      .describe('Filter per category label when labels are renamed, e.g. {"Breached": {"sla_breached": true}, "Met": {"sla_breached": false}}'),
  })
  .describe("How a click on a bar / slice maps to an exact case list");
export type DrillSpec = z.infer<typeof drillSpec>;

/** Drops null / empty values (models often echo every filter a tool returned, unset ones as null). */
export function compact(f: Record<string, unknown> | null | undefined): Record<string, unknown> {
  return Object.fromEntries(Object.entries(f ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== ""));
}

/** The exact filters behind one chart element: base + category (+ series). */
export function filtersFor(spec: DrillSpec | null | undefined, category: string | number | undefined, seriesKey?: string): DrillFilters | null {
  if (!spec) return null;
  const out: Record<string, unknown> = compact(spec.filters);
  const cat = category === undefined || category === null ? undefined : String(category);
  if (cat !== undefined) {
    const byCat = spec.categoryFilters?.[cat];
    if (byCat) Object.assign(out, compact(byCat));
    else if (spec.groupBy) out[spec.groupBy] = cat;
  }
  if (seriesKey && spec.seriesFilters?.[seriesKey]) Object.assign(out, compact(spec.seriesFilters[seriesKey]));
  // A category we cannot map (no groupBy, no categoryFilters entry) has no exact list.
  if (cat !== undefined && !spec.groupBy && !spec.categoryFilters?.[cat]) return null;
  return out as DrillFilters;
}

export type DrillCase = {
  id: string;
  title: string;
  url: string;
  fields: Record<string, unknown>;
};
export type DrillPage = {
  items: DrillCase[];
  total: number | null;
  next_cursor: string | null;
  filters?: Record<string, unknown>;
  /** How the page was fetched: the chat's `drillCases` browser function or the route directly. */
  via?: "function" | "route";
};
export const drillCasesParams = z.object({
  filters: drillFilters,
  cursor: z.string().nullable().optional(),
  limit: z.number().int().min(1).max(100).optional(),
});
export type DrillCasesArgs = z.infer<typeof drillCasesParams>;

/** POST /api/analytics/cases. Throws an Error with a readable message on failure. */
export async function fetchDrillCases(args: DrillCasesArgs): Promise<DrillPage> {
  const res = await fetch("/api/analytics/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filters: args.filters, cursor: args.cursor ?? null, limit: args.limit ?? 25 }),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok || !body || body.error) {
    const msg = body?.error?.message ?? `Request failed (${res.status})`;
    throw new Error(res.status === 401 ? "Your session has expired. Sign in again." : msg);
  }
  return body as DrillPage;
}

/** Human-readable one-line summary of filters ("Product Portal · SLA breached · opened 2026-07-01 – 2026-10-01"). */
export function describeFilters(f: DrillFilters | Record<string, unknown>): string {
  const x = f as Record<string, unknown>;
  const parts: string[] = [];
  const label: Record<string, string> = {
    product: "Product", priority: "Priority", state: "State", assignment_group: "Group", customer_id: "Customer",
    category: "Category", subcategory: "Subcategory", version: "Version", month: "Month", week: "Week of",
  };
  for (const [k, l] of Object.entries(label)) if (x[k] !== undefined && x[k] !== "") parts.push(`${l} ${x[k]}`);
  if (x.sla_breached === true) parts.push("SLA breached");
  if (x.sla_breached === false) parts.push("SLA met");
  if (x.open_only) parts.push("open");
  if (x.text) parts.push(`text “${x.text}”`);
  if (x.opened_after || x.opened_before) parts.push(`opened ${x.opened_after ?? "…"} – ${x.opened_before ?? "…"}`);
  return parts.join(" · ") || "All cases you can see";
}

// ---------- export ----------

function csvCell(v: unknown): string {
  const s = v === null || v === undefined ? "" : String(v);
  // Neutralise spreadsheet formulas, then quote.
  const safe = /^[=+\-@\t\r]/.test(s) && !/^-?\d+(\.\d+)?%?$/.test(s) ? `'${s}` : s;
  return /[",\n\r]/.test(safe) || safe !== s ? `"${safe.replace(/"/g, '""')}"` : safe;
}

export function toCsv(columns: string[], rows: unknown[][]): string {
  return [columns, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

/** Reads every <table> in a rendered answer (header from <th>, body from <td>). */
export function tablesFromElement(root: ParentNode): { columns: string[]; rows: string[][] }[] {
  return Array.from(root.querySelectorAll("table")).map((t) => {
    const head = Array.from(t.querySelectorAll("thead th, thead td")).map((c) => (c.textContent ?? "").trim());
    const bodyRows = Array.from(t.querySelectorAll("tbody tr")).length ? Array.from(t.querySelectorAll("tbody tr")) : Array.from(t.querySelectorAll("tr")).slice(head.length ? 1 : 0);
    const rows = bodyRows.map((tr) => Array.from(tr.querySelectorAll("th, td")).map((c) => (c.textContent ?? "").trim()));
    if (!head.length && rows.length) return { columns: rows[0], rows: rows.slice(1) };
    return { columns: head, rows };
  });
}

export function downloadText(filename: string, text: string, type = "text/csv;charset=utf-8") {
  const blob = new Blob(["﻿" + text], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Prints only `el` (print stylesheet in globals.css hides everything else). */
export function printElement(el: HTMLElement) {
  el.classList.add("ci-print-target");
  document.body.classList.add("ci-printing");
  const done = () => {
    el.classList.remove("ci-print-target");
    document.body.classList.remove("ci-printing");
    window.removeEventListener("afterprint", done);
  };
  window.addEventListener("afterprint", done);
  window.print();
}
