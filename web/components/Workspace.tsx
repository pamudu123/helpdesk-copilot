"use client";

import {
  CopilotChat,
  CopilotKitProvider,
  UseAgentUpdate,
  useAgent,
  useCopilotKit,
  useFrontendTool,
  useHumanInTheLoop,
} from "@copilotkit/react-core/v2";
import "@copilotkit/react-core/v2/styles.css";
import { Component, createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { askScopeParams, showAnswerParams } from "@/lib/schemas";
import { AGENT_NAME, type AgentState, type Answer, type AskScopeArgs } from "@/lib/types";
import { AnswerView } from "./answer/AnswerView";
import { EvidenceProvider } from "./citations";
import { ScopeForm } from "./ScopeForm";
import { SidePanel } from "./SidePanel";

export const EXAMPLE_QUESTIONS = [
  "CS0012345",
  "How do we troubleshoot SSO timeouts on Portal 8?",
  "What breached SLA last quarter?",
  "CS0013001",
];

type RunError = { message: string; code: string } | null;
const SendContext = createContext<((text: string) => void) | null>(null);

/** Turns agent/runtime errors into one readable line (no stack traces). */
export function describeError(error: Error | undefined, code: string): string {
  const raw = (error?.message ?? "").trim();
  if (/401|unauthori[sz]ed|unauthenticated/i.test(raw)) return "Your session has expired. Sign in again.";
  if (/model.*not configured|api[_ ]?key|no model/i.test(raw)) {
    return `The assistant's model is not configured, so it cannot answer yet. Ask an administrator to set a model API key. Details: ${raw.slice(0, 200)}`;
  }
  if (/fetch failed|ECONNREFUSED|network|Failed to fetch|502|503|504/i.test(raw) || code === "runtime_info_fetch_failed" || code === "agent_connect_failed") {
    return "The assistant service is not reachable right now. Try again in a moment.";
  }
  return raw ? raw.slice(0, 300) : "The assistant could not complete this request.";
}

class AnswerBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) {
      return <p className="rounded border border-amber-300 bg-amber-50 p-2 text-sm">This answer could not be displayed.</p>;
    }
    return this.props.children;
  }
}

function QuickActions({ answer }: { answer: Answer }) {
  const send = useContext(SendContext);
  if (!send || answer.kind !== "case" || !answer.summary) return null;
  const n = answer.summary.number;
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" className="chip" onClick={() => send(`Similar cases to ${n}`)}>
        Similar cases
      </button>
      <button type="button" className="chip" onClick={() => send(`Draft the escalation summary for L3 for ${n}`)}>
        Draft L3 summary
      </button>
    </div>
  );
}

function FrontendTools() {
  useFrontendTool(
    {
      name: "show_answer",
      description:
        "Render a structured, cited answer as cards (case summary, timeline, engineering, knowledge, similar cases, hypotheses, next steps, table, chart, draft, gaps). Citations [n] index state.evidence.",
      parameters: showAnswerParams,
      // The answer card ends the turn. Without this, CopilotKit starts an extra agent run just to
      // deliver the tool result, which adds an empty "Thought for…" step and costs a model call.
      // The result is still sent with the user's next message.
      followUp: false,
      handler: async ({ answer }) => `Answer "${answer?.title ?? ""}" displayed to the user as cards.`,
      render: ({ args, status }) => {
        const answer = args?.answer as Answer | undefined;
        if (status === "inProgress" || !answer || !answer.title) {
          return (
            <div className="w-full animate-pulse rounded-lg border border-slate-200 bg-white p-3 text-sm text-slate-500">
              Preparing answer…
            </div>
          );
        }
        return (
          <AnswerBoundary>
            <div className="flex w-full flex-col gap-2 py-1">
              <AnswerView answer={{ ...answer, gaps: Array.isArray(answer.gaps) ? answer.gaps : [] }} />
              <QuickActions answer={answer} />
            </div>
          </AnswerBoundary>
        );
      },
    },
    [],
  );

  useHumanInTheLoop(
    {
      name: "ask_scope",
      description:
        "Ask the user to choose a scope (e.g. assignment group, product, period) before running analytics. Returns { [field name]: chosen option }.",
      parameters: askScopeParams,
      render: ({ args, status, respond, result }) => {
        let submitted: Record<string, string> | null = null;
        if (status === "complete") {
          try {
            submitted = typeof result === "string" ? JSON.parse(result) : null;
          } catch {
            submitted = {};
          }
        }
        return (
          <ScopeForm
            args={(args ?? {}) as Partial<AskScopeArgs>}
            submitted={submitted}
            onSubmit={status === "executing" && respond ? (values) => void respond(values) : undefined}
          />
        );
      },
    },
    [],
  );

  return null;
}

