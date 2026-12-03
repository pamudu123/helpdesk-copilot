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
import type { AbstractAgent } from "@ag-ui/client";
import { useGenerativeUIFunction, type GenerativeUIChatSurfaceProps } from "@copilotkit/react-core/v2/generative-ui";
import { Component, createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { caseUI } from "@/lib/generative-ui";
import { safeAsk } from "@/lib/queue";
import { fetchDrillCases } from "@/lib/drill";
import { AnswerActions } from "./analytics/AnswerActions";
import { traceAgent, type TraceEntry } from "@/lib/run-trace";
import { lastUserId, trackTurnTimings, type TurnTimings } from "@/lib/turn-timing";
import { askScopeParams, showAnswerParams } from "@/lib/schemas";
import { AGENT_NAME, type AgentState, type Answer, type AskScopeArgs } from "@/lib/types";
import { AnswerView } from "./answer/AnswerView";
import { groupTurns, hideReasoning, TurnsContext, userQuestions } from "./ChatTurns";
import { postReview } from "./answer/EngineeringCard";
import { EvidenceProvider } from "./citations";
import { ScopeForm } from "./ScopeForm";
import { SidePanel } from "./SidePanel";

/** Demo-ready: each returns records or charts from the seeded data (see docs/Demo_Questions.md). */
export const EXAMPLE_QUESTIONS = [
  "CS0012345",
  "How do we troubleshoot SAML login failures on Portal?",
  "How many cases breached SLA in Q3 2026, by product?",
  "Find resolved cases similar to CS0012345",
  "Is the session expiry problem increasing? Show the monthly trend",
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
            </div>
          </AnswerBoundary>
        );
      },
    },
    [],
  );

  // Browser-side function behind IssueCard Confirm/Reject (A2UI). The agent is not involved.
  useGenerativeUIFunction(caseUI, "reviewLink", ({ link_id, decision }) => postReview(link_id, decision));
  // Browser-side function behind DrillChart / TrendChart clicks: exact case list, user's access.
  useGenerativeUIFunction(caseUI, "drillCases", (args) => fetchDrillCases(args));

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

/** Wrapper of each A2UI surface in the chat: no extra box, a status line while streaming. */
function ChatSurface({ surfaceId, isStreaming, error, children }: GenerativeUIChatSurfaceProps) {
  return (
    <div className="ci-surface w-full py-1" data-testid="a2ui-surface">
      <AnswerActions name={surfaceId} disabled={isStreaming}>
        {children}
      </AnswerActions>
      {isStreaming && <p className="mt-1 animate-pulse text-xs text-slate-500">Rendering answer…</p>}
      {error && <p className="mt-1 text-xs text-amber-700">Part of this answer could not be displayed.</p>}
    </div>
  );
}

