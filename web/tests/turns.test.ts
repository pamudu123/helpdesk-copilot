import type { Message } from "@ag-ui/client";
import { describe, expect, it } from "vitest";
import { groupTurns, hideReasoning } from "@/components/ChatTurns";
import { formatSeconds, lastUserId, modeFromProgress, trackTurnTimings, type TurnTimings } from "@/lib/turn-timing";

const msg = (id: string, role: string, content = ""): Message => ({ id, role, content }) as unknown as Message;

describe("chat turn shaping", () => {
  it("drops reasoning messages", () => {
    const out = hideReasoning([msg("u1", "user"), msg("r1", "reasoning"), msg("a1", "assistant"), msg("r2", "reasoning")]);
    expect(out.map((m) => m.id)).toEqual(["u1", "a1"]);
  });

  it("groups each reply under the user message that started it", () => {
    const rows = groupTurns([msg("u1", "user"), msg("a1", "assistant"), msg("x1", "activity"), msg("u2", "user"), msg("a2", "assistant")]);
    expect(rows.map((r) => (r.type === "group" ? `${r.key}=${r.messages.map((m) => m.id).join("+")}` : r.message.id))).toEqual([
      "u1",
      "reply:u1=a1+x1",
      "u2",
      "reply:u2=a2",
    ]);
  });

  it("keeps a reply without a user message as plain rows", () => {
    const rows = groupTurns([msg("a0", "assistant")]);
    expect(rows).toEqual([{ type: "message", message: msg("a0", "assistant") }]);
  });
});

describe("turn timing", () => {
  it("formats durations", () => {
    expect(formatSeconds(820)).toBe("0.8s");
    expect(formatSeconds(12_400)).toBe("12s");
    expect(formatSeconds(95_000)).toBe("1m 35s");
  });

  it("reads the route from the progress list", () => {
    expect(modeFromProgress([{ label: "Quick answer" }, { label: "Jira PORT-4821 read" }])).toBe("quick");
    expect(modeFromProgress([{ label: "Quick answer" }, { label: "Full investigation" }])).toBe("deep");
    expect(modeFromProgress([])).toBeUndefined();
    expect(modeFromProgress(undefined)).toBeUndefined();
  });

  it("times each turn from run start to the last run end", () => {
    type Sub = Record<string, (p: { messages: Message[]; state?: unknown }) => void>;
    let sub: Sub = {};
    const agent = { subscribe: (s: Sub) => ((sub = s), { unsubscribe() {} }) };
    let t = 1000;
    let latest: TurnTimings = {};
    trackTurnTimings(agent as never, (x) => (latest = x), () => t);

    sub.onRunInitialized({ messages: [] }); // thread connect: not a turn
    expect(latest).toEqual({});

    const turn1 = [msg("u1", "user")];
    sub.onRunInitialized({ messages: turn1 });
    t = 9200;
    sub.onRunFinalized({ messages: turn1, state: { progress: [{ label: "Quick answer", status: "done" }] } });
    expect(latest.u1).toEqual({ start: 1000, end: 9200, mode: "quick" });
    expect(lastUserId([...turn1, msg("a1", "assistant")])).toBe("u1");

    // a run that only delivers a tool result continues the same turn
    t = 9300;
    sub.onRunInitialized({ messages: [...turn1, msg("a1", "assistant"), msg("t1", "tool")] });
    expect(latest.u1.end).toBeUndefined();
    t = 10_000;
    sub.onRunFinalized({ messages: [...turn1, msg("a1", "assistant"), msg("t1", "tool")], state: {} });
    expect(latest.u1).toEqual({ start: 1000, end: 10_000, mode: "quick" });
  });
});
