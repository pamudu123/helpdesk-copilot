"use client";

import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { filtersFor, type DrillSpec } from "@/lib/drill";
import { DrillPanel, type DrillRequest } from "./DrillPanel";

export const COLORS = ["#2563eb", "#f59e0b", "#10b981", "#8b5cf6", "#ef4444", "#0ea5e9", "#64748b"];

export type SeriesDef = string | { key: string; label?: string; color?: string };
export type DrillChartProps = {
  chartType: "bar" | "line" | "area" | "pie" | "donut";
  title?: string;
  data: Record<string, string | number | null>[];
  xKey: string;
  series: SeriesDef[];
  showValueLabels?: boolean;
  stacked?: boolean;
  height?: number;
  layout?: "horizontal" | "vertical";
  drill?: DrillSpec;
};

const norm = (s: SeriesDef) => (typeof s === "string" ? { key: s, label: s } : { key: s.key, label: s.label ?? s.key, color: s.color });

/** Clickable chart: a click on a bar / slice / point lists the exact cases behind it. */
export function DrillChart(p: DrillChartProps) {
  const [req, setReq] = useState<DrillRequest | null>(null);
  const series = (p.series ?? []).map(norm);
  const data = Array.isArray(p.data) ? p.data : [];
  const height = Math.min(Math.max(p.height ?? 220, 140), 480);
  const categories = data.map((d) => d[p.xKey]).filter((c) => c !== null && c !== undefined).map(String);

  const open = (category: string | undefined, seriesKey?: string) => {
    if (category === undefined) return;
    const filters = filtersFor(p.drill, category, seriesKey);
    if (!filters) return;
    const s = series.find((x) => x.key === seriesKey);
    setReq({ label: s && series.length > 1 ? `${category} · ${s.label}` : category, filters });
  };
  const drillable = !!p.drill && categories.some((c) => filtersFor(p.drill, c, series[0]?.key) !== null);

  // Chips: the accessible (and keyboard) way to drill; one per category × series, capped.
  const chips: { category: string; seriesKey: string; label: string }[] = [];
  if (drillable) {
    const seriesForChips = p.chartType === "pie" || p.chartType === "donut" ? series.slice(0, 1) : series;
    for (const row of data) {
      const raw = row[p.xKey];
      if (raw === null || raw === undefined) continue;
      const c = String(raw);
      for (const s of seriesForChips) {
        const v = row[s.key];
        if (typeof v === "number" && v === 0) continue; // nothing to list
        if (filtersFor(p.drill, c, s.key)) chips.push({ category: c, seriesKey: s.key, label: seriesForChips.length > 1 ? `${c} · ${s.label}` : c });
      }
    }
  }

  return (
    <div className="ci-drill-chart w-full rounded-md border border-slate-200 bg-white p-2" data-testid="drill-chart">
      {p.title && <p className="mb-1 text-sm font-semibold text-slate-900">{p.title}</p>}
      <div style={{ height }} className={`w-full ${drillable ? "cursor-pointer" : ""}`} role="img" aria-label={`${p.chartType} chart${p.title ? `: ${p.title}` : ""}`}>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 520, height }}>
          {renderChart(p, data, series, open)}
        </ResponsiveContainer>
      </div>
      {drillable && chips.length > 0 && chips.length <= 24 && (
        <div className="ci-no-print mt-1 flex flex-wrap items-center gap-1 text-[11px] text-slate-500" data-testid="drill-chips">
          <span>List cases:</span>
          {chips.map((c) => (
            <button key={`${c.category}|${c.seriesKey}`} type="button" className="rounded border border-slate-200 px-1.5 py-0.5 text-slate-700 hover:border-blue-400 hover:text-blue-700" onClick={() => open(c.category, c.seriesKey)}>
              {c.label}
            </button>
          ))}
        </div>
      )}
      {drillable && chips.length > 24 && <p className="ci-no-print mt-1 text-[11px] text-slate-500">Click a bar or slice to list its cases.</p>}
      {req && <DrillPanel key={JSON.stringify(req.filters)} request={req} onClose={() => setReq(null)} />}
    </div>
  );
}

