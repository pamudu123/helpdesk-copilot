import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { CitedText, Cites, EvidenceProvider, splitCitations } from "@/components/citations";
import { fixtureEvidence } from "@/lib/fixtures";
import type { Evidence } from "@/lib/types";

afterEach(cleanup);

describe("citations", () => {
  it("splits text on [n] markers", () => {
    expect(splitCitations("Fix in 8.2.3 [2] per runbook [3].")).toEqual(["Fix in 8.2.3 ", 2, " per runbook ", 3, "."]);
    expect(splitCitations("no cites")).toEqual(["no cites"]);
  });

  it("renders [n] as a link to the record viewer of evidence n", () => {
    render(
      <EvidenceProvider evidence={fixtureEvidence}>
        <Cites cites={[1, 2]} />
      </EvidenceProvider>,
    );
    const one = screen.getByText("[1]");
    expect(one.tagName).toBe("A");
    expect(one.getAttribute("href")).toBe("/records/servicenow/CS0012345");
    expect(one.getAttribute("target")).toBe("_blank");
    expect(screen.getByText("[2]").getAttribute("href")).toBe("/records/jira/PORT-4821");
  });

  it("renders unknown citations as non-links", () => {
    render(
      <EvidenceProvider evidence={fixtureEvidence}>
        <CitedText text="See [99]." />
      </EvidenceProvider>,
    );
    expect(screen.getByText("[99]").tagName).toBe("SPAN");
  });

  it("never links to an absolute URL supplied in evidence", () => {
    const ev: Evidence[] = [{ n: 1, source: "jira", record_type: "issue", id: "PORT-1", title: "x", url: "https://evil.example/x" }];
    render(
      <EvidenceProvider evidence={ev}>
        <Cites cites={[1]} />
      </EvidenceProvider>,
    );
    expect(screen.getByText("[1]").getAttribute("href")).toBe("/records/jira/PORT-1");
  });
});
