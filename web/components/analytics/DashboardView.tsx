"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { printElement, type DrillSpec } from "@/lib/drill";
import { DrillChart } from "./DrillChart";

type Unavailable = { error: { code: string; message: string } };
type Panel<T> = T | Unavailable;
export type DashboardData = {
  user: string;
  groups: string[];
  period: { from: string; to: string; days: number };
  as_of: string;
  coverage_note: string;
  sla_by_group: Panel<{
    rows: { group: string; cases: number; breached: number; rate: number; mine: boolean }[];
    total: number;
    breached: number;
    drill: DrillSpec;
  }>;
  backlog_age: Panel<{ rows: ({ age: string } & Record<string, number | string>)[]; total: number; series: string[]; drill: DrillSpec }>;
  by_priority: Panel<{ rows: { priority: string; cases: number }[]; total: number; drill: DrillSpec }>;
  top_issues: Panel<{
    rows: { issue_key: string; summary: string; status: string; fix_versions: string[]; cases: number; verified: number; open_cases: number; url: string }[];
    note: string;
  }>;
};

const isErr = (p: unknown): p is Unavailable => !!p && typeof p === "object" && "error" in p;

export function askHref(question: string) {
  return `/?ask=${encodeURIComponent(question)}`;
}

function Tile({ title, subtitle, ask, children }: { title: string; subtitle?: string; ask: string; children: ReactNode }) {
  return (
    <section className="flex flex-col rounded-lg border border-slate-200 bg-white p-3" data-testid="dashboard-panel">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
        </div>
        <Link href={askHref(ask)} className="ci-no-print shrink-0 rounded border border-blue-200 px-2 py-0.5 text-xs text-blue-700 hover:bg-blue-50" title={ask}>
          Ask about this
        </Link>
      </div>
      {children}
    </section>
  );
}

function NotAvailable({ p }: { p: Unavailable }) {
  return <p className="text-sm text-amber-800">{p.error.message}.</p>;
}

export function DashboardView({ data, days, periods }: { data: DashboardData; days: number; periods: number[] }) {
  const { sla_by_group: sla, backlog_age: age, by_priority: pri, top_issues: top } = data;
  const since = data.period.from;
  return (
    <div className="ci-dashboard mx-auto max-w-6xl p-4" id="dashboard">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Team lead dashboard</h1>
          <p className="text-xs text-slate-500">
            Your groups: {data.groups.join(", ") || "none"} · cases opened {data.period.from} – {data.period.to} · as of {data.as_of}.{" "}
            {data.coverage_note} Click a bar or slice to list its cases.
          </p>
        </div>
        <div className="ci-no-print flex items-center gap-1 text-xs" aria-label="Period">
          {periods.map((d) => (
            <Link
              key={d}
              href={`/dashboard?days=${d}`}
              className={`rounded px-2 py-0.5 ${d === days ? "bg-blue-600 text-white" : "border border-slate-200 text-slate-700 hover:bg-slate-100"}`}
            >
              {d} days
            </Link>
          ))}
          <button
            type="button"
            className="ml-2 rounded border border-slate-200 px-2 py-0.5 text-slate-700 hover:bg-slate-100"
            onClick={() => {
              const el = document.getElementById("dashboard");
              if (el) printElement(el);
            }}
          >
            Save as PDF
          </button>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Tile
          title="SLA breaches by group"
          subtitle={isErr(sla) ? undefined : `${sla.breached} of ${sla.total} cases breached SLA`}
          ask={`Which assignment groups breached SLA most for cases opened since ${since}, and why?`}
        >
          {isErr(sla) ? (
            <NotAvailable p={sla} />
          ) : (
            <DrillChart
              chartType="bar"
              xKey="group"
              layout="horizontal"
              showValueLabels
              height={Math.max(160, sla.rows.length * 48)}
              data={sla.rows.map((r) => ({ group: r.group, breached: r.breached, cases: r.cases }))}
              series={[
                { key: "breached", label: "Breached", color: "#ef4444" },
                { key: "cases", label: "All cases", color: "#94a3b8" },
              ]}
              drill={sla.drill}
            />
          )}
        </Tile>
        <Tile
          title="Backlog age"
          subtitle={isErr(age) ? undefined : `${age.total} open cases by age and priority`}
          ask="Which open cases have been waiting longest, and what is blocking them?"
        >
          {isErr(age) ? (
            <NotAvailable p={age} />
          ) : (
            <DrillChart chartType="bar" xKey="age" stacked showValueLabels data={age.rows} series={age.series.map((s) => ({ key: s, label: s }))} drill={age.drill} />
          )}
        </Tile>
        <Tile
          title="Top recurring issues"
          subtitle={isErr(top) ? undefined : top.note}
          ask={`Which Jira issues are driving the most cases opened since ${since}, and when are their fixes due?`}
        >
          {isErr(top) ? (
            <NotAvailable p={top} />
          ) : top.rows.length === 0 ? (
            <p className="text-sm text-slate-500">No linked engineering issues in this period.</p>
          ) : (
            <table className="w-full text-left text-xs" data-testid="top-issues">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 pr-2 font-medium">Issue</th>
                  <th className="py-1 pr-2 font-medium">Summary</th>
                  <th className="py-1 pr-2 font-medium">Status</th>
                  <th className="py-1 pr-2 font-medium">Fix</th>
                  <th className="py-1 pr-2 text-right font-medium">Cases</th>
                  <th className="py-1 text-right font-medium">Open</th>
                </tr>
              </thead>
              <tbody>
                {top.rows.map((r) => (
                  <tr key={r.issue_key} className="border-t border-slate-100 align-top">
                    <td className="py-1 pr-2">
                      <a className="font-medium text-blue-700 hover:underline" href={r.url} target="_blank" rel="noopener noreferrer">
                        {r.issue_key}
                      </a>
                    </td>
                    <td className="py-1 pr-2 text-slate-800">{r.summary}</td>
                    <td className="py-1 pr-2">{r.status}</td>
                    <td className="py-1 pr-2">{r.fix_versions.join(", ") || "—"}</td>
                    <td className="py-1 pr-2 text-right">
                      {r.cases}
                      {r.verified < r.cases && <span className="text-slate-400"> ({r.verified} verified)</span>}
                    </td>
                    <td className="py-1 text-right">{r.open_cases}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Tile>
        <Tile
          title="Cases by priority"
          subtitle={isErr(pri) ? undefined : `${pri.total} cases opened in the period`}
          ask={`How do P1 and P2 cases opened since ${since} compare by product and SLA?`}
        >
          {isErr(pri) ? (
            <NotAvailable p={pri} />
          ) : (
            <DrillChart chartType="donut" xKey="priority" showValueLabels data={pri.rows} series={[{ key: "cases", label: "Cases" }]} drill={pri.drill} />
          )}
        </Tile>
      </div>
    </div>
  );
}
