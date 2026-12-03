"use client";

import { useGenerativeUIRuntime } from "@copilotkit/react-core/v2/generative-ui";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { describeFilters, fetchDrillCases, type DrillCasesArgs, type DrillFilters, type DrillPage } from "@/lib/drill";

export type DrillFn = (args: DrillCasesArgs) => Promise<DrillPage>;

/** Lets tests and pages outside the chat (dashboard) supply the fetcher. */
export const DrillFnContext = createContext<DrillFn | null>(null);

/**
 * The fetcher a chart uses: the `drillCases` browser function registered in the chat (CONTRACTS §11),
 * else a direct call to /api/analytics/cases. Either way the agent is not involved.
 */
export function useDrillFn(): (args: DrillCasesArgs, anchor?: HTMLElement | null) => Promise<DrillPage> {
  const override = useContext(DrillFnContext);
  const runtime = useGenerativeUIRuntime();
  return useCallback(
    async (args: DrillCasesArgs, anchor?: HTMLElement | null) => {
      if (override) return override(args);
      const d = runtime?.dispatcher;
      // Inside a chat surface: call the registered browser function with a UI origin
      // (the surface this chart belongs to). Outside (dashboard) or if refused: same route directly.
      const surfaceId = anchor?.closest("[data-generative-ui-root]")?.getAttribute("data-generative-ui-root");
      if (d && surfaceId && d.handlerCount("drillCases") > 0) {
        const r = await d.invoke("drillCases", args, { surfaceId, componentId: "drill" });
        if (r.ok) return { ...(r.result as DrillPage), via: "function" };
        if (r.error?.message && !/not supported|unknown|origin/i.test(r.error.message)) throw new Error(r.error.message);
      }
      return { ...(await fetchDrillCases(args)), via: "route" };
    },
    [override, runtime],
  );
}

export type DrillRequest = { label: string; filters: DrillFilters };

/** Inline table of the exact cases behind one chart element, with paging. */
export function DrillPanel({ request, onClose }: { request: DrillRequest; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const drill = useDrillFn();
  const [pages, setPages] = useState<DrillPage[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const key = JSON.stringify(request.filters);

  useEffect(() => {
    // The parent remounts this panel (key) for a new request, so state starts fresh.
    let cancelled = false;
    drill({ filters: request.filters, limit: 25 }, ref.current)
      .then((p) => !cancelled && setPages([p]))
      .catch((e: unknown) => !cancelled && setError(e instanceof Error ? e.message : String(e)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => {
    ref.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [key]);

  const more = async () => {
    const cursor = pages.at(-1)?.next_cursor;
    if (!cursor) return;
    setLoading(true);
    try {
      const p = await drill({ filters: request.filters, cursor, limit: 25 }, ref.current);
      setPages((ps) => [...ps, p]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const items = pages.flatMap((p) => p.items);
  const total = pages[0]?.total ?? null;
  return (
    <div ref={ref} className="mt-2 rounded-md border border-blue-200 bg-blue-50/40 p-2" data-testid="drill-panel" data-via={pages[0]?.via} aria-live="polite">
      <div className="flex items-start justify-between gap-2">
        <div className="text-xs text-slate-700">
          <span className="font-semibold text-slate-900">
            {total === null ? "Cases" : `${total} case${total === 1 ? "" : "s"}`} · {request.label}
          </span>
          <div className="text-slate-500">{describeFilters(request.filters)}</div>
        </div>
        <button type="button" className="text-xs text-slate-500 hover:text-slate-900" onClick={onClose} aria-label="Close case list">
          ✕
        </button>
      </div>
      {error && <p className="mt-1 text-xs text-red-700">{error}</p>}
      {items.length > 0 && (
        <div className="mt-1 max-h-72 overflow-auto">
          <table className="w-full text-left text-xs" data-testid="drill-table">
            <thead className="sticky top-0 bg-slate-50 text-slate-500">
              <tr>
                <th className="py-1 pr-2 font-medium">Case</th>
                <th className="py-1 pr-2 font-medium">Title</th>
                <th className="py-1 pr-2 font-medium">Priority</th>
                <th className="py-1 pr-2 font-medium">State</th>
                <th className="py-1 pr-2 font-medium">Opened</th>
                <th className="py-1 pr-2 font-medium">SLA</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id} className="border-t border-slate-100 align-top">
                  <td className="py-1 pr-2">
                    <a className="font-medium text-blue-700 hover:underline" href={c.url} target="_blank" rel="noopener noreferrer">
                      {c.id}
                    </a>
                  </td>
                  <td className="py-1 pr-2 text-slate-800">{c.title}</td>
                  <td className="py-1 pr-2">{String(c.fields.priority ?? "")}</td>
                  <td className="py-1 pr-2">{String(c.fields.state ?? "")}</td>
                  <td className="py-1 pr-2 whitespace-nowrap">{String(c.fields.opened_at ?? "").slice(0, 10)}</td>
                  <td className="py-1 pr-2">{c.fields.sla_breached ? "breached" : "met"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!loading && !error && items.length === 0 && <p className="mt-1 text-xs text-slate-500">No cases you can access match.</p>}
      <div className="mt-1 flex items-center gap-2 text-xs">
        {loading && <span className="animate-pulse text-slate-500">Loading cases…</span>}
        {!loading && pages.at(-1)?.next_cursor && (
          <button type="button" className="btn-xs" onClick={() => void more()}>
            Load more ({items.length} of {total ?? "?"})
          </button>
        )}
      </div>
    </div>
  );
}
