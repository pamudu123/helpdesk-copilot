"use client";

import { useEffect, useState } from "react";
import type { AgentState, SourceStatus, StatusSource } from "@/lib/types";
import { evidenceHref } from "./citations";
import { DemoControls } from "./DemoControls";

const SOURCES: { key: StatusSource; label: string }[] = [
  { key: "servicenow", label: "ServiceNow" },
  { key: "jira", label: "Jira" },
  { key: "sharepoint", label: "SharePoint" },
  { key: "history", label: "History index" },
];

/** Connection state of a source, from /api/health (independent of the current answer). */
export type Connection = "connected" | "unavailable" | "checking" | "off";

const CONNECTION: Record<Connection, { dot: string; text: string; tone: string }> = {
  connected: { dot: "bg-emerald-500", text: "Connected", tone: "text-slate-500" },
  unavailable: { dot: "bg-red-500", text: "Unavailable", tone: "font-medium text-red-600" },
  checking: { dot: "bg-slate-300 animate-pulse", text: "Checking…", tone: "text-slate-400" },
  off: { dot: "bg-slate-300", text: "Off", tone: "text-slate-400" },
};

/** How a source took part in the current answer (agent state `sources_status`). Unused shows nothing. */
const USE: Partial<Record<SourceStatus, { text: string; cls: string }>> = {
  ok: { text: "Used", cls: "bg-blue-100 text-blue-700" },
  partial: { text: "Partly answered", cls: "bg-amber-100 text-amber-800" },
  down: { text: "Failed", cls: "bg-red-100 text-red-700" },
};

const HEALTH_POLL_MS = 15_000;

/** Polls /api/health for the per-source connection state; also re-checks when `refreshKey` changes. */
export function useSourceHealth(refreshKey: string): Partial<Record<StatusSource, Connection>> | null {
  const [health, setHealth] = useState<Partial<Record<StatusSource, Connection>> | null>(null);
  useEffect(() => {
    let alive = true;
    const check = async () => {
      try {
        const res = await fetch("/api/health", { cache: "no-store" });
        const body = (await res.json()) as { sources?: { reachable?: boolean; body?: { database?: string; servers?: Record<string, string> } } };
        const src = body.sources;
        const out: Partial<Record<StatusSource, Connection>> = {};
        for (const s of SOURCES) {
          const up = src?.reachable && src.body?.database === "up" && src.body?.servers?.[s.key] === "up";
          out[s.key] = up ? "connected" : "unavailable";
        }
        if (alive) setHealth(out);
      } catch {
        if (alive) setHealth(Object.fromEntries(SOURCES.map((s) => [s.key, "unavailable"])) as Record<StatusSource, Connection>);
      }
    };
    void check();
    const t = setInterval(check, HEALTH_POLL_MS);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [refreshKey]);
  return health;
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h2 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{children}</h2>;
}

export function SidePanel({
  state,
  onToggleHistory,
  showDemoControls = true,
}: {
  state: AgentState;
  onToggleHistory?: (on: boolean) => void;
  showDemoControls?: boolean;
}) {
  const useHistory = state.use_history !== false;
  const evidence = state.evidence ?? [];
  const progress = state.progress ?? [];
  // Re-check connections whenever the answer's source results change (e.g. a source failed).
  const health = useSourceHealth(JSON.stringify(state.sources_status ?? {}));

  return (
    <aside className="flex h-full flex-col gap-4 overflow-y-auto p-4 text-sm" aria-label="Investigation details">
      <section>
        <SectionTitle>Sources</SectionTitle>
        <ul className="space-y-1" data-testid="sources">
          {SOURCES.map((s) => {
            const off = s.key === "history" && !useHistory;
            const use: SourceStatus = off ? "unused" : (state.sources_status?.[s.key] ?? "unused");
            const conn: Connection = off ? "off" : (health?.[s.key] ?? "checking");
            const c = CONNECTION[conn];
            const u = USE[use];
            return (
              <li
                key={s.key}
                data-source={s.key}
                data-connection={conn}
                data-use={use}
                className={`flex items-center justify-between rounded px-1.5 py-0.5 ${u ? "bg-slate-50 ring-1 ring-slate-200" : ""}`}
              >
                <span className={`flex items-center gap-2 ${u ? "font-medium text-slate-900" : "text-slate-700"}`}>
                  <span className={`h-2 w-2 rounded-full ${c.dot}`} aria-hidden title={c.text} />
                  {s.label}
                  {u && <span className={`rounded px-1.5 py-px text-[10px] font-semibold ${u.cls}`}>{u.text}</span>}
                </span>
                <span className={`text-xs ${c.tone}`}>{c.text}</span>
              </li>
            );
          })}
        </ul>
        <label className="mt-2 flex cursor-pointer items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            className="h-3.5 w-3.5 accent-blue-600"
            checked={useHistory}
            disabled={!onToggleHistory}
            onChange={(e) => onToggleHistory?.(e.target.checked)}
          />
          History index (secondary path)
        </label>
      </section>

      <section>
        <SectionTitle>Evidence ({evidence.length})</SectionTitle>
        {evidence.length === 0 ? (
          <p className="text-xs italic text-slate-400">Records the assistant reads appear here.</p>
        ) : (
          <ol className="space-y-1" data-testid="evidence">
            {evidence.map((e, i) => {
              const n = e.n ?? i + 1;
              const href = evidenceHref(e);
              return (
                <li key={`${n}-${e.id}`} id={`evidence-${n}`} className="flex items-start gap-2">
                  <span className="w-7 shrink-0 font-mono text-xs text-slate-400">[{n}]</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium text-slate-800">{e.id}</span>
                      {href && (
                        <a className="shrink-0 text-xs text-blue-700 hover:underline" href={href} target="_blank" rel="noopener noreferrer">
                          open ↗
                        </a>
                      )}
                    </div>
                    <p className="truncate text-xs text-slate-500" title={e.title}>
                      {e.title}
                    </p>
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <section>
        <SectionTitle>Progress</SectionTitle>
        {progress.length === 0 ? (
          <p className="text-xs italic text-slate-400">Idle.</p>
        ) : (
          <ul className="space-y-1" data-testid="progress">
            {progress.map((p, i) => (
              <li key={i} className="flex items-center gap-2">
                <span
                  className={`w-4 text-center ${p.status === "done" ? "text-emerald-600" : p.status === "error" ? "text-red-600" : "text-blue-600"}`}
                  aria-label={p.status}
                >
                  {p.status === "done" ? "✓" : p.status === "error" ? "✕" : <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-blue-500" />}
                </span>
                <span className={p.status === "running" ? "text-slate-900" : "text-slate-600"}>{p.label}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="mt-auto">{showDemoControls && <DemoControls />}</div>
    </aside>
  );
}
