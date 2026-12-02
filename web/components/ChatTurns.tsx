"use client";

import type { Message } from "@ag-ui/client";
import { messageGroup, messageRow, type MessageGroupWrapperProps, type MessageRow } from "@copilotkit/react-core/v2";
import { createContext, useContext, useEffect, useState } from "react";
import { formatSeconds, type TurnTimings } from "@/lib/turn-timing";

// Chat list shaping for CopilotChat's message view:
// - reasoning messages ("Thought for a few seconds", one per model call) are hidden;
// - each reply (everything between two user messages) renders inside <TurnReply>, which adds
//   "Answered in 8.2s · quick answer" and marks whether it is the latest turn, so follow-up
//   chips show only under the latest answer (CSS: .ci-turn[data-latest="false"]).

export type TurnsContextValue = { timings: TurnTimings; latestUserId?: string; isRunning: boolean };
export const TurnsContext = createContext<TurnsContextValue>({ timings: {}, isRunning: false });

export function hideReasoning(messages: Message[]): Message[] {
  return messages.filter((m) => m.role !== "reasoning");
}

const REPLY_PREFIX = "reply:";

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

export function TurnReply({ groupKey, children }: MessageGroupWrapperProps) {
  const { timings, latestUserId, isRunning } = useContext(TurnsContext);
  const userId = groupKey.startsWith(REPLY_PREFIX) ? groupKey.slice(REPLY_PREFIX.length) : undefined;
  const latest = userId !== undefined && userId === latestUserId;
  const timing = userId ? timings[userId] : undefined;
  const working = latest && isRunning && timing !== undefined && timing.end === undefined;
  const now = useNow(working);
  return (
    <div className="ci-turn" data-latest={latest ? "true" : "false"} data-testid="chat-turn">
      {children}
      {timing && (working || timing.end !== undefined) && (
        <p className="ci-turn-time" data-testid="answer-time">
          {working
            ? `Working… ${formatSeconds(now - timing.start)}`
            : `Answered in ${formatSeconds((timing.end ?? timing.start) - timing.start)}${
                timing.mode === "quick" ? " · quick answer" : timing.mode === "deep" ? " · full investigation" : ""
              }`}
        </p>
      )}
    </div>
  );
}
