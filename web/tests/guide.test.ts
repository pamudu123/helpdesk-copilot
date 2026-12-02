// Checks the catalogue manifest the model sees. With GEN_GUIDE=1 it also prints the component
// section of the runtime's guide (used to refresh A2UI_NOTES.md section 8).
import { buildGenerativeUIPrompt } from "@copilotkit/shared";
import { describe, expect, it } from "vitest";
import { caseUI, CUSTOM_COMPONENTS } from "@/lib/generative-ui";

describe("case-intel catalogue manifest", () => {
  it("exposes the nine custom components and hides the bound review event", () => {
    const names = Object.keys(caseUI.manifestComponents);
    for (const n of CUSTOM_COMPONENTS) expect(names).toContain(n);
    for (const n of ["Card", "Column", "Row", "Title", "Text", "Markdown", "Badge", "Table", "Chart", "Divider", "Form", "Select", "Button", "FollowUp"]) {
      expect(names).toContain(n);
    }
    expect(JSON.stringify(caseUI.manifestComponents.IssueCard)).not.toContain("onReviewLink");
    expect(caseUI.functions.has("reviewLink")).toBe(true);
  });

  it("builds the runtime guide", async () => {
    const guide = buildGenerativeUIPrompt({
      catalogId: caseUI.id,
      components: caseUI.manifestComponents,
      functions: {},
      targets: [{ id: "chat", kind: "chat" }],
      surfaces: {},
    });
    expect(guide).toContain("render_ui");
    expect(guide).toContain("CaseSummary");
    const out = process.env.GEN_GUIDE;
    if (out) (await import("node:fs")).writeFileSync(out, guide);
  });
});