/** Compact live list of the agent's steps, shown in the conversation while it runs. */
export function ProgressFeed({ steps }: { steps: AgentState["progress"] }) {
  const list = (steps ?? []).slice(-6);
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-28 z-10 flex justify-center px-4" aria-live="polite">
      <div className="pointer-events-auto w-full max-w-2xl rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs shadow-sm backdrop-blur" data-testid="progress-feed">
        <p className="mb-1 font-semibold uppercase tracking-wider text-slate-400">Working</p>
        {list.length === 0 ? (
          <p className="flex items-center gap-2 text-slate-600">
            <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-blue-500" /> Starting…
          </p>
        ) : (
          <ul className="space-y-0.5">
            {list.map((p, i) => (
              <li key={i} className="flex items-center gap-2">
                <span className={`w-3 text-center ${p.status === "done" ? "text-emerald-600" : p.status === "error" ? "text-red-600" : "text-blue-600"}`}>
                  {p.status === "done" ? "✓" : p.status === "error" ? "✕" : <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-blue-500" />}
                </span>
                <span className={p.status === "running" ? "text-slate-900" : "text-slate-500"}>{p.label}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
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
  // One explicit, stable thread per page. Without it CopilotChat picks its own thread id, and when
  // that id changes it clears the shared agent's messages and state — the "vanishing turns" bug.
  // With an explicit id it reconnects to the thread instead of wiping it.
  const [threadId] = useState(() => crypto.randomUUID());
  const { agent } = useAgent({
    agentId: AGENT_NAME,
    updates: [UseAgentUpdate.OnStateChanged, UseAgentUpdate.OnRunStatusChanged, UseAgentUpdate.OnMessagesChanged],
  });
  // CopilotChat hides its own welcome screen when the thread id is explicit, so show ours.
  const threadEmpty = (agent.messages?.length ?? 0) === 0 && !agent.isRunning;
  const { copilotkit } = useCopilotKit();
  const state = (agent.state ?? {}) as AgentState;

  // Dev diagnostics: every run start/end and any shrinking of the history, as window.__ciRunTrace.
  useEffect(() => {
    if (process.env.NODE_ENV === "production" || typeof window === "undefined") return;
    const w = window as unknown as { __ciRunTrace?: TraceEntry[] };
    w.__ciRunTrace ??= [];
    const sub = traceAgent(agent, w.__ciRunTrace, (e) => {
      if (e.kind === "history-shrank") console.warn("[case-intel] chat history shrank", e);
    });
    return () => sub.unsubscribe();
  }, [agent]);

  // Time taken per answer (shown under each reply), keyed by the user message of the turn.
  const [timings, setTimings] = useState<TurnTimings>({});
  useEffect(() => {
    const sub = trackTurnTimings(agent, setTimings);
    return () => sub.unsubscribe();
  }, [agent]);
  const turns = useMemo(
    () => ({
      timings,
      latestUserId: lastUserId(agent.messages ?? []),
      isRunning: agent.isRunning,
      threadId,
      questions: userQuestions(agent.messages ?? []),
    }),
    [timings, agent.messages, agent.isRunning, threadId],
  );

  const onToggleHistory = useCallback(
    (on: boolean) => agent.setState({ ...(agent.state ?? {}), use_history: on }),
    [agent],
  );

  const send = useCallback(
    (text: string) => {
      if (agent.isRunning) return;
      clearError();
      // CopilotChat (threadId prop) has already set agent.threadId to this page's thread.
      agent.addMessage({ id: crypto.randomUUID(), role: "user", content: text });
      void copilotkit.runAgent({ agent }).catch(() => undefined);
    },
    [agent, copilotkit, clearError],
  );

  // "Investigate" on My queue opens /?ask=CS0012345: send it once, then drop it from the URL.
  // The ref (kept across StrictMode's double effect run) makes sure it is sent exactly once. Wait
  // until CopilotChat has bound the agent to this page's thread and finished connecting; a message
  // sent earlier runs on another thread and is wiped when the chat connects.
  // useAgent can hand back a different agent object once the thread is bound, so read the latest
  // agent / send through refs.
  const askSent = useRef(false);
  const latest = useRef({ agent, send });
  useEffect(() => {
    latest.current = { agent, send };
  }, [agent, send]);
  useEffect(() => {
    if (askSent.current || typeof window === "undefined") return;
    const ask = safeAsk(new URLSearchParams(window.location.search).get("ask"));
    if (!ask) return;
    askSent.current = true;
    window.history.replaceState(null, "", window.location.pathname);
    let tries = 0;
    let readyTicks = 0;
    const timer = setInterval(() => {
      tries += 1;
      const a = latest.current.agent;
      // bound to this thread and idle for two ticks in a row (the chat's connect run has finished)
      readyTicks = a.threadId === threadId && !a.isRunning ? readyTicks + 1 : 0;
      if (readyTicks >= 2 || tries > 40) {
        clearInterval(timer);
        latest.current.send(ask);
      }
    }, 250);
  }, [threadId]);

  // "Ask about this" from the dashboard opens /?ask=<question>: send it once, then clean the URL.
  useAskParam(send);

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
            {threadEmpty && (
              <div className="pointer-events-none absolute inset-x-0 top-0 bottom-32 z-10">
                <div className="pointer-events-auto h-full">
                  <Welcome />
                </div>
              </div>
            )}
            <div className="ci-chat min-h-0 flex-1">
              <TurnsContext.Provider value={turns}>
              <CopilotChat
                agentId={AGENT_NAME}
                threadId={threadId}
                labels={{ chatInputPlaceholder: "Type a case ID or ask a question…" }}
                welcomeScreen={Welcome}
                generativeUISurface={ChatSurface}
                messageView={MESSAGE_VIEW}
              />
              </TurnsContext.Provider>
            </div>
            {agent.isRunning && <ProgressFeed steps={state.progress} />}
          </section>
          <div className="min-h-0 bg-white">
            <SidePanel state={state} onToggleHistory={onToggleHistory} />
          </div>
        </div>
      </EvidenceProvider>
    </SendContext.Provider>
  );
}

/** Sends `?ask=<question>` (dashboard "Ask about this") as the first message, once per page load. */
function useAskParam(send: (text: string) => void) {
  const sendRef = useRef(send);
  useEffect(() => {
    sendRef.current = send;
  }, [send]);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("ask")?.trim();
    if (!q) return;
    // Let CopilotChat bind this page's thread before the first run. The URL is cleaned only when
    // the question is sent (StrictMode runs this effect twice).
    const t = setTimeout(() => {
      window.history.replaceState(null, "", window.location.pathname);
      sendRef.current(q.slice(0, 500));
    }, 400);
    return () => clearTimeout(t);
  }, []);
}

// Stable (module-level) so CopilotChat's memoized list shaping does not rerun on every render.
const MESSAGE_VIEW = { transformMessages: hideReasoning, groupMessages: groupTurns };

/** A2UI theme matching the app (slate text, blue accent, system font). */
const A2UI_THEME = {
  "--a2ui-font-family": "inherit",
  "--a2ui-color-accent": "#2563eb",
  "--a2ui-color-on-accent": "#ffffff",
  "--a2ui-color-text-primary": "#0f172a",
  "--a2ui-color-text-secondary": "#475569",
  "--a2ui-color-text-tertiary": "#94a3b8",
  "--a2ui-color-border-default": "#e2e8f0",
  "--a2ui-color-border-subtle": "#f1f5f9",
  "--a2ui-color-surface": "#ffffff",
  "--a2ui-color-surface-secondary": "#f8fafc",
  "--a2ui-color-focus": "#3b82f6",
} as const;

export function Workspace({ localAgents }: { localAgents?: Record<string, AbstractAgent> } = {}) {
  const [runError, setRunError] = useState<RunError>(null);
  const clearError = useCallback(() => setRunError(null), []);
  return (
    <CopilotKitProvider
      // Tests pass in-browser agents instead of the runtime route.
      {...(localAgents ? { agents__unsafe_dev_only: localAgents } : { runtimeUrl: "/api/copilotkit" })}
      agentId={AGENT_NAME}
      useSingleEndpoint={false}
      generativeUI={{ ui: caseUI, agentIds: [AGENT_NAME], theme: A2UI_THEME }}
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