type Open = (category: string | undefined, seriesKey?: string) => void;
type S = { key: string; label: string; color?: string };

function categoryOf(entry: unknown, xKey: string): string | undefined {
  const e = entry as { payload?: Record<string, unknown>; name?: unknown; [k: string]: unknown } | undefined;
  const v = e?.payload?.[xKey] ?? e?.[xKey] ?? e?.name;
  return v === undefined || v === null ? undefined : String(v);
}

function renderChart(p: DrillChartProps, data: DrillChartProps["data"], series: S[], open: Open) {
  const color = (s: S, i: number) => s.color ?? COLORS[i % COLORS.length];
  if (p.chartType === "pie" || p.chartType === "donut") {
    const s = series[0];
    return (
      <PieChart>
        <Tooltip />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        {s && (
          <Pie
            data={data}
            dataKey={s.key}
            nameKey={p.xKey}
            innerRadius={p.chartType === "donut" ? "50%" : 0}
            outerRadius="80%"
            isAnimationActive={false}
            label={p.showValueLabels ? { fontSize: 11 } : false}
            onClick={(entry) => open(categoryOf(entry, p.xKey), s.key)}
          >
            {data.map((_, i) => (
              <Cell key={i} fill={COLORS[i % COLORS.length]} />
            ))}
          </Pie>
        )}
      </PieChart>
    );
  }
  const horizontal = p.layout === "horizontal" && p.chartType === "bar";
  const axes = horizontal ? (
    <>
      <XAxis type="number" tick={{ fontSize: 11 }} allowDecimals={false} />
      <YAxis type="category" dataKey={p.xKey} tick={{ fontSize: 11 }} width={120} />
    </>
  ) : (
    <>
      <XAxis dataKey={p.xKey} tick={{ fontSize: 11 }} />
      <YAxis tick={{ fontSize: 11 }} width={40} allowDecimals={false} />
    </>
  );
  const common = {
    data,
    margin: { top: 16, right: 8, bottom: 4, left: 0 },
    layout: horizontal ? ("vertical" as const) : ("horizontal" as const),
  };
  if (p.chartType === "bar") {
    return (
      <BarChart {...common}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        {axes}
        <Tooltip cursor={{ fill: "#f1f5f9" }} />
        {series.length > 1 && <Legend wrapperStyle={{ fontSize: 11 }} />}
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={color(s, i)} stackId={p.stacked ? "a" : undefined} isAnimationActive={false} onClick={(entry) => open(categoryOf(entry, p.xKey), s.key)}>
            {p.showValueLabels && <LabelList dataKey={s.key} position={p.stacked ? "center" : horizontal ? "right" : "top"} style={{ fontSize: 10 }} />}
          </Bar>
        ))}
      </BarChart>
    );
  }
  const Chart = p.chartType === "area" ? AreaChart : LineChart;
  return (
    <Chart
      {...common}
      onClick={(state: unknown) => {
        const st = state as { activeLabel?: unknown } | null;
        if (st?.activeLabel !== undefined && st?.activeLabel !== null) open(String(st.activeLabel), series[0]?.key);
      }}
    >
      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
      {axes}
      <Tooltip />
      {series.length > 1 && <Legend wrapperStyle={{ fontSize: 11 }} />}
      {series.map((s, i) =>
        p.chartType === "area" ? (
          <Area key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={color(s, i)} fill={color(s, i)} fillOpacity={0.15} stackId={p.stacked ? "a" : undefined} isAnimationActive={false} />
        ) : (
          <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={color(s, i)} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false}>
            {p.showValueLabels && <LabelList dataKey={s.key} position="top" style={{ fontSize: 10 }} />}
          </Line>
        ),
      )}
    </Chart>
  );
}

// ---------- TrendChart ----------

