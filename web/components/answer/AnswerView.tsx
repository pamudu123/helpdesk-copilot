"use client";

import type { Answer } from "@/lib/types";
import { CitedText, Cites } from "../citations";
import { Badge, Card, Empty } from "./Card";
import { ChartCard } from "./ChartCard";
import { DraftCard } from "./DraftCard";
import { EngineeringCard } from "./EngineeringCard";

function recordHref(id: string): string | undefined {
  if (/^CS\d+$/i.test(id)) return `/records/servicenow/${id}`;
  if (/^[A-Z]+-\d+$/.test(id) && !id.startsWith("DOC-")) return `/records/jira/${id}`;
  if (/^DOC-\d+$/.test(id)) return `/records/sharepoint/${id}`;
  return undefined;
}

function RecordLink({ id }: { id: string }) {
  const href = recordHref(id);
  if (!href) return <span className="font-medium">{id}</span>;
  return (
    <a className="font-medium text-blue-700 hover:underline" href={href} target="_blank" rel="noopener noreferrer">
      {id}
    </a>
  );
}

export function CaseSummaryCard({ s }: { s: NonNullable<Answer["summary"]> }) {
  return (
    <Card title="Case summary" testId="card-summary">
      <div className="flex flex-wrap items-center gap-2">
        <RecordLink id={s.number} />
        <Badge tone={s.priority === "P1" ? "red" : s.priority === "P2" ? "amber" : "slate"}>{s.priority}</Badge>
        <Badge tone="blue">{s.state}</Badge>
        {s.sla && <Badge tone={/breach|overdue/i.test(s.sla) ? "red" : "violet"}>SLA {s.sla}</Badge>}
      </div>
      <p className="mt-1 text-xs text-slate-600">
        {[s.customer, `${s.product} ${s.version}`].filter(Boolean).join(" · ")}
      </p>
      <p className="mt-1">
        <CitedText text={s.problem} />
        <Cites cites={s.cites} />
      </p>
    </Card>
  );
}

