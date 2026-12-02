"use client";

import { useEffect, useRef, useState } from "react";
import type { Answer, DraftKind, DraftTone } from "@/lib/types";
import { Badge, Card } from "./Card";

export const DRAFT_KIND_LABEL: Record<DraftKind, string> = {
  customer_update: "Customer update",
  l3_escalation: "L3 escalation",
  internal_note: "Internal note",
};

/** Tone chips: label shown on the chip and the follow-up it sends. */
export const TONE_CHIPS: { tone: DraftTone; label: string; phrase: string }[] = [
  { tone: "brief", label: "Shorter", phrase: "more briefly" },
  { tone: "formal", label: "More formal", phrase: "in a more formal tone" },
  { tone: "friendly", label: "Friendlier", phrase: "in a friendlier tone" },
];

export function rewriteMessage(phrase: string, caseNumber?: string): string {
  return `Rewrite the draft${caseNumber ? ` for ${caseNumber}` : ""} ${phrase}`;
}

export function DraftCard({
  draft,
  onRewrite,
}: {
  draft: NonNullable<Answer["draft"]>;
  /** Sends a follow-up asking for the same draft in another tone; chips are hidden without it. */
  onRewrite?: (message: string) => void;
}) {
  const [text, setText] = useState(draft.text);
  const [copied, setCopied] = useState(false);
  const edited = useRef(false);

  // The draft streams in; follow it until the user starts editing.
  useEffect(() => {
    if (!edited.current) setText(draft.text);
  }, [draft.text]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  const kindLabel = draft.kind ? DRAFT_KIND_LABEL[draft.kind] : undefined;
  const customer = draft.kind === "customer_update" || (!draft.kind && /customer/i.test(draft.audience));

  return (
    <Card
      title={`Draft · ${kindLabel ? `${kindLabel} · ` : ""}for ${draft.audience}`}
      testId="card-draft"
      right={
        <button type="button" className="btn-xs" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </button>
      }
    >
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
        {draft.case_number && <Badge tone="slate">{draft.case_number}</Badge>}
        {draft.tone && <Badge tone="blue">{draft.tone}</Badge>}
        {customer && <Badge tone="amber">customer-facing</Badge>}
      </div>
      <textarea
        aria-label="Draft text"
        className="h-44 w-full resize-y rounded border border-slate-200 bg-slate-50 p-2 font-mono text-xs leading-relaxed text-slate-800 focus:border-blue-400 focus:outline-none"
        value={text}
        onChange={(e) => {
          edited.current = true;
          setText(e.target.value);
        }}
      />
      {onRewrite && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5" aria-label="Rewrite in another tone">
          <span className="text-[11px] text-slate-500">Rewrite:</span>
          {TONE_CHIPS.filter((c) => c.tone !== draft.tone).map((c) => (
            <button key={c.tone} type="button" className="chip" onClick={() => onRewrite(rewriteMessage(c.phrase, draft.case_number))}>
              {c.label}
            </button>
          ))}
        </div>
      )}
      <p className="mt-1 text-xs text-slate-500">
        Draft only — nothing is sent or written to any system. Copy it and paste where you need it.
        {customer && " Check it before it goes to the customer."}
      </p>
    </Card>
  );
}
