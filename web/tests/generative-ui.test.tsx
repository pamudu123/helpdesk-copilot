import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentType } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { EvidenceProvider } from "@/components/citations";
import { caseSurfaceOps } from "@/lib/a2ui-fixtures";
import { fixtureEvidence } from "@/lib/fixtures";
import { caseUI, CUSTOM_COMPONENTS, linkCitations } from "@/lib/generative-ui";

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
const fixtureNodes = (caseSurfaceOps[1].updateComponents as { components: Node[] }).components;

/** Renders one catalogue component the way the A2UI renderer does: parsed props + bound props. */
function renderNode(node: Node, extra: Record<string, unknown> = {}) {
  const def = caseUI.components.get(node.component);
  if (!def) throw new Error(`unknown component ${node.component}`);
  const raw: Record<string, unknown> = { ...node };
  delete raw.id;
  delete raw.component;
  const parsed = def.props ? (def.props["~standard"].validate(raw) as { value?: Record<string, unknown>; issues?: unknown }) : { value: raw };
  if (!parsed.value) throw new Error(`invalid props for ${node.component}: ${JSON.stringify(parsed.issues)}`);
  const bound = Object.fromEntries(Object.entries(def.selectors).map(([k, sel]) => [k, sel({}, raw)]));
  const props = { ...parsed.value, ...bound, ...extra };
  const C = def.component as ComponentType<Record<string, unknown>>;
  return render(
    <EvidenceProvider evidence={fixtureEvidence}>
      <C {...props} />
    </EvidenceProvider>,
  );
}

const byName = (name: string) => fixtureNodes.filter((n) => n.component === name);

describe("case-intel catalogue", () => {
  it("registers the custom components", () => {
    for (const name of CUSTOM_COMPONENTS) expect(caseUI.components.has(name)).toBe(true);
  });

  it("every custom component renders from the CS0012345 fixture props", () => {
    const covered = new Set<string>();
    for (const node of fixtureNodes) {
      if (!(CUSTOM_COMPONENTS as readonly string[]).includes(node.component)) continue;
      covered.add(node.component);
      const { container } = renderNode(node);
      // an empty Gaps list intentionally renders nothing
      if (!(node.component === "Gaps" && Array.isArray(node.items) && node.items.length === 0)) {
        expect(container.textContent?.length).toBeGreaterThan(0);
      }
      cleanup();
    }
    renderNode({ id: "d", component: "DraftNote", audience: "L3", text: "Escalation for CS0012345" });
    covered.add("DraftNote");
    expect(screen.getByLabelText("Draft text")).toBeTruthy();
    cleanup();
    renderNode({ id: "c", component: "CaseCompare", left: { number: "CS0012345", unavailable: true }, right: { number: "CS0011902", unavailable: true } });
    covered.add("CaseCompare");
    expect([...covered].sort()).toEqual([...CUSTOM_COMPONENTS].sort());
  });

  it("CaseSummary links the case and its citation", () => {
    renderNode(byName("CaseSummary")[0]);
    expect(screen.getByText("CS0012345").getAttribute("href")).toBe("/records/servicenow/CS0012345");
    expect(screen.getByText("[1]").getAttribute("href")).toBe("/records/servicenow/CS0012345");
  });

  it("IssueCard links its issue_key and shows the link label", () => {
    renderNode(byName("IssueCard")[0]);
    expect(screen.getByText("PORT-4821").getAttribute("href")).toBe("/records/jira/PORT-4821");
    expect(screen.getByText("verified link")).toBeTruthy();
    expect(screen.getByText(/release 2026-12-15/)).toBeTruthy();
    expect(screen.queryByText("Confirm")).toBeNull(); // verified links are not reviewable
  });

  it("IssueCard Confirm/Reject calls the reviewLink function", async () => {
    const onReviewLink = vi.fn(async () => ({ ok: true, result: null }));
    renderNode(byName("IssueCard")[1], { onReviewLink });
    fireEvent.click(screen.getByText("Confirm"));
    await screen.findByText("you confirmed this link");
    expect(onReviewLink).toHaveBeenCalledWith({ link_id: 102, decision: "confirmed" });
  });

  it("IssueCard falls back to the review API when no function is bound", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    renderNode(byName("IssueCard")[1]);
    fireEvent.click(screen.getByText("Reject"));
    await screen.findByText("you rejected this link");
    expect(fetchMock).toHaveBeenCalledWith("/api/links/102/review", expect.objectContaining({ method: "POST" }));
  });

  it("DocumentCard uses doc_id for the record link", () => {
    renderNode(byName("DocumentCard")[0]);
    expect(screen.getByText("DOC-0042").getAttribute("href")).toBe("/records/sharepoint/DOC-0042");
    expect(screen.getByText("applies to Portal 8.x")).toBeTruthy();
  });

  it("SimilarCases: redacted item has no link even if an id slips through", () => {
    const node = structuredClone(byName("SimilarCases")[0]);
    (node.items as Record<string, unknown>[])[2].id = "CS0099999";
    renderNode(node);
    expect(screen.getByText("CS0011902").tagName).toBe("A");
    expect(screen.getByText("other customer — resolution only")).toBeTruthy();
    expect(screen.queryByText("CS0099999")).toBeNull();
    expect(document.querySelector('a[href*="CS0099999"]')).toBeNull();
  });

  it("Hypothesis renders inline [n] in support items as links", () => {
    renderNode(byName("Hypothesis")[0]);
    const card = screen.getByTestId("card-hypotheses");
    expect(within(card).getByText("hypothesis")).toBeTruthy();
    const links = within(card).getAllByText("[1]").filter((e) => e.tagName === "A");
    expect(links.length).toBeGreaterThanOrEqual(2);
  });

  it("Gaps with no items renders nothing", () => {
    renderNode({ id: "g", component: "Gaps", items: [] });
    expect(screen.queryByTestId("card-gaps")).toBeNull();
  });

  it("Gaps with items lists them", () => {
    renderNode({ id: "g", component: "Gaps", items: ["SharePoint did not respond."] });
    expect(within(screen.getByTestId("card-gaps")).getByText(/SharePoint did not respond/)).toBeTruthy();
  });
});

describe("Text / Markdown overrides", () => {
  it("linkCitations turns known [n] into record links and leaves unknown ones as text", () => {
    const md = linkCitations("Fix [2], unknown [42], link [x](/a).", fixtureEvidence);
    expect(md).toContain('[\\[2\\]](/records/jira/PORT-4821 "cite:2")');
    expect(md).toContain("\\[42\\]");
    expect(md).toContain("[x](/a)");
  });

  it("Text override renders [n] as a citation link", () => {
    renderNode(fixtureNodes.find((n) => n.id === "intro")!);
    const a = screen.getByText("[2]");
    expect(a.tagName).toBe("A");
    expect(a.getAttribute("href")).toBe("/records/jira/PORT-4821");
    expect(a.className).toContain("cite");
  });

  it("Markdown override renders block markdown with citations", () => {
    renderNode({ id: "m", component: "Markdown", text: "1. Extend the idle timeout [3]\n2. Retest" });
    expect(screen.getByText("[3]").getAttribute("href")).toBe("/records/sharepoint/DOC-0042");
    expect(document.querySelectorAll("ol li")).toHaveLength(2);
  });
});
