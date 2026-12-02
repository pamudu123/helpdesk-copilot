"use client";

import type { AgentState, SourceStatus, StatusSource } from "@/lib/types";
import { evidenceHref } from "./citations";
import { DemoControls } from "./DemoControls";

const SOURCES: { key: StatusSource; label: string }[] = [
  { key: "servicenow", label: "ServiceNow" },
  { key: "jira", label: "Jira" },
  { key: "sharepoint", label: "SharePoint" },
  { key: "history", label: "History index" },
];

const STATUS: Record<SourceStatus, { dot: string; text: string }> = {
  ok: { dot: "bg-emerald-500", text: "live" },
  partial: { dot: "bg-amber-500", text: "partial" },
  down: { dot: "bg-red-500", text: "unavailable" },
  unused: { dot: "bg-slate-300", text: "not used" },
};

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

  return (
    <aside className="flex h-full flex-col gap-4 overflow-y-auto p-4 text-sm" aria-label="Investigation details">
      <section>
        <SectionTitle>Sources</SectionTitle>
        <ul className="space-y-1" data-testid="sources">
          {SOURCES.map((s) => {
            let st: SourceStatus = state.sources_status?.[s.key] ?? "unused";
            if (s.key === "history" && !useHistory) st = "unused";
            const meta = STATUS[st] ?? STATUS.unused;
            return (
              <li key={s.key} className="flex items-center justify-between">
                <span className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${meta.dot}`} aria-hidden />
                  {s.label}
                </span>
                <span className={`text-xs ${st === "down" ? "font-medium text-red-600" : "text-slate-500"}`}>
                  {s.key === "history" && !useHistory ? "off" : meta.text}
                </span>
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
