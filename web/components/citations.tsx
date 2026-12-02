"use client";

import { createContext, Fragment, useContext, type ReactNode } from "react";
import type { Evidence } from "@/lib/types";

const EvidenceContext = createContext<Evidence[]>([]);

export function EvidenceProvider({ evidence, children }: { evidence: Evidence[]; children: ReactNode }) {
  return <EvidenceContext.Provider value={evidence}>{children}</EvidenceContext.Provider>;
}

export function useEvidence(): Evidence[] {
  return useContext(EvidenceContext);
}

/** Record viewer URL for an evidence item; only relative /records/ URLs are trusted. */
export function evidenceHref(ev: Evidence | undefined): string | undefined {
  if (!ev) return undefined;
  if (typeof ev.url === "string" && ev.url.startsWith("/records/")) return ev.url;
  if (ev.source && ev.id) return `/records/${ev.source}/${encodeURIComponent(ev.id)}`;
  return undefined;
}

export function Cite({ n }: { n: number }) {
  const evidence = useEvidence();
  const ev = evidence.find((e) => e.n === n) ?? evidence[n - 1];
  const href = evidenceHref(ev);
  const label = `[${n}]`;
  if (!href) {
    return (
      <span className="cite cite-missing" title="Evidence item not in this conversation">
        {label}
      </span>
    );
  }
  return (
    <a
      className="cite"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      title={ev ? `${ev.id} — ${ev.title}` : undefined}
      data-cite={n}
    >
      {label}
    </a>
  );
}

export function Cites({ cites }: { cites?: number[] }) {
  if (!cites || cites.length === 0) return null;
  return (
    <span className="ml-1 inline-flex gap-0.5 align-baseline">
      {cites.map((n) => (
        <Cite key={n} n={n} />
      ))}
    </span>
  );
}

const CITE_RE = /\[(\d{1,3})\]/g;

/** Splits text on [n] markers. Exported for tests. */
export function splitCitations(text: string): (string | number)[] {
  const out: (string | number)[] = [];
  let last = 0;
  for (const m of text.matchAll(CITE_RE)) {
    const idx = m.index ?? 0;
    if (idx > last) out.push(text.slice(last, idx));
    out.push(Number(m[1]));
    last = idx + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** Renders plain text, turning inline [n] markers into citation links. */
export function CitedText({ text }: { text: string }) {
  return (
    <>
      {splitCitations(text).map((part, i) =>
        typeof part === "number" ? <Cite key={i} n={part} /> : <Fragment key={i}>{part}</Fragment>,
      )}
    </>
  );
}
