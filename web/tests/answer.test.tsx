import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { AnswerView } from "@/components/answer/AnswerView";
import { EvidenceProvider } from "@/components/citations";
import { ScopeForm } from "@/components/ScopeForm";
import { fixtureCaseAnswer, fixtureDeniedAnswer, fixtureEvidence, fixtureScope } from "@/lib/fixtures";
import { askScopeParams, showAnswerParams } from "@/lib/schemas";

beforeAll(() => {
  // recharts' ResponsiveContainer needs ResizeObserver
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

function renderAnswer(answer = fixtureCaseAnswer) {
  return render(
    <EvidenceProvider evidence={fixtureEvidence}>
      <AnswerView answer={answer} />
    </EvidenceProvider>,
  );
}

describe("AnswerView (CS0012345 fixture, TSD 4.3)", () => {
  it("fixtures are valid frontend tool arguments", () => {
    expect(showAnswerParams.safeParse({ answer: fixtureCaseAnswer }).success).toBe(true);
    expect(showAnswerParams.safeParse({ answer: fixtureDeniedAnswer }).success).toBe(true);
    expect(askScopeParams.safeParse(fixtureScope).success).toBe(true);
  });

  it("renders every section in template order", () => {
    renderAnswer();
    const ids = Array.from(document.querySelectorAll("[data-testid^='card-']")).map((e) => e.getAttribute("data-testid"));
    expect(ids).toEqual([
      "card-summary",
      "card-timeline",
      "card-engineering",
      "card-knowledge",
      "card-similar",
      "card-hypotheses",
      "card-next-steps",
      "card-table",
      "card-chart",
      "card-draft",
    ]);
  });

  it("summary shows the case facts with a citation link", () => {
    renderAnswer();
    const card = screen.getByTestId("card-summary");
    expect(within(card).getByText("CS0012345").getAttribute("href")).toBe("/records/servicenow/CS0012345");
    expect(within(card).getByText("P2")).toBeTruthy();
    expect(within(card).getByText("In Progress")).toBeTruthy();
    expect(within(card).getByText(/Halcyon Health · Portal 8.2.1/)).toBeTruthy();
    expect(within(card).getByText("[1]").getAttribute("href")).toBe("/records/servicenow/CS0012345");
  });

  it("timeline lines are each cited", () => {
    renderAnswer();
    const card = screen.getByTestId("card-timeline");
    expect(within(card).getAllByRole("listitem")).toHaveLength(3);
    expect(within(card).getAllByText("[1]")).toHaveLength(3);
  });

  it("engineering shows verified/inferred badges and review buttons", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ link_id: 102, status: "rejected" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    renderAnswer();
    const card = screen.getByTestId("card-engineering");
    expect(within(card).getByText("verified link")).toBeTruthy();
    expect(within(card).getByText("inferred link")).toBeTruthy();
    expect(within(card).getByText(/fix in 8.2.3/)).toBeTruthy();
    const rejects = within(card).getAllByText("Reject");
    fireEvent.click(rejects[1]);
    await screen.findByText("you rejected this link");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/links/102/review",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ decision: "rejected" }) }),
    );
  });

  it("knowledge states version applicability", () => {
    renderAnswer();
    const card = screen.getByTestId("card-knowledge");
    expect(within(card).getByText("DOC-0042").getAttribute("href")).toBe("/records/sharepoint/DOC-0042");
    expect(within(card).getByText("applies to Portal 8.x")).toBeTruthy();
  });

  it("marks redacted similar cases as other customer, resolution only", () => {
    renderAnswer();
    const card = screen.getByTestId("card-similar");
    expect(within(card).getByText("other customer — resolution only")).toBeTruthy();
    expect(within(card).getByText("CS0011902").tagName).toBe("A");
  });

  it("labels hypotheses and shows support and against", () => {
    renderAnswer();
    const card = screen.getByTestId("card-hypotheses");
    expect(within(card).getByText("hypothesis")).toBeTruthy();
    expect(within(card).getByText(/Explicit reference/)).toBeTruthy();
    expect(within(card).getByText(/identity provider differs/)).toBeTruthy();
  });

  it("next steps are numbered and cited", () => {
    renderAnswer();
    const card = screen.getByTestId("card-next-steps");
    expect(within(card).getAllByRole("listitem")).toHaveLength(3);
    expect(within(card).getByText("[3]").getAttribute("href")).toBe("/records/sharepoint/DOC-0042");
  });

  it("draft is editable and says nothing is sent", () => {
    renderAnswer();
    const card = screen.getByTestId("card-draft");
    const ta = within(card).getByLabelText("Draft text") as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: "edited" } });
    expect(ta.value).toBe("edited");
    expect(within(card).getByText(/nothing is sent/)).toBeTruthy();
    expect(within(card).getByText("Copy")).toBeTruthy();
  });

  it("table renders rows with formatted numbers", () => {
    renderAnswer();
    const card = screen.getByTestId("card-table");
    expect(within(card).getByText("2,950")).toBeTruthy();
    expect(within(card).getByText("8.0%")).toBeTruthy();
  });

  it("gaps section is hidden when nothing is missing", () => {
    renderAnswer();
    expect(screen.queryByTestId("card-gaps")).toBeNull();
  });

  it("denied/down answer keeps empty sections visible and lists gaps", () => {
    renderAnswer(fixtureDeniedAnswer);
    expect(within(screen.getByTestId("card-engineering")).getByText(/No linked engineering/)).toBeTruthy();
    expect(within(screen.getByTestId("card-knowledge")).getByText(/No applicable documents/)).toBeTruthy();
    const gaps = screen.getByTestId("card-gaps");
    expect(within(gaps).getByText(/SEC-207/)).toBeTruthy();
    expect(within(gaps).getByText(/SharePoint did not respond/)).toBeTruthy();
  });
});

describe("ScopeForm (ask_scope)", () => {
  it("returns the chosen values keyed by field name", () => {
    const onSubmit = vi.fn();
    render(<ScopeForm args={fixtureScope} onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Product"), { target: { value: "Portal" } });
    fireEvent.click(screen.getByText("Continue"));
    expect(onSubmit).toHaveBeenCalledWith({ assignment_group: "All my groups", product: "Portal", quarter: "Q3 2026" });
  });
});
