"use client";

import { useState } from "react";
import type { AskScopeArgs } from "@/lib/types";

/** Human-in-the-loop form for the `ask_scope` frontend tool. */
export function ScopeForm({
  args,
  onSubmit,
  submitted,
}: {
  args: Partial<AskScopeArgs>;
  onSubmit?: (values: Record<string, string>) => void;
  submitted?: Record<string, string> | null;
}) {
  const fields = Array.isArray(args.fields) ? args.fields.filter((f) => f && f.name) : [];
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((f) => [f.name, f.default ?? f.options?.[0] ?? ""])),
  );
  const done = Boolean(submitted);

  return (
    <form
      className="w-full rounded-lg border border-blue-200 bg-blue-50/60 p-3 text-sm shadow-sm"
      data-testid="scope-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!done && onSubmit) onSubmit(values);
      }}
    >
      <p className="font-medium text-slate-900">{args.question ?? "Choose a scope"}</p>
      <div className="mt-2 flex flex-wrap gap-3">
        {fields.map((f) => {
          const id = `scope-${f.name}`;
          return (
            <label key={f.name} htmlFor={id} className="flex flex-col gap-0.5 text-xs text-slate-600">
              {f.label || f.name}
              <select
                id={id}
                className="min-w-40 rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-900 disabled:bg-slate-100"
                disabled={done || !onSubmit}
                value={(submitted ?? values)[f.name] ?? ""}
                onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
              >
                {(f.options ?? []).map((o) => (
                  <option key={o} value={o}>
                    {o}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
      </div>
      <div className="mt-3">
        {done ? (
          <span className="text-xs text-slate-600">Scope sent.</span>
        ) : (
          <button type="submit" className="btn-primary" disabled={!onSubmit || fields.length === 0}>
            Continue
          </button>
        )}
      </div>
    </form>
  );
}
