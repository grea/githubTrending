import { useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DailySnapshotPoint, RepoRankingStats } from "../types";

interface TrendChartProps {
  stats: RepoRankingStats;
  snapshots: DailySnapshotPoint[];
}

type MetricKey = "stars_total" | "stars_today";

export function TrendChart({ stats, snapshots }: TrendChartProps) {
  const [metric, setMetric] = useState<MetricKey>("stars_total");

  const isTotal = metric === "stars_total";
  const strokeColor = isTotal ? "#2563eb" : "#059669";
  const metricLabel = isTotal ? "总 Star 数" : "每日新增 Star";

  return (
    <section
      aria-labelledby="trend-section-heading"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2
          id="trend-section-heading"
          className="text-base font-semibold text-slate-900"
        >
          榜单与增长趋势
        </h2>

        <div
          role="group"
          aria-label="趋势图表指标切换"
          className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs"
        >
          <button
            type="button"
            aria-pressed={isTotal}
            onClick={() => setMetric("stars_total")}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              isTotal
                ? "bg-white text-blue-700 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            总 Star 变化
          </button>
          <button
            type="button"
            aria-pressed={!isTotal}
            onClick={() => setMetric("stars_today")}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              !isTotal
                ? "bg-white text-emerald-700 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            每日新增 Star
          </button>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
          <div className="text-xs text-slate-500">首次上榜日期</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
            {stats.first_seen_date}
          </div>
        </div>
        <div className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
          <div className="text-xs text-slate-500">累计上榜天数</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
            {stats.total_days} 天
          </div>
        </div>
        <div className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
          <div className="text-xs text-slate-500">历史最高排名</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
            {stats.best_rank !== null ? `#${stats.best_rank}` : "—"}
          </div>
        </div>
      </div>

      <div className="mt-4 h-64 w-full">
        {snapshots.length === 0 ? (
          <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-slate-200 text-sm text-slate-500">
            暂无历史快照数据
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={snapshots}
              margin={{ top: 10, right: 16, left: 4, bottom: 4 }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis
                dataKey="snapshot_date"
                tick={{ fontSize: 12, fill: "#475569" }}
              />
              <YAxis
                tick={{ fontSize: 12, fill: "#475569" }}
                width={56}
                allowDecimals={false}
              />
              <Tooltip
                formatter={(value: number | string) => [
                  new Intl.NumberFormat("en-US").format(Number(value)),
                  metricLabel,
                ]}
                labelFormatter={(label) => `日期：${label}`}
              />
              <Line
                type="monotone"
                dataKey={metric}
                name={metricLabel}
                stroke={strokeColor}
                strokeWidth={2.5}
                dot={{ r: 4, fill: strokeColor }}
                activeDot={{ r: 6 }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
}
