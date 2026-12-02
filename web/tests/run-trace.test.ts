import { AbstractAgent, type BaseEvent, type Message } from "@ag-ui/client";
import { EMPTY, type Observable } from "rxjs";
import { describe, expect, it } from "vitest";
import { traceAgent, type TraceEntry } from "@/lib/run-trace";

class Idle extends AbstractAgent {
  run() {
    return EMPTY as Observable<BaseEvent>;
  }
}

const u = (id: string, content: string): Message => ({ id, role: "user", content });

describe("run trace", () => {
  it("flags a history that loses earlier user turns", () => {
    const agent = new Idle({ agentId: "case_intel", threadId: "t1" });
    const sink: TraceEntry[] = [];
    traceAgent(agent, sink);
    agent.setMessages([u("1", "CS0012345"), u("2", "fix?"), u("3", "SLA?")]);
    expect(sink).toHaveLength(0);
    agent.setMessages([u("1", "CS0012345"), u("2", "fix?")]);
    expect(sink).toHaveLength(1);
    expect(sink[0].kind).toBe("history-shrank");
    expect(sink[0].lostUserTexts).toEqual(["SLA?"]);
  });
});
