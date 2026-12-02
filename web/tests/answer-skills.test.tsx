// Answer features: DraftNote tone/kind/copy/rewrite chips, CaseCompare, Hypothesis.ruled_out.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentType } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { EvidenceProvider } from "@/components/citations";
import { compareDeniedSurfaceOps, compareSurfaceOps, draftSurfaceOps, ruleOutSurfaceOps } from "@/lib/a2ui-fixtures";
import { fixtureEvidence } from "@/lib/fixtures";
import { caseCompareProps, caseUI, draftNoteProps, hypothesisProps } from "@/lib/generative-ui";

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

type Node = { id: string; component: string } & Record<string, unknown>;
const nodesOf = (ops: Record<string, unknown>[]) => (ops[1].updateComponents as { components: Node[] }).components;
const node = (ops: Record<string, unknown>[], component: string) => nodesOf(ops).find((n) => n.component === component)!;

/** Renders one catalogue component the way the A2UI renderer does: schema-validated props. */
function renderNode(n: Node, extra: Record<string, unknown> = {}) {
  const def = caseUI.components.get(n.component);
  if (!def) throw new Error(`unknown component ${n.component}`);
  const raw: Record<string, unknown> = { ...n };
  delete raw.id;
  delete raw.component;
  const parsed = def.props!["~standard"].validate(raw) as { value?: Record<string, unknown>; issues?: unknown };
  if (!parsed.value) throw new Error(`invalid props for ${n.component}: ${JSON.stringify(parsed.issues)}`);
  const C = def.component as ComponentType<Record<string, unknown>>;
  return render(
    <EvidenceProvider evidence={fixtureEvidence}>
      <C {...parsed.value} {...extra} />
    </EvidenceProvider>,
  );
}

describe("fixtures match the catalogue schemas", () => {
  it("every new fixture component validates", () => {
    expect(caseCompareProps.safeParse(node(compareSurfaceOps, "CaseCompare")).success).toBe(true);
    expect(caseCompareProps.safeParse(node(compareDeniedSurfaceOps, "CaseCompare")).success).toBe(true);
    expect(draftNoteProps.safeParse(node(draftSurfaceOps, "DraftNote")).success).toBe(true);
    expect(hypothesisProps.safeParse(node(ruleOutSurfaceOps, "Hypothesis")).success).toBe(true);
    expect(draftNoteProps.safeParse({ audience: "L3", text: "x", tone: "shouty" }).success).toBe(false);
  });

  it("the model sees the new props in the manifest", () => {
    const m = JSON.stringify(caseUI.manifestComponents);
    for (const s of ["CaseCompare", "ruled_out", "customer_update", "friendly", "case_number", "unavailable"]) expect(m).toContain(s);
  });
});

describe("DraftNote", () => {
  const draft = node(draftSurfaceOps, "DraftNote");

  it("shows kind, tone, customer-facing marker and the editable text", () => {
    renderNode(draft);
    const card = screen.getByTestId("card-draft");
    expect(within(card).getByText(/Customer update · for Halcyon Health/)).toBeTruthy();
    expect(within(card).getByText("formal")).toBeTruthy();
    expect(within(card).getByText("customer-facing")).toBeTruthy();
    const box = screen.getByLabelText("Draft text") as HTMLTextAreaElement;
    expect(box.value).toContain("A fix is planned in Portal 8.2.3");
    fireEvent.change(box, { target: { value: "My own edit" } });
    expect(box.value).toBe("My own edit");
    expect(screen.getByText(/nothing is sent or written/)).toBeTruthy();
  });

  it("Copy puts the (edited) text on the clipboard", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderNode(draft);
    fireEvent.change(screen.getByLabelText("Draft text"), { target: { value: "Edited draft" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    });
    expect(writeText).toHaveBeenCalledWith("Edited draft");
    expect(screen.getByRole("button", { name: "Copied" })).toBeTruthy();
  });

  it("tone chips send a rewrite follow-up, skipping the current tone", () => {
    const onRewrite = vi.fn();
    renderNode(draft, { onRewrite });
    const chips = within(screen.getByLabelText("Rewrite in another tone")).getAllByRole("button").map((b) => b.textContent);
    expect(chips).toEqual(["Shorter", "Friendlier"]); // current tone is formal
    fireEvent.click(screen.getByRole("button", { name: "Shorter" }));
    expect(onRewrite).toHaveBeenCalledWith("Rewrite the draft for CS0012345 more briefly");
  });

  it("without a runtime or handler there are no chips; plain drafts still render", () => {
    renderNode({ id: "d", component: "DraftNote", audience: "L3", text: "Escalation" });
    expect(screen.queryByLabelText("Rewrite in another tone")).toBeNull();
    expect(screen.queryByText("customer-facing")).toBeNull();
  });

  it("follows the streamed text until the user edits it", () => {
    const { rerender } = renderNode({ id: "d", component: "DraftNote", audience: "L3", text: "Esc" });
    const C = caseUI.components.get("DraftNote")!.component as ComponentType<Record<string, unknown>>;
    rerender(
      <EvidenceProvider evidence={fixtureEvidence}>
        <C audience="L3" text="Escalation for CS0012345" />
      </EvidenceProvider>,
    );
    expect((screen.getByLabelText("Draft text") as HTMLTextAreaElement).value).toBe("Escalation for CS0012345");
  });
});

describe("CaseCompare", () => {
  it("shows both cases side by side with links, symptoms, shared and different", () => {
    renderNode(node(compareSurfaceOps, "CaseCompare"));
    const left = screen.getByTestId("compare-left");
    const right = screen.getByTestId("compare-right");
    expect(within(left).getByText("CS0012345").getAttribute("href")).toBe("/records/servicenow/CS0012345");
    expect(within(left).getByText("PORT-4821").getAttribute("href")).toBe("/records/jira/PORT-4821");
    expect(within(right).getByText("Resolution:")).toBeTruthy();
    expect(screen.getByText("Shared")).toBeTruthy();
    expect(screen.getByText("Different")).toBeTruthy();
    expect(within(right).getAllByText("[4]")[0].getAttribute("href")).toBe("/records/servicenow/CS0011902");
  });

  it("an inaccessible case shows only 'not found or you do not have access'", () => {
    renderNode(node(compareDeniedSurfaceOps, "CaseCompare"));
    const right = screen.getByTestId("compare-right");
    expect(within(right).getByText("CS0012477")).toBeTruthy();
    expect(within(right).getByText(/not found or you do not have access/i)).toBeTruthy();
    expect(within(right).queryByRole("link")).toBeNull();
    expect(screen.queryByText("Shared")).toBeNull();
    expect(screen.getByText(/Only cases you can open are compared/)).toBeTruthy();
  });
});

describe("Hypothesis ruled_out", () => {
  it("renders ruled-out causes struck through", () => {
    renderNode(node(ruleOutSurfaceOps, "Hypothesis"));
    const box = screen.getByTestId("ruled-out");
    const item = within(box).getByText(/PORT-4821 \(ruled out by you\)/);
    expect(item.closest("s")).toBeTruthy();
  });

  it("no ruled_out section when nothing was excluded", () => {
    renderNode({ id: "h", component: "Hypothesis", statement: "x", support: [], against: [], cites: [] });
    expect(screen.queryByTestId("ruled-out")).toBeNull();
  });
});
