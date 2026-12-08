"use client"

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import type { AIChart, AITable } from "@/lib/ai"
import { formatDate } from "@/lib/utils"

const SERIES_COLORS = ["#2563eb", "#16a34a", "#f59e0b", "#dc2626", "#7c3aed", "#0891b2"]

function formatCell(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "-"
  if (typeof value === "number") {
    return Number.isInteger(value) ? String(value) : value.toFixed(2)
  }
  // AI payloads carry ISO dates (invoice due dates, report days). Route them
  // through the shared formatter so a table cell reads 05/12/2026 like every
  // other date in the UI; anything else is passed through untouched.
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDate(value)
  return String(value)
}

export function AiTable({ table }: { table: AITable }) {
  if (!table?.columns?.length || !table?.rows?.length) return null
  return (
    <div className="mt-3 rounded-lg border border-gray-200 overflow-hidden">
      {table.title && (
        <div className="px-3 py-2 bg-gray-50 border-b border-gray-200 text-xs font-semibold text-gray-700">
          {table.title}
        </div>
      )}
      <div className="overflow-x-auto max-h-72 overflow-y-auto">
        <table className="min-w-full text-xs text-left">
          <thead className="bg-white sticky top-0">
            <tr>
              {table.columns.map((col, i) => (
                <th key={i} className="px-3 py-2 font-semibold text-gray-600 border-b border-gray-200 whitespace-nowrap">
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, ri) => (
              <tr key={ri} className={ri % 2 ? "bg-gray-50/60" : "bg-white"}>
                {table.columns.map((_, ci) => (
                  <td key={ci} className="px-3 py-1.5 text-gray-800 whitespace-nowrap">
                    {formatCell(row[ci])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function AiChartView({ chart }: { chart: AIChart }) {
  if (!chart?.labels?.length || !chart?.series?.length) return null

  const data = chart.labels.map((label, i) => {
    const row: Record<string, string | number> = { label }
    chart.series.forEach((series) => {
      row[series.name] = series.values[i] ?? 0
    })
    return row
  })

  if (chart.type === "pie") {
    const pieData = chart.labels.map((label, i) => ({
      name: label,
      value: chart.series[0]?.values[i] ?? 0,
    }))
    return (
      <div className="mt-3 rounded-lg border border-gray-200 p-3">
        {chart.title && <p className="text-xs font-semibold text-gray-700 mb-2">{chart.title}</p>}
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie data={pieData} dataKey="value" nameKey="name" outerRadius={80} label>
                {pieData.map((_, i) => (
                  <Cell key={i} fill={SERIES_COLORS[i % SERIES_COLORS.length]} />
                ))}
              </Pie>
              <Tooltip formatter={(value) => `Rs. ${Number(value).toLocaleString()}`} />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      </div>
    )
  }

  const isCurrency = chart.series.some((s) => /income|expense|amount|fee|revenue|salary|total|rs/i.test(s.name))
  const tickFormatter = (value: number) =>
    isCurrency && Math.abs(value) >= 1000 ? `${(value / 1000).toFixed(0)}k` : String(value)

  return (
    <div className="mt-3 rounded-lg border border-gray-200 p-3">
      {chart.title && <p className="text-xs font-semibold text-gray-700 mb-2">{chart.title}</p>}
      <div className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          {chart.type === "line" ? (
            <LineChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="label" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} tickFormatter={tickFormatter} width={44} />
              <Tooltip formatter={(value) => (isCurrency ? `Rs. ${Number(value).toLocaleString()}` : value)} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {chart.series.map((series, i) => (
                <Line
                  key={series.name}
                  type="monotone"
                  dataKey={series.name}
                  stroke={SERIES_COLORS[i % SERIES_COLORS.length]}
                  strokeWidth={2}
                  dot={false}
                />
              ))}
            </LineChart>
          ) : (
            <BarChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="label" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} tickFormatter={tickFormatter} width={44} />
              <Tooltip formatter={(value) => (isCurrency ? `Rs. ${Number(value).toLocaleString()}` : value)} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {chart.series.map((series, i) => (
                <Bar key={series.name} dataKey={series.name} fill={SERIES_COLORS[i % SERIES_COLORS.length]} radius={[3, 3, 0, 0]} />
              ))}
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  )
}
