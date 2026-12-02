import type { AbstractAgent, Message } from "@ag-ui/client";

// How long each answer took, keyed by the id of the user message that started the turn.
// A turn starts when a run starts after that user message and ends when the last run for it
// finishes (a run that only delivers a tool result continues the same turn).

export type TurnMode = "quick" | "deep";
export type TurnTiming = { start: number; end?: number; mode?: TurnMode };
export type TurnTimings = Record<string, TurnTiming>;

export function lastUserId(messages: readonly Message[]): string | undefined {
  for (let i = messages.length - 1; i >= 0; i--) if (messages[i].role === "user") return messages[i].id;
  return undefined;
}

/** Reads the route the agent announced in its progress list ("Quick answer" / "Full investigation"). */
export function modeFromProgress(progress: unknown): TurnMode | undefined {
  if (!Array.isArray(progress)) return undefined;
  const labels = progress.map((p) => (p && typeof p === "object" ? String((p as { label?: unknown }).label ?? "") : ""));
  if (labels.includes("Full investigation")) return "deep"; // escalated turns end on the deep path
  if (labels.includes("Quick answer")) return "quick";
  return undefined;
}

export function trackTurnTimings(
  agent: AbstractAgent,
  onChange: (timings: TurnTimings) => void,
  now: () => number = () => Date.now(),
) {
  let timings: TurnTimings = {};
  const update = (id: string, patch: Partial<TurnTiming>) => {
    const cur = timings[id];
    timings = { ...timings, [id]: { ...(cur ?? { start: now() }), ...patch } };
    onChange(timings);
  };
  return agent.subscribe({
    onRunInitialized: ({ messages }) => {
      const id = lastUserId(messages);
      if (!id) return; // connecting to an empty thread is not an answer
      const cur = timings[id];
      if (!cur) update(id, { start: now() });
      else if (cur.end !== undefined) update(id, { end: undefined }); // continuation of the same turn
    },
    onRunFinalized: ({ messages, state }) => {
      const id = lastUserId(messages);
      if (!id || !timings[id]) return;
      update(id, { end: now(), mode: modeFromProgress((state as { progress?: unknown } | undefined)?.progress) ?? timings[id].mode });
    },
    onRunFailed: ({ messages }) => {
      const id = lastUserId(messages);
      if (id && timings[id]) update(id, { end: now() });
    },
  });
}

export function formatSeconds(ms: number): string {
  const s = Math.max(0, ms) / 1000;
  if (s < 10) return `${s.toFixed(1)}s`;
  if (s < 60) return `${Math.round(s)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s - m * 60)}s`;
}
