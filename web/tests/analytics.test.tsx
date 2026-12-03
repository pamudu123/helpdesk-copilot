import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ComponentType } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { AnswerActions } from "@/components/analytics/AnswerActions";
import { DashboardView, type DashboardData } from "@/components/analytics/DashboardView";
import { DrillChart, TrendChart } from "@/components/analytics/DrillChart";
import { DrillFnContext, type DrillFn } from "@/components/analytics/DrillPanel";
import { describeFilters, filtersFor, tablesFromElement, toCsv, type DrillPage } from "@/lib/drill";
import { ANALYTICS_COMPONENTS, caseUI } from "@/lib/generative-ui";

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const page = (ids: string[], total: number, next: string | null = null): DrillPage => ({
  items: ids.map((id) => ({ id, title: `Case ${id}`, url: `/records/servicenow/${id}`, fields: { priority: "P2", state: "Closed", opened_at: "2026-08-03T10:00:00Z", sla_breached: true } })),
  total,
  next_cursor: next,
});

function withDrill(ui: React.ReactNode, fn: DrillFn) {
  return render(<DrillFnContext.Provider value={fn}>{ui}</DrillFnContext.Provider>);
}

const Q3 = { opened_after: "2026-07-01", opened_before: "2026-10-01" };

describe("drill filters", () => {
  const spec = { filters: Q3, groupBy: "product" as const, seriesFilters: { breached: { sla_breached: true } } };
  it("adds the clicked category and the series filter to the base filters", () => {
    expect(filtersFor(spec, "Portal", "breached")).toEqual({ ...Q3, product: "Portal", sla_breached: true });
    expect(filtersFor(spec, "Portal", "cases")).toEqual({ ...Q3, product: "Portal" });
  });
  it("uses categoryFilters for renamed slices and refuses categories it cannot map", () => {
    const donut = { filters: { ...Q3, product: "Portal" }, categoryFilters: { Breached: { sla_breached: true }, Met: { sla_breached: false } } };
    expect(filtersFor(donut, "Breached", "cases")).toEqual({ ...Q3, product: "Portal", sla_breached: true });
    expect(filtersFor(donut, "Unknown", "cases")).toBeNull();
    expect(filtersFor(undefined, "Portal")).toBeNull();
  });
  it("describes filters in words", () => {
    expect(describeFilters({ ...Q3, product: "Portal", sla_breached: true })).toBe("Product Portal · SLA breached · opened 2026-07-01 – 2026-10-01");
  });
});

describe("CSV export", () => {
  it("quotes, escapes and neutralises formulas", () => {
    expect(toCsv(["Product", "Note"], [["Portal", 'say "hi", ok'], ["=HYPERLINK(1)", -3]])).toBe(
      'Product,Note\r\nPortal,"say ""hi"", ok"\r\n"\'=HYPERLINK(1)",-3\r\n',
    );
  });
  it("reads rendered tables", () => {
    const div = document.createElement("div");
    div.innerHTML = "<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>";
    expect(tablesFromElement(div)).toEqual([{ columns: ["A", "B"], rows: [["1", "2"]] }]);
  });
});

