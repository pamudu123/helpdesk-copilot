"use client";

import { CopilotKitProvider } from "@copilotkit/react-core/v2";
import { GenerativeUISurface, useGenerativeUIFunction, useGenerativeUIRuntime } from "@copilotkit/react-core/v2/generative-ui";
import { useLayoutEffect } from "react";
import {
  analyticsSurfaceOps,
  caseSurfaceOps,
  compareDeniedSurfaceOps,
  compareSurfaceOps,
  draftSurfaceOps,
  drillSurfaceOps,
  ruleOutSurfaceOps,
} from "@/lib/a2ui-fixtures";
import { fetchDrillCases } from "@/lib/drill";
import { caseUI } from "@/lib/generative-ui";

const THREAD = "dev-preview";

const EXTRA = [
  { id: "preview-compare", question: "Compare CS0012345 with CS0011902 (A2UI)", ops: compareSurfaceOps },
  { id: "preview-compare-denied", question: "Compare CS0012345 with CS0012477, no access (A2UI)", ops: compareDeniedSurfaceOps },
  { id: "preview-draft", question: "Draft a customer update for CS0012345 (A2UI)", ops: draftSurfaceOps },
  { id: "preview-rule-out", question: "not PORT-4821, what else? (A2UI)", ops: ruleOutSurfaceOps },
  { id: "preview-drill", question: "Portal SLA Q3 2026, drill-down (A2UI)", ops: drillSurfaceOps },
];

/** Feeds fixture A2UI operations straight into the surface manager (no agent, no runtime call). */
function Surfaces() {
  const runtime = useGenerativeUIRuntime();
  // Same browser function as the chat: chart clicks list cases with the signed-in user's access.
  useGenerativeUIFunction(caseUI, "drillCases", (args) => fetchDrillCases(args));
  useLayoutEffect(() => {
    if (!runtime) return;
    runtime.manager.setActiveThread(THREAD);
    const feed = (target: string, ops: Record<string, unknown>[]) => {
      const create = ops[0].createSurface as { surfaceId: string };
      runtime.manager.ingest(THREAD, undefined, {
        surfaceId: create.surfaceId,
        target,
        catalogId: caseUI.id,
        operations: ops as never,
        status: "ready",
        rejected: [],
      });
    };
    feed("preview-case", caseSurfaceOps);
    feed("preview-analytics", analyticsSurfaceOps);
    for (const ex of EXTRA) feed(ex.id, ex.ops);
  }, [runtime]);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <div className="self-end rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white">CS0012345 (A2UI)</div>
        <GenerativeUISurface id="preview-case" ui={caseUI} autoScroll={false} fallback={<p className="text-xs text-slate-400">Loading surface…</p>} />
      </div>
      <div className="flex flex-col gap-2">
        <div className="self-end rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white">What breached SLA last quarter? (A2UI)</div>
        <GenerativeUISurface id="preview-analytics" ui={caseUI} autoScroll={false} fallback={<p className="text-xs text-slate-400">Loading surface…</p>} />
      </div>
      {EXTRA.map((ex) => (
        <div key={ex.id} className="flex flex-col gap-2" data-testid={ex.id}>
          <div className="self-end rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white">{ex.question}</div>
          <GenerativeUISurface id={ex.id} ui={caseUI} autoScroll={false} fallback={<p className="text-xs text-slate-400">Loading surface…</p>} />
        </div>
      ))}
    </div>
  );
}

export function A2UIPreview() {
  return (
    <CopilotKitProvider generativeUI={{ ui: caseUI }} enableInspector={false} showIntelligenceIndicator={false}>
      <Surfaces />
    </CopilotKitProvider>
  );
}
