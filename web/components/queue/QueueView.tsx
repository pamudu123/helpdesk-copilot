"use client";

import Link from "next/link";
import { useState } from "react";
import {
  PRIORITY_COLORS,
  donutSegments,
  investigateHref,
  slaBarPercent,
  slaLabel,
  type QueueItem,
  type QueueResponse,
  type RiskReason,
  type WatchItem,
  type WatchesResponse,
} from "@/lib/queue";
import { Badge } from "../answer/Card";
import { deleteWatch, postWatch } from "../WatchButton";

const LEVEL_TONE = { high: "red", medium: "amber", low: "slate" } as const;

function Panel({ title, children, right, testId }: { title: string; children: React.ReactNode; right?: React.ReactNode; testId?: string }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white shadow-sm" data-testid={testId} aria-label={title}>
      <header className="flex items-center justify-between border-b border-slate-100 px-4 py-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h2>
        {right}
      </header>
      <div className="p-4">{children}</div>
    </section>
  );
}

/** Small donut of open cases by priority (plain SVG, legend with exact counts). */
export function PriorityDonut({ counts }: { counts: Record<string, number> }) {
  const r = 36;
  const circ = 2 * Math.PI * r;
  const segs = donutSegments(counts, circ);
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <figure className="flex items-center gap-4" data-testid="priority-donut">
      <svg width="96" height="96" viewBox="0 0 96 96" role="img" aria-label={`Open cases by priority: ${Object.entries(counts).map(([k, v]) => `${k} ${v}`).join(", ")}`}>
        <circle cx="48" cy="48" r={r} fill="none" stroke="#f1f5f9" strokeWidth="14" />
        <g transform="rotate(-90 48 48)">
          {segs.map((s) => (
            <circle key={s.key} cx="48" cy="48" r={r} fill="none" stroke={s.color} strokeWidth="14" strokeDasharray={s.dash} strokeDashoffset={s.offset} />
          ))}
        </g>
        <text x="48" y="46" textAnchor="middle" className="fill-slate-900 text-[18px] font-semibold">{total}</text>
        <text x="48" y="60" textAnchor="middle" className="fill-slate-500 text-[9px]">open</text>
      </svg>
      <figcaption>
        <ul className="space-y-0.5 text-xs text-slate-700">
          {Object.entries(counts).map(([k, v]) => (
            <li key={k} className="flex items-center gap-2">
              <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: PRIORITY_COLORS[k] }} />
              <span className="w-6 font-medium">{k}</span>
              <span className="tabular-nums">{v}</span>
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  );
}

/** One horizontal bar per case: share of the priority's SLA target still left. */
export function SlaBars({ items }: { items: QueueItem[] }) {
  if (items.length === 0) return <p className="text-sm italic text-slate-500">No open cases.</p>;
  return (
    <ul className="space-y-1.5" data-testid="sla-bars">
      {items.map((i) => {
        const pct = slaBarPercent(i.risk.hours_left, i.risk.target_hours);
        const breached = i.risk.hours_left !== null && i.risk.hours_left <= 0;
        const color = breached || pct <= 10 ? "bg-red-500" : pct <= 25 ? "bg-amber-500" : "bg-emerald-500";
        return (
          <li key={i.number} className="grid grid-cols-[84px_minmax(0,1fr)_120px] items-center gap-2 text-xs">
            <span className="font-mono text-slate-700">{i.number}</span>
            <span className="h-2 overflow-hidden rounded bg-slate-100" title={`${Math.round(pct)}% of the ${i.risk.target_hours}h ${i.priority} target left`}>
              <span className={`block h-full ${color}`} style={{ width: `${breached ? 100 : pct}%`, opacity: breached ? 0.35 : 1 }} />
            </span>
            <span className={`tabular-nums ${breached ? "text-red-700" : "text-slate-600"}`}>{slaLabel(i.risk.hours_left)}</span>
          </li>
        );
      })}
    </ul>
  );
}

function ReasonBadge({ r }: { r: RiskReason }) {
  const badge = <Badge tone={r.tone}>{r.label}</Badge>;
  if (r.issue_key) {
    return (
      <Link href={`/records/jira/${encodeURIComponent(r.issue_key)}`} title={r.issue_status ? `Status: ${r.issue_status}` : undefined}>
        {badge}
      </Link>
    );
  }
  return badge;
}

