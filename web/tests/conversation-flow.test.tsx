// Regression for the lead's live report: case → follow-up chip → SLA question → A2UI scope Form →
// Continue. Every action must start exactly ONE agent run that carries the whole thread, and the
// chat must keep every turn after the last run finishes (it once showed only turns 1–2).
//
// The real Workspace (provider, generativeUI catalogue, CopilotChat) runs against an in-browser
// agent that behaves like the LangGraph agent: A2UI surfaces arrive as generative-ui activity
// events, and each run ends with a MESSAGES_SNAPSHOT of the checkpoint (no activity messages).
import { AbstractAgent, type BaseEvent, type Message, type RunAgentInput } from "@ag-ui/client";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Observable } from "rxjs";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { Workspace } from "@/components/Workspace";

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  globalThis.IntersectionObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  } as unknown as typeof IntersectionObserver;
  window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;
  Element.prototype.scrollTo ??= function () {};
  Element.prototype.scrollIntoView ??= function () {};
});
afterEach(cleanup);

type Op = Record<string, unknown>;
const column = (sid: string, children: Op[]): Op[] => [
  { version: "1.0", createSurface: { surfaceId: sid, components: [{ id: "root", component: "Column", children: children.map((c) => c.id) }] } },
  { version: "1.0", updateComponents: { surfaceId: sid, components: children } },
];
const gaps = { id: "gaps", component: "Gaps", items: [] };

function surfaceFor(text: string, n: number): { sid: string; ops: Op[] } {
  if (/SLA for cases opened/.test(text)) {
    return { sid: `sla-${n}`, ops: column(`sla-${n}`, [{ id: "h", component: "Title", text: "Q3 2026: 236 breached Portal cases" }, gaps]) };
  }
  if (/breached SLA/.test(text)) {
    const sid = `scope-${n}`;
    return {
      sid,
      ops: [
        { version: "1.0", createSurface: { surfaceId: sid, dataModel: { form: { product: "All products" } }, components: [
          { id: "root", component: "Form", children: ["product", "go"],
            onSubmit: { event: { name: "scope", userMessage: "What breached SLA for cases opened in Q3 2026 in the selected scope?",
              context: { product: { "@path": "/form/product" } } } } }] } },
        { version: "1.0", updateComponents: { surfaceId: sid, components: [
          { id: "product", component: "Select", label: "Product", options: ["All products", "Portal"], value: { "@path": "/form/product" } },
          { id: "go", component: "Button", label: "Continue", variant: "primary", submit: true }] } },
      ],
    };
  }
  if (/PORT-4821/.test(text)) {
    return { sid: `fix-${n}`, ops: column(`fix-${n}`, [{ id: "t", component: "Text", text: "Fix ships in 8.2.3" }, gaps]) };
  }
  return {
    sid: `case-${n}`,
    ops: column(`case-${n}`, [
      { id: "t", component: "Text", text: "Case CS0012345 summary" },
      gaps,
      { id: "f", component: "FollowUp", items: [{ label: "Fix date", message: "When is the fix for PORT-4821 expected to ship?" }] },
    ]),
  };
}

/** Behaves like the LangGraph AG-UI agent: checkpoint history + MESSAGES_SNAPSHOT at the end. */
class ScriptedAgent extends AbstractAgent {
  inputs: RunAgentInput[] = [];
  checkpoint: Message[] = [];

  run(input: RunAgentInput): Observable<BaseEvent> {
    this.inputs.push(input);
    const n = this.inputs.length;
    const known = new Set(this.checkpoint.map((m) => m.id));
    for (const m of input.messages) if (!known.has(m.id) && m.role !== "activity" && m.role !== "reasoning") this.checkpoint.push(m);
    const lastUser = [...input.messages].reverse().find((m) => m.role === "user");
    const { sid, ops } = surfaceFor(String(lastUser?.content ?? ""), n);
    const reply: Message = { id: `a${n}`, role: "assistant", content: `answer ${n}` };
    this.checkpoint.push(reply);
    const events = [
      { type: "RUN_STARTED", threadId: input.threadId, runId: input.runId },
      { type: "TEXT_MESSAGE_START", messageId: reply.id, role: "assistant" },
      { type: "TEXT_MESSAGE_CONTENT", messageId: reply.id, delta: `answer ${n}` },
      { type: "TEXT_MESSAGE_END", messageId: reply.id },
      { type: "ACTIVITY_SNAPSHOT", messageId: `genui:${sid}`, activityType: "generative-ui-surface", replace: true,
        content: { surfaceId: sid, target: "chat", catalogId: "case-intel", operations: ops, status: "ready", rejected: [] } },
      // a reasoning step like the real model's ("Thought for…"), which the chat must not list
      { type: "MESSAGES_SNAPSHOT", messages: [...this.checkpoint.slice(0, -1), { id: `r${n}`, role: "reasoning", content: "thinking" }, reply] },
      { type: "RUN_FINISHED", threadId: input.threadId, runId: input.runId },
    ] as unknown as BaseEvent[];
    return new Observable<BaseEvent>((sub) => {
      const t = setTimeout(() => {
        for (const e of events) sub.next(e);
        sub.complete();
      }, 5);
      return () => clearTimeout(t);
    });
  }

