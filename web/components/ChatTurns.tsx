"use client";

import type { Message } from "@ag-ui/client";
import { messageGroup, messageRow, type MessageGroupWrapperProps, type MessageRow } from "@copilotkit/react-core/v2";
import { createContext, useContext, useEffect, useState } from "react";
import { formatSeconds, type TurnTimings } from "@/lib/turn-timing";
import { AnswerFeedback, type SavedFeedback } from "./AnswerFeedback";

// Chat list shaping for CopilotChat's message view:
// - reasoning messages ("Thought for a few seconds", one per model call) are hidden;
// - each reply (everything between two user messages) renders inside <TurnReply>, which adds
//   "Answered in 8.2s · quick answer" and marks whether it is the latest turn, so follow-up
//   chips show only under the latest answer (CSS: .ci-turn[data-latest="false"]).

export type TurnsContextValue = {
  timings: TurnTimings;
  latestUserId?: string;
  isRunning: boolean;
  /** Enables thumbs up / down under finished answers (§9b). */
  threadId?: string;
  /** Question text per user message id, stored with the feedback. */
  questions?: Record<string, string>;
};
export const TurnsContext = createContext<TurnsContextValue>({ timings: {}, isRunning: false });

export function hideReasoning(messages: Message[]): Message[] {
  return messages.filter((m) => m.role !== "reasoning");
}

const REPLY_PREFIX = "reply:";

/** Text of each user message by id (stored with answer feedback, truncated server-side). */
export function userQuestions(messages: Message[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of messages) {
    if (m.role !== "user") continue;
    const c = (m as { content?: unknown }).content;
    const text = typeof c === "string" ? c : Array.isArray(c) ? c.map((p) => (p && typeof p === "object" && "text" in p ? String(p.text) : "")).join(" ") : "";
    out[m.id] = text.slice(0, 500);
  }
  return out;
}

export function groupTurns(messages: Message[]): MessageRow[] {
  const rows: MessageRow[] = [];
  let userId: string | undefined;
  let reply: Message[] = [];
  const flush = () => {
    if (reply.length === 0) return;
    if (userId) rows.push(messageGroup({ key: REPLY_PREFIX + userId, messages: reply, wrapper: TurnReply }));
    else rows.push(...reply.map(messageRow));
    reply = [];
  };
  for (const m of messages) {
    if (m.role === "user") {
      flush();
      rows.push(messageRow(m));
      userId = m.id;
    } else {
      reply.push(m);
    }
  }
  flush();
  return rows;
}

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, [active]);
  return now;
}

export function TurnReply({ groupKey, children, state, setState }: MessageGroupWrapperProps) {
  const { timings, latestUserId, isRunning, threadId, questions } = useContext(TurnsContext);
  const userId = groupKey.startsWith(REPLY_PREFIX) ? groupKey.slice(REPLY_PREFIX.length) : undefined;
  const latest = userId !== undefined && userId === latestUserId;
  const timing = userId ? timings[userId] : undefined;
  const working = latest && isRunning && timing !== undefined && timing.end === undefined;
  const now = useNow(working);
  return (
    <div className="ci-turn" data-latest={latest ? "true" : "false"} data-testid="chat-turn">
      {children}
      {timing && (working || timing.end !== undefined) && (
        <div className="ci-turn-footer">
          <p className="ci-turn-time" data-testid="answer-time">
            {working
              ? `Working… ${formatSeconds(now - timing.start)}`
              : `Answered in ${formatSeconds((timing.end ?? timing.start) - timing.start)}${
                  timing.mode === "quick" ? " · quick answer" : timing.mode === "deep" ? " · full investigation" : ""
                }`}
          </p>
          {!working && threadId && userId && (
            <AnswerFeedback
              threadId={threadId}
              userMessageId={userId}
              question={questions?.[userId]}
              route={timing.mode}
              durationMs={timing.end !== undefined ? timing.end - timing.start : undefined}
              saved={(state as { feedback?: SavedFeedback } | undefined)?.feedback}
              onSaved={(feedback) => setState?.({ ...((state as object | undefined) ?? {}), feedback })}
            />
          )}
        </div>
      )}
    </div>
  );
}
