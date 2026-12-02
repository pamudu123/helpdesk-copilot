"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { downloadText, printElement, tablesFromElement, toCsv } from "@/lib/drill";

/**
 * Wraps one answer surface with export actions (client-side only):
 * "Download CSV" when the answer contains a table, and "Save as PDF" (print of this answer only).
 */
export function AnswerActions({ children, name = "answer", disabled = false }: { children: ReactNode; name?: string; disabled?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const [hasTable, setHasTable] = useState(false);

  // Tables appear as the surface streams in: watch the answer's DOM.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setHasTable(!!el.querySelector("table:not([data-testid='drill-table'])"));
    check();
    const mo = new MutationObserver(check);
    mo.observe(el, { childList: true, subtree: true });
    return () => mo.disconnect();
  }, []);

  const csv = () => {
    const el = ref.current;
    if (!el) return;
    // Every table of the answer (an open drill-down list is included after the answer's own tables).
    const tables = tablesFromElement(el).filter((t) => t.rows.length > 0);
    if (!tables.length) return;
    const text = tables.map((t) => toCsv(t.columns, t.rows)).join("\r\n");
    downloadText(`${slug(name)}.csv`, text);
  };

  return (
    <div ref={ref} className="ci-answer group/answer relative">
      {children}
      {!disabled && (
        <div className="ci-no-print mt-1 flex gap-2 text-[11px] text-slate-500 opacity-70 transition-opacity group-hover/answer:opacity-100" data-testid="answer-actions">
          {hasTable && (
            <button type="button" className="hover:text-blue-700 hover:underline" onClick={csv}>
              Download CSV
            </button>
          )}
          <button type="button" className="hover:text-blue-700 hover:underline" onClick={() => ref.current && printElement(ref.current)}>
            Save as PDF
          </button>
        </div>
      )}
    </div>
  );
}

export function slug(s: string): string {
  return (s || "answer").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "answer";
}