  clone(): ScriptedAgent {
    return this; // keep one recorder for the test
  }
}

const userTexts = (input: RunAgentInput) => input.messages.filter((m) => m.role === "user").map((m) => String(m.content));

describe("conversation flow with A2UI follow-ups and a scope form", () => {
  it("starts exactly one run per action and keeps every turn", async () => {
    const agent = new ScriptedAgent({ agentId: "case_intel" });
    render(<Workspace localAgents={{ case_intel: agent }} />);

    // 1. example chip
    fireEvent.click(await screen.findByRole("button", { name: "CS0012345" }));
    await screen.findByText("Case CS0012345 summary");
    await waitFor(() => expect(agent.isRunning).toBe(false));
    expect(agent.inputs).toHaveLength(1);

    // 2. follow-up chip (standard FollowUp)
    fireEvent.click(await screen.findByRole("button", { name: /Fix date/ }));
    await screen.findByText("Fix ships in 8.2.3");
    await waitFor(() => expect(agent.isRunning).toBe(false));
    expect(agent.inputs).toHaveLength(2);
    expect(userTexts(agent.inputs[1])).toEqual(["CS0012345", "When is the fix for PORT-4821 expected to ship?"]);

    // 3. typed question
    const box = screen.getByPlaceholderText(/Type a case ID/);
    fireEvent.change(box, { target: { value: "What breached SLA last quarter?" } });
    fireEvent.keyDown(box, { key: "Enter", code: "Enter" });
    const select = (await screen.findByRole("combobox")) as HTMLSelectElement;
    await waitFor(() => expect(agent.isRunning).toBe(false));
    expect(agent.inputs).toHaveLength(3);

    // 4. scope form submit
    fireEvent.change(select, { target: { value: "Portal" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    });
    await screen.findByText("Q3 2026: 236 breached Portal cases");
    await waitFor(() => expect(agent.isRunning).toBe(false));
    await new Promise((r) => setTimeout(r, 50));
    expect(agent.inputs).toHaveLength(4); // exactly one run for the submit
    const submitted = userTexts(agent.inputs[3]);
    expect(submitted.slice(0, 3)).toEqual(["CS0012345", "When is the fix for PORT-4821 expected to ship?", "What breached SLA last quarter?"]);
    expect(submitted[3]).toMatch(/selected scope\?[\s\S]*Portal/);

    // every turn is still on screen after the last run
    for (const t of ["Case CS0012345 summary", "Fix ships in 8.2.3", "What breached SLA last quarter?", "Q3 2026: 236 breached Portal cases"]) {
      expect(screen.getAllByText(t).length).toBeGreaterThan(0);
    }
    expect(screen.getByRole("button", { name: "Continue" })).toBeTruthy();

    // follow-up chips belong to the latest answer only: the first answer's pills are in an older turn
    const turns = screen.getAllByTestId("chat-turn");
    expect(turns.length).toBeGreaterThanOrEqual(4);
    expect(turns.filter((t) => t.dataset.latest === "true")).toHaveLength(1);
    expect(screen.getByRole("button", { name: /Fix date/ }).closest("[data-testid=chat-turn]")?.getAttribute("data-latest")).toBe("false");
    // every finished answer shows how long it took
    expect(screen.getAllByTestId("answer-time").map((e) => e.textContent)).toEqual(
      expect.arrayContaining([expect.stringMatching(/^Answered in \d/)]),
    );
    expect(screen.getAllByTestId("answer-time").length).toBe(4);
    // reasoning steps are not listed in the chat
    expect(screen.queryByText(/Thought for/)).toBeNull();

    // the dev run trace saw four runs and never a shrinking history
    const trace = (window as unknown as { __ciRunTrace: { kind: string }[] }).__ciRunTrace;
    // 4 runs plus the initial thread connect (explicit threadId), which AG-UI also reports as a run start.
    // agent.inputs above is the authoritative count of real runs.
    expect(trace.filter((e) => e.kind === "run-start").length).toBeLessThanOrEqual(5);
    expect(trace.filter((e) => e.kind === "history-shrank")).toHaveLength(0);
  });
});
