import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SidePanel } from "@/components/SidePanel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubHealth(servers: Record<string, string>, reachable = true) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ sources: { reachable, body: { database: "up", servers } } }))),
  );
}

const row = (key: string) => screen.getByTestId("sources").querySelector(`[data-source=${key}]`) as HTMLElement;

describe("side panel sources", () => {
  it("shows the connection state and marks sources used in this answer", async () => {
    stubHealth({ servicenow: "up", jira: "up", sharepoint: "down", history: "up" });
    render(<SidePanel showDemoControls={false} state={{ sources_status: { servicenow: "ok", jira: "unused", sharepoint: "down" } }} />);

    await waitFor(() => expect(row("servicenow").dataset.connection).toBe("connected"));
    // used in this answer: a badge, the connection stays visible
    expect(within(row("servicenow")).getByText("Used")).toBeTruthy();
    expect(within(row("servicenow")).getByText("Connected")).toBeTruthy();
    // connected but not used: no badge, and never the old "not used" text
    expect(within(row("jira")).queryByText("Used")).toBeNull();
    expect(within(row("jira")).getByText("Connected")).toBeTruthy();
    expect(screen.queryByText(/not used/i)).toBeNull();
    // down
    expect(within(row("sharepoint")).getByText("Unavailable")).toBeTruthy();
    expect(within(row("sharepoint")).getByText("Failed")).toBeTruthy();
  });

  it("shows Off for the history index when it is switched off, and Unavailable when the service is unreachable", async () => {
    stubHealth({}, false);
    render(<SidePanel showDemoControls={false} state={{ use_history: false }} />);
    await waitFor(() => expect(row("servicenow").dataset.connection).toBe("unavailable"));
    expect(within(row("history")).getByText("Off")).toBeTruthy();
  });
});
