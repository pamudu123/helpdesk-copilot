import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QueueView } from "@/components/queue/QueueView";
import { WatchButton } from "@/components/WatchButton";
import {
  donutSegments,
  formatHours,
  investigateHref,
  safeAsk,
  slaBarPercent,
  slaLabel,
  type QueueResponse,
  type WatchesResponse,
} from "@/lib/queue";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const QUEUE: QueueResponse = {
  scope: "queue",
  now: "2026-12-02T09:00:00Z",
  user: { display_name: "Alice Martin", groups: ["Portal Support"] },
  total: 2,
  by_priority: { P1: 0, P2: 1, P3: 1, P4: 0 },
  by_level: { high: 1, medium: 0, low: 1 },
  items: [
    {
      number: "CS0012345", title: "Users signed out after session expiry", url: "/records/servicenow/CS0012345",
      customer_id: "CUST-001", customer_name: "Halcyon Health", product: "Portal", version: "8.2.1", priority: "P2",
      state: "In Progress", assignment_group: "Portal Support", assigned_to: "Alice Martin", assigned_to_me: true,
      sla_due_at: "2026-12-02T11:20:00Z", sla_breached: false,
      risk: {
        score: 80, level: "high", hours_left: 2.3, target_hours: 72, hours_since_update: 26.5, last_activity_at: null,
        reasons: [
          { kind: "sla_due", label: "2h left", tone: "red" },
          { kind: "stale", label: "No update for 26h", tone: "amber" },
          { kind: "waiting_on_issue", label: "Waiting on PORT-4821", tone: "violet", issue_key: "PORT-4821", issue_status: "In Review" },
        ],
      },
    },
    {
      number: "CS0012410", title: "Report export slow", url: "/records/servicenow/CS0012410",
      customer_id: "CUST-003", customer_name: "Kestrel Bank", product: "Portal", version: "8.2.1", priority: "P3",
      state: "In Progress", assignment_group: "Portal Support", assigned_to: "Sam O'Neill", assigned_to_me: false,
      sla_due_at: "2026-12-05T08:20:00Z", sla_breached: false,
      risk: { score: 5, level: "low", hours_left: 71, target_hours: 120, hours_since_update: 3, last_activity_at: null, reasons: [] },
    },
  ],
};

const WATCHES: WatchesResponse = {
  total: 1,
  changed: 1,
  items: [
    {
      issue_key: "PORT-4821", url: "/records/jira/PORT-4821", title: "Refresh token rejected after idle timeout",
      available: true, watched_at: "2026-12-02T08:00:00Z", seen_at: "2026-12-02T08:00:00Z",
      seen: { status: "In Review", fix_versions: ["8.2.3"], release_date: "2026-12-15" },
      live: { status: "In Review", fix_versions: ["8.3.0"], release_date: "2027-03-01" },
      changed: true,
      changes: [
        { field: "fix_versions", label: "Fix version", before: "8.2.3", after: "8.3.0" },
        { field: "release_date", label: "Release date", before: "2026-12-15", after: "2027-03-01" },
      ],
    },
  ],
};

describe("queue helpers", () => {
  it("formats durations and SLA labels", () => {
    expect(formatHours(2.3)).toBe("2h");
    expect(formatHours(50)).toBe("2d 2h");
    expect(formatHours(0.4)).toBe("24m");
    expect(slaLabel(2.3)).toBe("2h left");
    expect(slaLabel(-5)).toBe("breached 5h ago");
    expect(slaLabel(null)).toBe("no SLA");
  });

  it("computes bar widths and donut segments", () => {
    expect(slaBarPercent(36, 72)).toBe(50);
    expect(slaBarPercent(-3, 72)).toBe(0);
    expect(slaBarPercent(500, 72)).toBe(100);
    const segs = donutSegments({ P1: 1, P2: 3, P3: 0 }, 100);
    expect(segs.map((s) => s.key)).toEqual(["P1", "P2"]); // zero slices dropped
    expect(segs[0].dash).toBe("25 75");
    expect(segs[1].offset).toBe(-25);
  });

  it("builds the Investigate link and only auto-sends safe text", () => {
    expect(investigateHref("CS0012345")).toBe("/?ask=CS0012345");
    expect(safeAsk(" CS0012345 ")).toBe("CS0012345");
    expect(safeAsk("Which of my cases are at risk?")).toBe("Which of my cases are at risk?");
    expect(safeAsk("<script>alert(1)</script>")).toBeNull();
    expect(safeAsk("x".repeat(201))).toBeNull();
    expect(safeAsk(null)).toBeNull();
  });
});

