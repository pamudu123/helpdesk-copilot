"use client";

import { useState } from "react";

type State = "idle" | "saving" | "watching" | "error";

/** POST /api/watches (bearer added server-side); the snapshot is taken from live Jira, not from props. */
export async function postWatch(issueKey: string): Promise<void> {
  const res = await fetch("/api/watches", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ issue_key: issueKey }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.error?.message ?? `Watch failed (${res.status})`);
  }
}

export async function deleteWatch(issueKey: string): Promise<void> {
  const res = await fetch(`/api/watches/${encodeURIComponent(issueKey)}`, { method: "DELETE" });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.error?.message ?? `Unwatch failed (${res.status})`);
  }
}

/** "Watch" a Jira issue: record its status / fix version / release date now, compare later on My queue. */
export function WatchButton({ issueKey, initialWatching = false }: { issueKey: string; initialWatching?: boolean }) {
  const [state, setState] = useState<State>(initialWatching ? "watching" : "idle");
  const [msg, setMsg] = useState<string | null>(null);

  async function toggle() {
    const wasWatching = state === "watching";
    setState("saving");
    setMsg(null);
    try {
      if (wasWatching) await deleteWatch(issueKey);
      else await postWatch(issueKey);
      setState(wasWatching ? "idle" : "watching");
    } catch (e) {
      setState(wasWatching ? "watching" : "error");
      setMsg(e instanceof Error ? e.message : "Failed");
    }
  }

  const watching = state === "watching";
  return (
    <span className="inline-flex items-center gap-1">
      <button
        type="button"
        className={`btn-xs ${watching ? "border-blue-300 bg-blue-50 text-blue-700" : ""}`}
        disabled={state === "saving"}
        aria-pressed={watching}
        title={watching ? "Stop watching (My queue shows changes since you started watching)" : "Watch this issue for fix version, release date and status changes"}
        onClick={toggle}
        data-testid={`watch-${issueKey}`}
      >
        {state === "saving" ? "…" : watching ? "Watching ✓" : "Watch"}
      </button>
      {msg && <span className="text-xs text-red-600">{msg}</span>}
    </span>
  );
}
