import type { ReactNode } from "react";

export function Card({
  title,
  children,
  testId,
  tone = "default",
  right,
}: {
  title: string;
  children: ReactNode;
  testId?: string;
  tone?: "default" | "warn" | "muted";
  right?: ReactNode;
}) {
  const toneCls =
    tone === "warn"
      ? "border-amber-300 bg-amber-50"
      : tone === "muted"
        ? "border-slate-200 bg-slate-50"
        : "border-slate-200 bg-white";
  return (
    <section className={`ci-card rounded-lg border ${toneCls} shadow-sm`} data-testid={testId} aria-label={title}>
      <header className="flex items-center justify-between border-b border-slate-100 px-3 py-1.5">
        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h3>
        {right}
      </header>
      <div className="px-3 py-2 text-sm text-slate-800">{children}</div>
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm italic text-slate-500">{children}</p>;
}

export function Badge({ children, tone }: { children: ReactNode; tone: "green" | "amber" | "slate" | "blue" | "red" | "violet" }) {
  const cls = {
    green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    amber: "bg-amber-50 text-amber-800 ring-amber-200",
    slate: "bg-slate-100 text-slate-700 ring-slate-200",
    blue: "bg-blue-50 text-blue-700 ring-blue-200",
    red: "bg-red-50 text-red-700 ring-red-200",
    violet: "bg-violet-50 text-violet-700 ring-violet-200",
  }[tone];
  return (
    <span className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${cls}`}>
      {children}
    </span>
  );
}