describe("DrillChart", () => {
  const props = {
    chartType: "bar" as const,
    title: "Q3 2026 by product",
    xKey: "product",
    data: [
      { product: "Portal", cases: 30, breached: 7 },
      { product: "Billing", cases: 20, breached: 2 },
    ],
    series: [{ key: "cases", label: "Cases" }, { key: "breached", label: "Breached" }],
    drill: { filters: Q3, groupBy: "product" as const, seriesFilters: { breached: { sla_breached: true } } },
  };

  it("lists the exact cases behind Portal · Breached, with record links and paging", async () => {
    const fn = vi.fn<DrillFn>(async ({ cursor }) => (cursor ? page(["CS7"], 7) : page(["CS1", "CS2", "CS3", "CS4", "CS5", "CS6"], 7, "c1")));
    withDrill(<DrillChart {...props} />, fn);
    fireEvent.click(within(screen.getByTestId("drill-chips")).getByText("Portal · Breached"));
    expect(fn).toHaveBeenCalledWith({ filters: { ...Q3, product: "Portal", sla_breached: true }, limit: 25 });
    const panel = await screen.findByTestId("drill-panel");
    await waitFor(() => expect(within(panel).getByText("CS1").getAttribute("href")).toBe("/records/servicenow/CS1"));
    expect(within(panel).getByText(/7 cases · Portal · Breached/)).toBeTruthy();
    fireEvent.click(within(panel).getByText(/Load more/));
    await waitFor(() => expect(within(panel).getByText("CS7")).toBeTruthy());
    expect(fn).toHaveBeenLastCalledWith({ filters: { ...Q3, product: "Portal", sla_breached: true }, cursor: "c1", limit: 25 });
  });

  it("shows an error from the source and no chips without a drill spec", async () => {
    withDrill(<DrillChart {...props} />, async () => {
      throw new Error("servicenow is currently unavailable");
    });
    fireEvent.click(screen.getByText("Billing · Cases"));
    expect(await screen.findByText("servicenow is currently unavailable")).toBeTruthy();
    cleanup();
    render(<DrillChart {...props} drill={undefined} />);
    expect(screen.queryByTestId("drill-chips")).toBeNull();
  });

  it("pie slices drill by their category filter", async () => {
    const fn = vi.fn<DrillFn>(async () => page(["CS1"], 1));
    withDrill(
      <DrillChart chartType="donut" xKey="status" data={[{ status: "Breached", cases: 7 }, { status: "Met", cases: 23 }]} series={["cases"]}
        drill={{ filters: { ...Q3, product: "Portal" }, categoryFilters: { Breached: { sla_breached: true }, Met: { sla_breached: false } } }} />,
      fn,
    );
    fireEvent.click(screen.getByText("Met"));
    expect(fn.mock.calls[0][0].filters).toEqual({ ...Q3, product: "Portal", sla_breached: false });
  });
});

describe("TrendChart", () => {
  it("offers the spike buckets and drills by month", async () => {
    const fn = vi.fn<DrillFn>(async () => page(["CS9"], 1));
    withDrill(
      <TrendChart bucket="month" title="Portal login cases per month"
        points={[{ bucket: "2026-07", count: 2 }, { bucket: "2026-08", count: 9, spike: true, threshold: 4 }, { bucket: "2026-09", count: 3 }]}
        releases={[{ bucket: "2026-08", label: "PORT 8.2.1" }]} drill={{ filters: { product: "Portal", text: "login OR SSO" } }} />,
      fn,
    );
    fireEvent.click(screen.getByText("2026-08 (9)"));
    expect(fn.mock.calls[0][0].filters).toEqual({ product: "Portal", text: "login OR SSO", month: "2026-08" });
    expect(await screen.findByText("CS9")).toBeTruthy();
  });
});

describe("catalogue", () => {
  it("registers DrillChart, TrendChart and the drillCases browser function", () => {
    for (const n of ANALYTICS_COMPONENTS) expect(caseUI.components.has(n)).toBe(true);
    expect(caseUI.functions.has("drillCases")).toBe(true);
    const def = caseUI.components.get("DrillChart")!;
    const ok = def.props!["~standard"].validate({
      chartType: "bar", xKey: "product", data: [{ product: "Portal", cases: 1 }], series: [{ key: "cases" }],
      drill: { filters: { sla_breached: true }, groupBy: "product" },
    }) as { value?: unknown };
    expect(ok.value).toBeTruthy();
    const bad = def.props!["~standard"].validate({ chartType: "bar", xKey: "p", data: [], series: [], drill: { groupBy: "colour" } }) as { issues?: unknown[] };
    expect(bad.issues?.length).toBeGreaterThan(0);
    // What the model actually sent in a live run: the tool's echoed filters, unset ones as null.
    const live = def.props!["~standard"].validate({
      chartType: "bar", title: "Portal SLA outcomes", xKey: "outcome", showValueLabels: true, height: 220,
      data: [{ outcome: "Breached", count: 7 }, { outcome: "Met", count: 23 }], series: [{ key: "count", label: "Cases" }],
      drill: { filters: { product: "Portal", state: null, priority: null, sla_breached: null, opened_after: "2026-07-01", opened_before: "2026-10-01", assignment_group: null, customer_id: null },
               categoryFilters: { Breached: { sla_breached: true }, Met: { sla_breached: false } } },
    }) as { value?: { drill: Parameters<typeof filtersFor>[0] } };
    expect(live.value).toBeTruthy();
    expect(filtersFor(live.value!.drill, "Breached", "count")).toEqual({ product: "Portal", ...Q3, sla_breached: true });
    const C = def.component as ComponentType<Record<string, unknown>>;
    render(<C chartType="bar" xKey="product" data={[{ product: "Portal", cases: 1 }]} series={["cases"]} />);
    expect(screen.getByTestId("drill-chart")).toBeTruthy();
  });
});