export function TimelineCard({ items }: { items: NonNullable<Answer["timeline"]> }) {
  return (
    <Card title="Timeline" testId="card-timeline">
      {items.length === 0 ? (
        <Empty>No dated events found.</Empty>
      ) : (
        <ol className="relative ml-1 space-y-1.5 border-l border-slate-200 pl-3">
          {items.map((t, i) => (
            <li key={i} className="relative">
              <span className="absolute -left-[17px] top-1.5 h-2 w-2 rounded-full bg-slate-400" />
              <span className="mr-2 inline-block min-w-20 font-mono text-xs text-slate-500">{t.date}</span>
              <CitedText text={t.event} />
              <Cites cites={t.cites} />
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export function KnowledgeCard({ items }: { items: NonNullable<Answer["knowledge"]> }) {
  return (
    <Card title="Knowledge" testId="card-knowledge">
      {items.length === 0 ? (
        <Empty>No applicable documents found.</Empty>
      ) : (
        <ul className="space-y-1.5">
          {items.map((k) => (
            <li key={k.id}>
              <RecordLink id={k.id} /> <span>{k.title}</span>
              {k.applies_to && (
                <span className="ml-2">
                  <Badge tone="slate">applies to {k.applies_to}</Badge>
                </span>
              )}
              <Cites cites={k.cites} />
              {k.note && <p className="text-xs text-slate-600"><CitedText text={k.note} /></p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function SimilarCases({ items }: { items: NonNullable<Answer["similar"]> }) {
  return (
    <Card title="Similar cases" testId="card-similar">
      {items.length === 0 ? (
        <Empty>No similar cases found.</Empty>
      ) : (
        <ul className="space-y-2">
          {items.map((c, i) => (
            <li key={c.id ?? `r${i}`} className={c.redacted ? "rounded border border-dashed border-slate-300 bg-slate-50 p-2" : ""}>
              <div className="flex flex-wrap items-center gap-2">
                {c.redacted || !c.id ? (
                  <Badge tone="slate">other customer — resolution only</Badge>
                ) : (
                  <RecordLink id={c.id} />
                )}
                {typeof c.similarity === "number" && (
                  <span className="text-xs text-slate-500">similarity {c.similarity.toFixed(2)}</span>
                )}
                <Cites cites={c.cites} />
              </div>
              <p className="text-sm"><CitedText text={c.summary} /></p>
              {c.resolution && (
                <p className="text-xs text-slate-600">
                  <span className="font-medium">Resolution:</span> <CitedText text={c.resolution} />
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function Hypotheses({ items }: { items: NonNullable<Answer["hypotheses"]> }) {
  return (
    <Card title="Likely cause (hypothesis)" testId="card-hypotheses">
      {items.length === 0 ? (
        <Empty>No hypothesis offered.</Empty>
      ) : (
        <ul className="space-y-2">
          {items.map((h, i) => (
            <li key={i}>
              <div>
                <Badge tone="violet">hypothesis</Badge> <span><CitedText text={h.statement} /></span>
                <Cites cites={h.cites} />
              </div>
              <div className="mt-1 grid gap-2 sm:grid-cols-2">
                <div>
                  <p className="text-[11px] font-semibold uppercase text-emerald-700">Supporting</p>
                  {h.support.length ? (
                    <ul className="list-disc pl-4 text-xs text-slate-700">
                      {h.support.map((x, j) => <li key={j}><CitedText text={x} /></li>)}
                    </ul>
                  ) : (
                    <p className="text-xs italic text-slate-500">none stated</p>
                  )}
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase text-red-700">Against / not yet confirmed</p>
                  {h.against.length ? (
                    <ul className="list-disc pl-4 text-xs text-slate-700">
                      {h.against.map((x, j) => <li key={j}><CitedText text={x} /></li>)}
                    </ul>
                  ) : (
                    <p className="text-xs italic text-slate-500">none found</p>
                  )}
                </div>
              </div>
              {(h.ruled_out?.length ?? 0) > 0 && (
                <div className="mt-1" data-testid="ruled-out">
                  <p className="text-[11px] font-semibold uppercase text-slate-500">Ruled out</p>
                  <ul className="pl-4 text-xs text-slate-500">
                    {h.ruled_out!.map((x, j) => (
                      <li key={j}>
                        <s>
                          <CitedText text={x} />
                        </s>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function NextSteps({ items }: { items: NonNullable<Answer["next_steps"]> }) {
  return (
    <Card title="Next steps" testId="card-next-steps">
      {items.length === 0 ? (
        <Empty>No next steps suggested.</Empty>
      ) : (
        <ol className="list-decimal space-y-1 pl-5">
          {items.map((s, i) => (
            <li key={i}>
              <CitedText text={s.action} />
              <Cites cites={s.cites} />
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export function TableCard({ table }: { table: NonNullable<Answer["table"]> }) {
  return (
    <Card title="Table" testId="card-table">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
              {table.columns.map((c, j) => (
                <th key={c} className={`px-2 py-1 font-semibold ${typeof table.rows[0]?.[j] === "number" ? "text-right" : ""}`}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((r, i) => (
              <tr key={i} className="border-b border-slate-100 last:border-0">
                {r.map((cell, j) => (
                  <td key={j} className={`px-2 py-1 ${typeof cell === "number" ? "text-right tabular-nums" : ""}`}>
                    {typeof cell === "number" ? cell.toLocaleString("en-US") : cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {table.note && <p className="mt-1 text-xs text-slate-500">{table.note}</p>}
    </Card>
  );
}

/** Shown only when something is actually missing; an empty list renders nothing. */
export function GapsCard({ gaps }: { gaps: string[] }) {
  const items = gaps.filter((g) => typeof g === "string" && g.trim() !== "");
  if (items.length === 0) return null;
  return (
    <Card title="Gaps" testId="card-gaps" tone="warn">
      <ul className="list-disc space-y-0.5 pl-5">
        {items.map((g, i) => <li key={i}><CitedText text={g} /></li>)}
      </ul>
    </Card>
  );
}

/**
 * Renders an Answer in the TSD §4.2 order. For case answers, sections the agent sent as
 * empty arrays render an explicit "none" message; absent sections are skipped. Gaps show only when non-empty.
 */
export function AnswerView({ answer }: { answer: Answer }) {
  const a = answer;
  const isCase = a.kind === "case";
  return (
    <div className="flex w-full flex-col gap-2" data-testid="answer">
      {a.title && <h2 className="text-sm font-semibold text-slate-900">{a.title}</h2>}
      {a.summary && <CaseSummaryCard s={a.summary} />}
      {(a.timeline || isCase) && <TimelineCard items={a.timeline ?? []} />}
      {(a.engineering || isCase) && <EngineeringCard items={a.engineering ?? []} />}
      {(a.knowledge || isCase) && <KnowledgeCard items={a.knowledge ?? []} />}
      {(a.similar || isCase) && <SimilarCases items={a.similar ?? []} />}
      {(a.hypotheses || isCase) && <Hypotheses items={a.hypotheses ?? []} />}
      {(a.next_steps || isCase) && <NextSteps items={a.next_steps ?? []} />}
      {/* Models sometimes send empty placeholder objects; render only sections with content. */}
      {a.table && (a.table.columns?.length ?? 0) > 0 && (a.table.rows?.length ?? 0) > 0 && <TableCard table={a.table} />}
      {a.chart && (a.chart.series?.length ?? 0) > 0 && (a.chart.labels?.length ?? 0) > 0 && <ChartCard chart={a.chart} />}
      {a.draft && (a.draft.text ?? "").trim() !== "" && <DraftCard draft={a.draft} />}
      <GapsCard gaps={Array.isArray(a.gaps) ? a.gaps : []} />
    </div>
  );
}