describe("QueueView", () => {
  it("renders rows by risk with reason badges, charts and Investigate links", () => {
    render(<QueueView queue={QUEUE} watches={WATCHES} />);
    const rows = screen.getAllByTestId(/^queue-row-/).map((r) => r.getAttribute("data-testid"));
    expect(rows).toEqual(["queue-row-CS0012345", "queue-row-CS0012410"]);
    const first = screen.getByTestId("queue-row-CS0012345");
    expect(within(first).getByText("2h left")).toBeTruthy();
    expect(within(first).getByText("No update for 26h")).toBeTruthy();
    expect(within(first).getByText("Waiting on PORT-4821").closest("a")?.getAttribute("href")).toBe("/records/jira/PORT-4821");
    expect(within(first).getByText("assigned to you", { exact: false })).toBeTruthy();
    expect(screen.getByTestId("investigate-CS0012345").getAttribute("href")).toBe("/?ask=CS0012345");
    expect(within(screen.getByTestId("queue-row-CS0012410")).getByText("on track")).toBeTruthy();
    expect(screen.getByTestId("priority-donut").querySelector("svg")?.getAttribute("aria-label")).toContain("P2 1");
    expect(within(screen.getByTestId("sla-bars")).getByText("2h left")).toBeTruthy();
  });

  it("shows watched issues that changed, with before → after", () => {
    render(<QueueView queue={QUEUE} watches={WATCHES} />);
    const row = screen.getByTestId("watch-row-PORT-4821");
    expect(within(row).getByText("Changed since you watched")).toBeTruthy();
    expect(within(row).getByText("8.2.3")).toBeTruthy();
    expect(within(row).getByText("8.3.0")).toBeTruthy();
    expect(within(row).getByText("2027-03-01")).toBeTruthy();
  });

  it("Mark as seen re-snapshots through the API and clears the change", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ watching: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<QueueView queue={QUEUE} watches={WATCHES} />);
    fireEvent.click(screen.getByText("Mark as seen"));
    await waitFor(() => expect(screen.getByText("No change")).toBeTruthy());
    expect(fetchMock).toHaveBeenCalledWith("/api/watches", expect.objectContaining({ method: "POST", body: JSON.stringify({ issue_key: "PORT-4821" }) }));
  });

  it("shows errors instead of the table when the queue cannot load", () => {
    render(<QueueView queue={null} watches={{ items: [], total: 0, changed: 0 }} queueError="ServiceNow: servicenow is currently unavailable" />);
    expect(screen.getByRole("alert").textContent).toContain("unavailable");
    expect(screen.queryByTestId("queue-table")).toBeNull();
    expect(screen.getByText(/not watching any Jira issues/)).toBeTruthy();
  });
});

describe("WatchButton", () => {
  it("watches and unwatches", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<WatchButton issueKey="PORT-4821" />);
    const btn = screen.getByTestId("watch-PORT-4821");
    fireEvent.click(btn);
    await waitFor(() => expect(btn.textContent).toBe("Watching ✓"));
    fireEvent.click(btn);
    await waitFor(() => expect(btn.textContent).toBe("Watch"));
    expect(fetchMock).toHaveBeenLastCalledWith("/api/watches/PORT-4821", { method: "DELETE" });
  });

  it("shows the error when the issue cannot be watched", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: { message: "record not found or not accessible" } }), { status: 404 })));
    render(<WatchButton issueKey="SEC-207" />);
    fireEvent.click(screen.getByTestId("watch-SEC-207"));
    await waitFor(() => expect(screen.getByText("record not found or not accessible")).toBeTruthy());
  });
});