/** Empty-chat screen: heading, the chat input and example question chips. */
function Welcome({ input }: { input?: ReactNode }) {
  const send = useContext(SendContext);
  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 px-4" data-testid="welcome">
      <div className="text-center">
        <h2 className="text-lg font-semibold text-slate-900">Investigate a case or ask a question</h2>
        <p className="mt-1 text-sm text-slate-500">
          Answers cite ServiceNow, Jira and SharePoint records you have access to.
        </p>
      </div>
      <div className="w-full max-w-2xl">{input}</div>
      <div className="flex max-w-2xl flex-wrap justify-center gap-2" aria-label="Example questions">
        {EXAMPLE_QUESTIONS.map((q) => (
          <button key={q} type="button" className="chip" onClick={() => send?.(q)}>
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}

function Main({ runError, clearError }: { runError: RunError; clearError: () => void }) {
  const { agent } = useAgent({
    agentId: AGENT_NAME,
    updates: [UseAgentUpdate.OnStateChanged, UseAgentUpdate.OnRunStatusChanged],
  });
  const { copilotkit } = useCopilotKit();
  const state = (agent.state ?? {}) as AgentState;

  const onToggleHistory = useCallback(
    (on: boolean) => agent.setState({ ...(agent.state ?? {}), use_history: on }),
    [agent],
  );

  const send = useCallback(
    (text: string) => {
      if (agent.isRunning) return;
      clearError();
      agent.addMessage({ id: crypto.randomUUID(), role: "user", content: text });
      void copilotkit.runAgent({ agent }).catch(() => undefined);
    },
    [agent, copilotkit, clearError],
  );

  return (
    <SendContext.Provider value={send}>
      <EvidenceProvider evidence={state.evidence ?? []}>
        <FrontendTools />
        <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[minmax(0,1fr)_320px]">
          <section className="relative flex min-h-0 flex-col border-r border-slate-200 bg-slate-50" aria-label="Conversation">
            {runError && (
              <div role="alert" className="mx-4 mt-3 flex items-start justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="run-error">
                <span>{runError.message}</span>
                <button type="button" className="text-xs text-red-700 hover:underline" onClick={clearError}>
                  Dismiss
                </button>
              </div>
            )}
            <div className="ci-chat min-h-0 flex-1">
              <CopilotChat
                agentId={AGENT_NAME}
                labels={{ chatInputPlaceholder: "Type a case ID or ask a question…" }}
                welcomeScreen={Welcome}
              />
            </div>
          </section>
          <div className="min-h-0 bg-white">
            <SidePanel state={state} onToggleHistory={onToggleHistory} />
          </div>
        </div>
      </EvidenceProvider>
    </SendContext.Provider>
  );
}

export function Workspace() {
  const [runError, setRunError] = useState<RunError>(null);
  const clearError = useCallback(() => setRunError(null), []);
  return (
    <CopilotKitProvider
      runtimeUrl="/api/copilotkit"
      agentId={AGENT_NAME}
      useSingleEndpoint={false}
      enableInspector={false}
      showIntelligenceIndicator={false}
      onError={({ error, code, context }) => {
        if (context?.phase === "replay") return;
        setRunError({ message: describeError(error, String(code)), code: String(code) });
      }}
    >
      <Main runError={runError} clearError={clearError} />
    </CopilotKitProvider>
  );
}