export type TrendPoint = { bucket: string; count: number; threshold?: number | null; baseline?: number | null; spike?: boolean; partial?: boolean };
export type TrendChartProps = {
  title?: string;
  bucket: "week" | "month";
  points: TrendPoint[];
  releases?: { bucket: string; label: string }[];
  drill?: { filters?: DrillSpec["filters"] };
  height?: number;
};

/** Counts per week / month from servicenow_case_trend, spikes in red, Jira releases as markers. */
export function TrendChart(p: TrendChartProps) {
  const [req, setReq] = useState<DrillRequest | null>(null);
  const points = Array.isArray(p.points) ? p.points : [];
  const data = points.map((pt) => ({ ...pt, spikeCount: pt.spike ? pt.count : null }));
  const buckets = new Set(points.map((pt) => pt.bucket));
  const releases = (p.releases ?? []).filter((r) => buckets.has(r.bucket));
  const spec: DrillSpec | undefined = p.drill ? { filters: p.drill.filters ?? {}, groupBy: p.bucket } : undefined;
  const height = Math.min(Math.max(p.height ?? 240, 160), 480);
  const open = (bucket: string) => {
    const filters = filtersFor(spec, bucket);
    if (filters) setReq({ label: `${p.bucket === "week" ? "Week of " : ""}${bucket}`, filters });
  };
  const spikes = points.filter((pt) => pt.spike);
  return (
    <div className="ci-drill-chart w-full rounded-md border border-slate-200 bg-white p-2" data-testid="trend-chart">
      {p.title && <p className="mb-1 text-sm font-semibold text-slate-900">{p.title}</p>}
      <div style={{ height }} className={`w-full ${spec ? "cursor-pointer" : ""}`} role="img" aria-label={`Trend per ${p.bucket}${p.title ? `: ${p.title}` : ""}`}>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 520, height }}>
          <ComposedChart
            data={data}
            margin={{ top: 16, right: 12, bottom: 4, left: 0 }}
            onClick={(state: unknown) => {
              const st = state as { activeLabel?: unknown } | null;
              if (st?.activeLabel !== undefined && st?.activeLabel !== null) open(String(st.activeLabel));
            }}
          >
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="bucket" tick={{ fontSize: 10 }} />
            <YAxis tick={{ fontSize: 11 }} width={36} allowDecimals={false} />
            <Tooltip />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {releases.map((r) => (
              <ReferenceLine key={r.bucket + r.label} x={r.bucket} stroke="#94a3b8" strokeDasharray="4 3" label={{ value: r.label, position: "insideTopLeft", fontSize: 10, fill: "#64748b" }} />
            ))}
            <Line type="monotone" dataKey="count" name="Cases" stroke="#2563eb" strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
            {points.some((pt) => typeof pt.threshold === "number") && (
              <Line type="stepAfter" dataKey="threshold" name="Spike threshold" stroke="#f59e0b" strokeDasharray="5 4" dot={false} isAnimationActive={false} connectNulls />
            )}
            <Scatter dataKey="spikeCount" name="Spike" fill="#dc2626" isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {spec && (
        <div className="ci-no-print mt-1 flex flex-wrap items-center gap-1 text-[11px] text-slate-500" data-testid="drill-chips">
          <span>{spikes.length ? "List cases (spikes):" : "Click a point to list its cases"}</span>
          {spikes.map((s) => (
            <button key={s.bucket} type="button" className="rounded border border-red-200 px-1.5 py-0.5 text-red-700 hover:border-red-400" onClick={() => open(s.bucket)}>
              {s.bucket} ({s.count})
            </button>
          ))}
          {points.length > 0 && (
            <button type="button" className="rounded border border-slate-200 px-1.5 py-0.5 text-slate-700 hover:border-blue-400" onClick={() => open(points[points.length - 1].bucket)}>
              Latest: {points[points.length - 1].bucket}
            </button>
          )}
        </div>
      )}
      {req && <DrillPanel key={JSON.stringify(req.filters)} request={req} onClose={() => setReq(null)} />}
    </div>
  );
}
