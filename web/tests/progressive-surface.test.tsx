// Progressive answers: the agent forwards a render_ui call one checked component at a time
// (agent/agui.py + agent/a2ui.py RenderStream). The CopilotKit runtime turns each complete
// operation into an ACTIVITY_SNAPSHOT / ACTIVITY_DELTA. This checks that the chat shows the first
// card while the rest of the answer is still on its way: a root Column that lists children which
// have not arrived yet, one updateComponents per component, "Rendering answer…" until the end,
// and Gaps last.
import { AbstractAgent, type BaseEvent, type RunAgentInput } from "@ag-ui/client";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

const SID = "case-1";
const uc = (component: Record<string, unknown>) => ({ version: "1.0", updateComponents: { surfaceId: SID, components: [component] } });
const OPS = {
  create: { version: "1.0", createSurface: { surfaceId: SID } },
  root: uc({ id: "root", component: "Column", children: ["t1", "t2", "gaps"] }),
  first: uc({ id: "t1", component: "Text", text: "First card: CS0012345 is In Progress" }),
  second: uc({ id: "t2", component: "Text", text: "Second card: PORT-4821 ships in 8.2.3" }),
  gaps: uc({ id: "gaps", component: "Gaps", items: ["Citation check: removed [9]"] }),
};
const MSG = `genui:${SID}`;

/** Emits the first two cards, then waits for `release()` before sending the rest. */
class ProgressiveAgent extends AbstractAgent {
  release: () => void = () => {};

  run(input: RunAgentInput): Observable<BaseEvent> {
    const head = [
      { type: "RUN_STARTED", threadId: input.threadId, runId: input.runId },
      { type: "ACTIVITY_SNAPSHOT", messageId: MSG, activityType: "generative-ui-surface", replace: true,
        content: { surfaceId: SID, target: "chat", catalogId: "case-intel", operations: [OPS.create], status: "streaming", rejected: [] } },
      { type: "ACTIVITY_DELTA", messageId: MSG, activityType: "generative-ui-surface", patch: [{ op: "add", path: "/operations/-", value: OPS.root }] },
      { type: "ACTIVITY_DELTA", messageId: MSG, activityType: "generative-ui-surface", patch: [{ op: "add", path: "/operations/-", value: OPS.first }] },
    ];
    const tail = [
      { type: "ACTIVITY_DELTA", messageId: MSG, activityType: "generative-ui-surface", patch: [{ op: "add", path: "/operations/-", value: OPS.second }] },
      { type: "ACTIVITY_DELTA", messageId: MSG, activityType: "generative-ui-surface", patch: [{ op: "add", path: "/operations/-", value: OPS.gaps }] },
      { type: "ACTIVITY_DELTA", messageId: MSG, activityType: "generative-ui-surface", patch: [{ op: "replace", path: "/status", value: "ready" }] },
      { type: "RUN_FINISHED", threadId: input.threadId, runId: input.runId },
    ];
    return new Observable<BaseEvent>((sub) => {
      const t = setTimeout(() => head.forEach((e) => sub.next(e as unknown as BaseEvent)), 5);
      this.release = () => {
        tail.forEach((e) => sub.next(e as unknown as BaseEvent));
        sub.complete();
      };
      return () => clearTimeout(t);
    });
  }

  clone(): ProgressiveAgent {
    return this;
  }
}

describe("progressive answer surface", () => {
  it("shows the first checked card before the rest of the answer arrives", async () => {
    const agent = new ProgressiveAgent({ agentId: "case_intel" });
    render(<Workspace localAgents={{ case_intel: agent }} />);
    fireEvent.click(await screen.findByRole("button", { name: "CS0012345" }));

    await screen.findByText("First card: CS0012345 is In Progress");
    expect(screen.queryByText("Second card: PORT-4821 ships in 8.2.3")).toBeNull();
    expect(screen.queryByText("Citation check: removed [9]")).toBeNull();
    expect(screen.getByText("Rendering answer…")).toBeTruthy();

    agent.release();
    await screen.findByText("Second card: PORT-4821 ships in 8.2.3");
    await screen.findByText(/Citation check: removed/);
    await waitFor(() => expect(screen.queryByText("Rendering answer…")).toBeNull());
  });
});
