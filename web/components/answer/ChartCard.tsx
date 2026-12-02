"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Answer } from "@/lib/types";
import { Card } from "./Card";

const COLORS = ["#2563eb", "#f59e0b", "#10b981", "#8b5cf6", "#ef4444"];

export function ChartCard({ chart }: { chart: NonNullable<Answer["chart"]> }) {
  const data = chart.labels.map((label, i) => {
    const row: Record<string, string | number> = { label };
    for (const s of chart.series) row[s.name] = s.values[i] ?? 0;
    return row;
  });
  const Chart = chart.type === "line" ? LineChart : BarChart;
  return (
    <Card title="Chart" testId="card-chart">
      <div className="h-56 w-full" role="img" aria-label={`${chart.type} chart by ${chart.x}`}>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 480, height: 224 }}>
          <Chart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="label" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} width={44} />
            <Tooltip />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {chart.series.map((s, i) =>
              chart.type === "line" ? (
                <Line key={s.name} type="monotone" dataKey={s.name} stroke={COLORS[i % COLORS.length]} strokeWidth={2} dot={false} isAnimationActive={false} />
              ) : (
                <Bar key={s.name} dataKey={s.name} fill={COLORS[i % COLORS.length]} isAnimationActive={false} />
              ),
            )}
          </Chart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-xs text-slate-500">x: {chart.x}</p>
    </Card>
  );
}