export function QueueTable({ items }: { items: QueueItem[] }) {
  if (items.length === 0) {
    return <p className="text-sm italic text-slate-500">No open cases assigned to you or your groups.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm" data-testid="queue-table">
        <thead className="text-[11px] uppercase tracking-wider text-slate-500">
          <tr>
            <th className="py-1 pr-3 font-medium">Risk</th>
            <th className="py-1 pr-3 font-medium">Case</th>
            <th className="py-1 pr-3 font-medium">Pri</th>
            <th className="py-1 pr-3 font-medium">Customer</th>
            <th className="py-1 pr-3 font-medium">Why</th>
            <th className="py-1 font-medium" />
          </tr>
        </thead>
        <tbody>
          {items.map((i) => (
            <tr key={i.number} className="border-t border-slate-100 align-top" data-testid={`queue-row-${i.number}`}>
              <td className="py-2 pr-3">
                <Badge tone={LEVEL_TONE[i.risk.level]}>
                  {i.risk.level} · {i.risk.score}
                </Badge>
              </td>
              <td className="py-2 pr-3">
                <Link className="font-mono font-medium text-blue-700 hover:underline" href={i.url}>
                  {i.number}
                </Link>
                <p className="text-xs text-slate-600">{i.title}</p>
                <p className="text-[11px] text-slate-400">
                  {i.state} · {i.assigned_to_me ? "assigned to you" : i.assigned_to ? `${i.assigned_to} (${i.assignment_group})` : `unassigned (${i.assignment_group})`}
                </p>
              </td>
              <td className="py-2 pr-3">
                <span className="font-medium" style={{ color: PRIORITY_COLORS[i.priority] }}>
                  {i.priority}
                </span>
              </td>
              <td className="py-2 pr-3 text-xs text-slate-700">{i.customer_name ?? i.customer_id}</td>
              <td className="py-2 pr-3">
                <div className="flex flex-wrap gap-1">
                  {i.risk.reasons.length === 0 ? <span className="text-xs text-slate-400">on track</span> : i.risk.reasons.map((r, n) => <ReasonBadge key={n} r={r} />)}
                </div>
              </td>
              <td className="py-2 text-right">
                <Link className="btn-xs whitespace-nowrap" href={investigateHref(i.number)} data-testid={`investigate-${i.number}`}>
                  Investigate
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function fmtVal(v: string | null | undefined) {
  return v ? v : "—";
}

export function WatchedIssues({ initial }: { initial: WatchItem[] }) {
  const [items, setItems] = useState(initial);
  const [err, setErr] = useState<string | null>(null);

  async function markSeen(key: string) {
    setErr(null);
    try {
      await postWatch(key);
      setItems((xs) => xs.map((w) => (w.issue_key === key && w.live ? { ...w, changed: false, changes: [], seen: { ...w.live } } : w)));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed");
    }
  }

  async function unwatch(key: string) {
    setErr(null);
    try {
      await deleteWatch(key);
      setItems((xs) => xs.filter((w) => w.issue_key !== key));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed");
    }
  }

  if (items.length === 0) {
    return (
      <p className="text-sm italic text-slate-500">
        You are not watching any Jira issues. Use <b>Watch</b> on an issue card or Jira record page.
      </p>
    );
  }
  return (
    <ul className="divide-y divide-slate-100" data-testid="watched-issues">
      {items.map((w) => (
        <li key={w.issue_key} className="flex flex-wrap items-start justify-between gap-2 py-2" data-testid={`watch-row-${w.issue_key}`}>
          <div className="min-w-0">
            <p className="text-sm">
              <Link className="font-mono font-medium text-blue-700 hover:underline" href={w.url}>
                {w.issue_key}
              </Link>{" "}
              <span className="text-slate-700">{w.title ?? ""}</span>{" "}
              {!w.available ? (
                <Badge tone="slate">not found or no access</Badge>
              ) : w.changed ? (
                <Badge tone="amber">Changed since you watched</Badge>
              ) : (
                <Badge tone="green">No change</Badge>
              )}
            </p>
            {w.live && (
              <p className="text-xs text-slate-600">
                {fmtVal(w.live.status)} · fix {fmtVal(w.live.fix_versions.join(", "))} · release {fmtVal(w.live.release_date)}
              </p>
            )}
            {w.changes.length > 0 && (
              <ul className="mt-1 space-y-0.5 text-xs">
                {w.changes.map((c) => (
                  <li key={c.field} className="text-amber-900">
                    {c.label}: <s className="text-slate-500">{fmtVal(c.before)}</s> → <b>{fmtVal(c.after)}</b>
                  </li>
                ))}
              </ul>
            )}
            <p className="text-[11px] text-slate-400">Watching since {w.watched_at.slice(0, 10)}</p>
          </div>
          <div className="flex gap-1">
            {w.changed && (
              <button type="button" className="btn-xs" onClick={() => markSeen(w.issue_key)}>
                Mark as seen
              </button>
            )}
            <button type="button" className="btn-xs" onClick={() => unwatch(w.issue_key)}>
              Unwatch
            </button>
          </div>
        </li>
      ))}
      {err && <li className="py-1 text-xs text-red-600">{err}</li>}
    </ul>
  );
}

export function QueueView({ queue, watches, queueError, watchError }: {
  queue: QueueResponse | null;
  watches: WatchesResponse | null;
  queueError?: string | null;
  watchError?: string | null;
}) {
  const items = queue?.items ?? [];
  const atRisk = items.filter((i) => i.risk.level === "high").length;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">My queue</h1>
        <p className="text-sm text-slate-500">
          Open cases assigned to you or your groups{queue?.user.groups.length ? ` (${queue.user.groups.join(", ")})` : ""}, highest SLA risk first.
          {queue && (
            <>
              {" "}
              <b className="text-slate-700">{items.length}</b> open · <b className={atRisk ? "text-red-700" : "text-slate-700"}>{atRisk}</b> at high risk.
            </>
          )}
        </p>
      </div>
      {queueError ? (
        <p role="alert" className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">{queueError}</p>
      ) : (
        queue && (
          <>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-[260px_minmax(0,1fr)]">
              <Panel title="By priority">
                <PriorityDonut counts={queue.by_priority} />
              </Panel>
              <Panel title="SLA time left (share of target)">
                <SlaBars items={items} />
              </Panel>
            </div>
            <Panel title="Cases" testId="queue-cases">
              <QueueTable items={items} />
            </Panel>
          </>
        )
      )}
      <Panel
        title="Watched issues"
        testId="queue-watches"
        right={watches && watches.changed > 0 ? <Badge tone="amber">{watches.changed} changed</Badge> : undefined}
      >
        {watchError ? <p role="alert" className="text-sm text-amber-900">{watchError}</p> : <WatchedIssues initial={watches?.items ?? []} />}
      </Panel>
    </div>
  );
}
