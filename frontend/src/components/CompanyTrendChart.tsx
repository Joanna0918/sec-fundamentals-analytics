import { useMemo, useState, type CSSProperties } from 'react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { MetricObservation } from '../api/contracts'
import { formatCurrency, UNAVAILABLE } from '../lib/format'
import { observationMap, type PeriodKey } from '../lib/presentation'

const SERIES = [
  { metric: 'revenue', label: 'Revenue', color: '#176c78' },
  { metric: 'operating_income', label: 'Operating income', color: '#c5662d' },
  { metric: 'net_income', label: 'Net income', color: '#5b6c76' },
] as const

interface CompanyTrendChartProps {
  observations: MetricObservation[]
  periods: PeriodKey[]
  onEvidence: (observation: MetricObservation) => void
}

export function CompanyTrendChart({
  observations,
  periods,
  onEvidence,
}: CompanyTrendChartProps) {
  const [visible, setVisible] = useState<Record<string, boolean>>({
    revenue: true,
    operating_income: true,
    net_income: true,
  })
  const values = useMemo(() => observationMap(observations), [observations])
  const chartData = useMemo(
    () =>
      periods.map((period) => {
        const row: Record<string, string | number | null> = { period: period.label }
        SERIES.forEach(({ metric }) => {
          const value = values.get(`${period.key}-${metric}`)?.value ?? null
          row[metric] = value === null ? null : Number(value)
        })
        return row
      }),
    [periods, values],
  )

  return (
    <section className="trend-section" aria-labelledby="trend-heading">
      <div className="section-heading detail-section-heading">
        <div>
          <p className="utility-label">Quarterly operating record</p>
          <h2 id="trend-heading">Revenue and profitability</h2>
        </div>
        <p>Latest twelve returned fiscal quarters</p>
      </div>
      <div aria-label="Trend series" className="series-controls">
        {SERIES.map((series) => (
          <button
            aria-pressed={visible[series.metric]}
            key={series.metric}
            onClick={() =>
              setVisible((current) => ({
                ...current,
                [series.metric]: !current[series.metric],
              }))
            }
            style={{ '--series-color': series.color } as CSSProperties}
            type="button"
          >
            {series.label}
          </button>
        ))}
      </div>
      <div
        aria-label="Quarterly revenue, operating income, and net income trend"
        className="trend-chart"
        role="img"
      >
        <ResponsiveContainer height="100%" width="100%">
          <LineChart data={chartData} margin={{ top: 24, right: 26, bottom: 10, left: 14 }}>
            <CartesianGrid stroke="#c8d2d7" strokeDasharray="2 5" />
            <XAxis
              dataKey="period"
              interval="preserveStartEnd"
              minTickGap={30}
              tickLine={false}
            />
            <YAxis
              tickFormatter={(value: number) => formatCurrency(String(value))}
              tickLine={false}
              width={72}
            />
            <Tooltip formatter={(value) => formatCurrency(String(value))} />
            <Legend />
            {SERIES.map((series) =>
              visible[series.metric] ? (
                <Line
                  connectNulls={false}
                  dataKey={series.metric}
                  dot={{ r: 3 }}
                  isAnimationActive={false}
                  key={series.metric}
                  name={series.label}
                  stroke={series.color}
                  strokeWidth={2}
                  type="linear"
                />
              ) : null,
            )}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <details className="chart-alternative trend-alternative">
        <summary>View quarterly values and evidence</summary>
        <div className="table-scroll" role="region" tabIndex={0} aria-label="Quarterly trend values">
          <table>
            <thead>
              <tr>
                <th scope="col">Fiscal period</th>
                {SERIES.map((series) => <th key={series.metric} scope="col">{series.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {periods.map((period) => (
                <tr key={period.key}>
                  <th scope="row">{period.label}</th>
                  {SERIES.map((series) => {
                    const observation = values.get(`${period.key}-${series.metric}`)
                    return (
                      <td key={series.metric}>
                        {observation && observation.value !== null ? (
                          <button
                            aria-controls="metric-evidence"
                            className="value-button"
                            onClick={() => onEvidence(observation)}
                            type="button"
                          >
                            {formatCurrency(observation.value)}
                          </button>
                        ) : UNAVAILABLE}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}
