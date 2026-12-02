"use client";

import { useState } from "react";
import type { Answer } from "@/lib/types";
import { Card } from "./Card";

export function DraftCard({ draft }: { draft: NonNullable<Answer["draft"]> }) {
  const [text, setText] = useState(draft.text);
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Card
      title={`Draft · for ${draft.audience}`}
      testId="card-draft"
      right={
        <button type="button" className="btn-xs" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </button>
      }
    >
      <textarea
        aria-label="Draft text"
        className="h-44 w-full resize-y rounded border border-slate-200 bg-slate-50 p-2 font-mono text-xs leading-relaxed text-slate-800 focus:border-blue-400 focus:outline-none"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <p className="mt-1 text-xs text-slate-500">
        Draft only — nothing is sent or written to any system. Copy it and paste where you need it.
      </p>
    </Card>
  );
}
