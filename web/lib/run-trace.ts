import type { AbstractAgent, Message } from "@ag-ui/client";

// Dev diagnostics for the chat: records every run start/end and every time the visible history
// shrinks (the "turns disappeared" report). Read it in the browser console as `__ciRunTrace`.

export type TraceEntry = {
  t: number;
  kind: "run-start" | "run-end" | "run-failed" | "history-shrank";
  thread?: string;
  count: number;
  roles: string;
  lostUserTexts?: string[];
};

const roles = (ms: readonly Message[]) => ms.map((m) => m.role[0]).join("");
const users = (ms: readonly Message[]) => ms.filter((m) => m.role === "user").map((m) => String(m.content ?? "").slice(0, 80));

export function traceAgent(agent: AbstractAgent, sink: TraceEntry[], log: (e: TraceEntry) => void = () => {}) {
  let last: readonly Message[] = agent.messages ?? [];
  const push = (e: TraceEntry) => {
    sink.push(e);
    if (sink.length > 200) sink.shift();
    log(e);
  };
  const entry = (kind: TraceEntry["kind"], ms: readonly Message[]): TraceEntry => ({
    t: Date.now(),
    kind,
    thread: agent.threadId,
    count: ms.length,
    roles: roles(ms),
  });
  return agent.subscribe({
    onRunInitialized: ({ messages }) => push(entry("run-start", messages)),
    onRunFinalized: ({ messages }) => push(entry("run-end", messages)),
    onRunFailed: ({ messages }) => push(entry("run-failed", messages)),
    onMessagesChanged: ({ messages }) => {
      const before = new Set(users(last));
      const now = new Set(users(messages));
      const lost = [...before].filter((u) => !now.has(u));
      if (lost.length > 0) push({ ...entry("history-shrank", messages), lostUserTexts: lost });
      last = messages;
    },
  });
}
