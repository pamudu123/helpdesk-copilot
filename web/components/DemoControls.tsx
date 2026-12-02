"use client";

import { useCallback, useEffect, useState } from "react";

const SERVERS = ["servicenow", "jira", "sharepoint", "history"] as const;
const SLIP = { key: "PORT-4821", to: "8.3.0" } as const;
type Health = {
  sources: { reachable: boolean; body: { status?: string; servers?: Record<string, string> } | null };
  agent: { reachable: boolean; body: unknown };
};

/** Demo-only controls: take a mock source down/up and show service health. */
export function DemoControls() {
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [slipped, setSlipped] = useState<boolean | null>(null);

  const refresh = useCallback(async () => {
    try {
      const res = await fetch("/api/health", { cache: "no-store" });
      setHealth(await res.json());
    } catch {
      setHealth(null);
    }
    try {
      const res = await fetch("/api/admin/jira", { cache: "no-store" });
      const b = await res.json();
      if (res.ok) setSlipped(Array.isArray(b?.modified) && b.modified.includes(SLIP.key));
    } catch {
      /* optional */
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch on open
    void refresh();
  }, [open, refresh]);

  async function toggle(server: string, down: boolean) {
    setBusy(server);
    setErr(null);
    try {
      const res = await fetch("/api/admin/state", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ down: { [server]: down } }),
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b?.error?.message ?? `Failed (${res.status})`);
      }
      await refresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(null);
    }
  }

  // Demo: let the PORT-4821 fix slip to 8.3.0 so My queue shows "Changed since you watched".
  async function slip(reset: boolean) {
    setBusy("jira-slip");
    setErr(null);
    try {
      const res = await fetch(`/api/admin/jira/${SLIP.key}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reset ? { reset: true } : { fix_versions: [SLIP.to] }),
      });
      const b = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(b?.error?.message ?? `Failed (${res.status})`);
      setSlipped(Boolean(b?.modified));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(null);
    }
  }

  const servers = health?.sources.body?.servers ?? {};

  return (
    <div className="border-t border-slate-200 pt-2">
      <button
        type="button"
        className="flex w-full items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-600"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        Demo controls <span>{open ? "▾" : "▸"}</span>
      </button>
      {open && (
        <div className="mt-2 space-y-2 text-xs">
          <div className="flex items-center justify-between text-slate-600">
            <span>
              sources:{" "}
              <b className={health?.sources.reachable ? "text-emerald-700" : "text-red-700"}>
                {health ? (health.sources.reachable ? health.sources.body?.status ?? "ok" : "unreachable") : "…"}
              </b>{" "}
              · agent:{" "}
              <b className={health?.agent.reachable ? "text-emerald-700" : "text-red-700"}>
                {health ? (health.agent.reachable ? "ok" : "unreachable") : "…"}
              </b>
            </span>
            <button type="button" className="btn-xs" onClick={refresh}>
              Refresh
            </button>
          </div>
          <ul className="space-y-1">
            {SERVERS.map((s) => {
              const st = servers[s];
              const down = st === "down";
              return (
                <li key={s} className="flex items-center justify-between">
                  <span className="text-slate-700">
                    {s} <span className={down ? "text-red-600" : "text-slate-400"}>{st ?? "?"}</span>
                  </span>
                  <button
                    type="button"
                    className="btn-xs"
                    disabled={busy !== null || !health?.sources.reachable}
                    onClick={() => toggle(s, !down)}
                  >
                    {down ? "Bring up" : "Take down"}
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="flex items-center justify-between border-t border-slate-100 pt-2" data-testid="demo-jira-slip">
            <span className="text-slate-700">
              {SLIP.key} fix {slipped ? <b className="text-amber-700">moved to {SLIP.to}</b> : <span className="text-slate-400">as seeded</span>}
            </span>
            <button type="button" className="btn-xs" disabled={busy !== null} onClick={() => slip(Boolean(slipped))}>
              {slipped ? "Reset" : `Move to ${SLIP.to}`}
            </button>
          </div>
          {err && <p className="text-red-600">{err}</p>}
        </div>
      )}
    </div>
  );
}
