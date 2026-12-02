"use client";

import { useState } from "react";
import { AnswerView } from "@/components/answer/AnswerView";
import { EvidenceProvider } from "@/components/citations";
import { Header } from "@/components/Header";
import { ScopeForm } from "@/components/ScopeForm";
import { SidePanel } from "@/components/SidePanel";
import { A2UIPreview } from "./A2UIPreview";
import { fixtureCaseAnswer, fixtureDeniedAnswer, fixtureScope, fixtureState } from "@/lib/fixtures";
import type { AgentState } from "@/lib/types";

export function Preview() {
  const [state, setState] = useState<AgentState>(fixtureState);
  const [scope, setScope] = useState<Record<string, string> | null>(null);
  const downState: AgentState = {
    ...fixtureState,
    sources_status: { servicenow: "ok", jira: "partial", sharepoint: "down", history: "unused" },
    progress: [
      { label: "Case read", status: "done" },
      { label: "Jira searched", status: "done" },
      { label: "Documents searched", status: "error" },
      { label: "Checking citations", status: "running" },
    ],
  };

  return (
    <div className="flex min-h-dvh flex-col">
      <Header user={{ name: "Preview", email: "preview@aurelion.example", title: "Dev preview" }} />
      <EvidenceProvider evidence={state.evidence ?? []}>
        <div className="grid flex-1 grid-cols-1 md:grid-cols-[minmax(0,1fr)_320px]">
          <main className="flex flex-col gap-6 border-r border-slate-200 bg-slate-50 p-4">
            <p className="rounded border border-dashed border-slate-300 bg-white p-2 text-xs text-slate-500">
              Dev preview — fixtures only (TSD §4.3–4.5). No agent is called.
            </p>
            <section aria-label="A2UI surfaces" data-testid="a2ui-preview" className="flex flex-col gap-2">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">A2UI surfaces (render_ui)</h2>
              <A2UIPreview />
            </section>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Fallback cards (show_answer / ask_scope)</h2>
            <div className="flex flex-col gap-2">
              <div className="self-end rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white">CS0012345</div>
              <AnswerView answer={fixtureCaseAnswer} />
            </div>
            <div className="flex flex-col gap-2">
              <div className="self-end rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white">What breached SLA last quarter?</div>
              <ScopeForm args={fixtureScope} submitted={scope} onSubmit={setScope} />
            </div>
            <div className="flex flex-col gap-2">
              <div className="self-end rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white">CS0013001</div>
              <AnswerView answer={fixtureDeniedAnswer} />
            </div>
            <div role="alert" className="flex items-start justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="run-error">
              <span>The agent&apos;s model is not configured (model not configured). Ask an administrator to set a model API key.</span>
            </div>
          </main>
          <div className="flex flex-col bg-white">
            <SidePanel state={state} onToggleHistory={(on) => setState((s) => ({ ...s, use_history: on }))} showDemoControls={false} />
            <div className="border-t border-slate-200">
              <SidePanel state={downState} showDemoControls={false} />
            </div>
          </div>
        </div>
      </EvidenceProvider>
    </div>
  );
}