describe("AnswerActions", () => {
  it("offers CSV only when the answer has a table, and prints just this answer", async () => {
    const created: Blob[] = [];
    vi.spyOn(URL, "createObjectURL").mockImplementation((b) => {
      created.push(b as Blob);
      return "blob:x";
    });
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const print = vi.fn();
    vi.stubGlobal("print", print);
    const { rerender } = render(<AnswerActions name="sla-q3"><p>No table</p></AnswerActions>);
    expect(screen.queryByText("Download CSV")).toBeNull();
    rerender(
      <AnswerActions name="sla-q3">
        <table><thead><tr><th>Product</th><th>Breached</th></tr></thead><tbody><tr><td>Portal</td><td>7</td></tr></tbody></table>
      </AnswerActions>,
    );
    fireEvent.click(await screen.findByText("Download CSV"));
    expect(click).toHaveBeenCalled();
    expect(await created[0].text()).toContain("Product,Breached\r\nPortal,7");
    fireEvent.click(screen.getByText("Save as PDF"));
    expect(print).toHaveBeenCalled();
    expect(document.body.classList.contains("ci-printing")).toBe(true);
    window.dispatchEvent(new Event("afterprint"));
    expect(document.body.classList.contains("ci-printing")).toBe(false);
  });
});

describe("DashboardView", () => {
  const data: DashboardData = {
    user: "Carol", groups: ["Billing Support", "Portal Support"], period: { from: "2026-09-03", to: "2026-12-02", days: 90 }, as_of: "2026-12-02",
    coverage_note: "Counts include only cases you are entitled to see.",
    sla_by_group: { rows: [{ group: "Portal Support", cases: 10, breached: 3, rate: 30, mine: true }], total: 10, breached: 3,
      drill: { filters: {}, groupBy: "assignment_group", seriesFilters: { breached: { sla_breached: true } } } },
    backlog_age: { rows: [{ age: "0-7 days", P1: 1, P2: 0, P3: 0, P4: 0 }], total: 1, series: ["P1", "P2", "P3", "P4"], drill: { filters: {}, categoryFilters: { "0-7 days": { open_only: true, opened_after: "2026-11-26" } } } },
    by_priority: { error: { code: "source_unavailable", message: "ServiceNow is currently unavailable" } },
    top_issues: { rows: [{ issue_key: "PORT-4821", summary: "Refresh token rejected", status: "In Review", fix_versions: ["8.2.3"], cases: 5, verified: 2, open_cases: 3, url: "/records/jira/PORT-4821" }], note: "links" },
  };
  it("renders the four panels, ask links and an unavailable panel", () => {
    render(<DashboardView data={data} days={90} periods={[30, 90]} />);
    expect(screen.getAllByTestId("dashboard-panel")).toHaveLength(4);
    const asks = screen.getAllByText("Ask about this");
    expect(asks[0].getAttribute("href")).toMatch(/^\/\?ask=Which%20assignment%20groups/);
    expect(screen.getByText("PORT-4821").getAttribute("href")).toBe("/records/jira/PORT-4821");
    expect(screen.getByText("ServiceNow is currently unavailable.")).toBeTruthy();
    expect(screen.getByText("Portal Support · Breached")).toBeTruthy();
  });
});
