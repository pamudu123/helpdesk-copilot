"use client";

import { CitedText, Cites } from "../citations";
import { Badge, Card, Empty } from "./Card";

export type CompareSide = {
  number: string;
  unavailable?: boolean;
  product?: string;
  version?: string;
  priority?: string;
  state?: string;
  symptoms?: string[];
  linked_issues?: string[];
  resolution?: string;
  cites?: number[];
};

const NO_ACCESS = "Not found or you do not have access.";

function Side({ s, label }: { s: CompareSide; label: string }) {
  if (s.unavailable || !s.product) {
    return (
      <div className="rounded border border-dashed border-slate-300 bg-slate-50 p-2" data-testid={`compare-${label}`}>
        <p className="font-medium text-slate-600">{s.number || "Case"}</p>
        <p className="text-xs italic text-slate-500">{NO_ACCESS}</p>
      </div>
    );
  }
  return (
    <div className="rounded border border-slate-200 p-2" data-testid={`compare-${label}`}>
      <div className="flex flex-wrap items-center gap-1.5">
        <a className="font-medium text-blue-700 hover:underline" href={`/records/servicenow/${encodeURIComponent(s.number)}`} target="_blank" rel="noopener noreferrer">
          {s.number}
        </a>
        {s.priority && <Badge tone={s.priority === "P1" ? "red" : s.priority === "P2" ? "amber" : "slate"}>{s.priority}</Badge>}
        {s.state && <Badge tone="blue">{s.state}</Badge>}
        <Cites cites={s.cites ?? []} />
      </div>
      <p className="mt-0.5 text-xs text-slate-600">{[s.product, s.version].filter(Boolean).join(" ")}</p>
      {(s.symptoms?.length ?? 0) > 0 && (
        <ul className="mt-1 list-disc pl-4 text-xs text-slate-700">
          {s.symptoms!.map((x, i) => (
            <li key={i}>
              <CitedText text={x} />
            </li>
          ))}
        </ul>
      )}
      {(s.linked_issues?.length ?? 0) > 0 && (
        <p className="mt-1 text-xs text-slate-600">
          Linked:{" "}
          {s.linked_issues!.map((k, i) => (
            <span key={k}>
              {i > 0 && ", "}
              <a className="text-blue-700 hover:underline" href={`/records/jira/${encodeURIComponent(k)}`} target="_blank" rel="noopener noreferrer">
                {k}
              </a>
            </span>
          ))}
        </p>
      )}
      {s.resolution && (
        <p className="mt-1 text-xs text-slate-700">
          <span className="font-semibold">Resolution: </span>
          <CitedText text={s.resolution} />
        </p>
      )}
    </div>
  );
}

function List({ title, items, tone }: { title: string; items: string[]; tone: string }) {
  return (
    <div>
      <p className={`text-[11px] font-semibold uppercase ${tone}`}>{title}</p>
      {items.length ? (
        <ul className="list-disc pl-4 text-xs text-slate-700">
          {items.map((x, i) => (
            <li key={i}>
              <CitedText text={x} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs italic text-slate-500">none stated</p>
      )}
    </div>
  );
}

export function CaseCompareCard({ left, right, shared, different }: { left: CompareSide; right: CompareSide; shared: string[]; different: string[] }) {
  const comparable = !left.unavailable && !right.unavailable && !!left.product && !!right.product;
  return (
    <Card title="Case comparison" testId="card-compare">
      <div className="grid gap-2 sm:grid-cols-2">
        <Side s={left} label="left" />
        <Side s={right} label="right" />
      </div>
      {comparable ? (
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          <List title="Shared" items={shared} tone="text-emerald-700" />
          <List title="Different" items={different} tone="text-red-700" />
        </div>
      ) : (
        <div className="mt-2">
          <Empty>Only cases you can open are compared.</Empty>
        </div>
      )}
    </Card>
  );
}
