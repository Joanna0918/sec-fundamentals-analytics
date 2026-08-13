import {
  CartesianGrid,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  XAxis,
  YAxis,
} from 'recharts'

import type { CompanyComparison } from '../api/contracts'
import { formatPercent, UNAVAILABLE } from '../lib/format'

interface PositioningMapProps {
  companies: CompanyComparison[]
  selectedTicker: string
}

interface PlotPoint {
  ticker: string
  growth: number
  margin: number
}

export function PositioningMap({ companies, selectedTicker }: PositioningMapProps) {
  const points: PlotPoint[] = companies
    .filter(
      (company) =>
        company.revenue_yoy_growth !== null && company.operating_margin !== null,
    )
    .map((company) => ({
      ticker: company.ticker,
      growth: company.revenue_yoy_growth as number,
      margin: company.operating_margin as number,
    }))
  const selected = points.filter((point) => point.ticker === selectedTicker)
  const peers = points.filter((point) => point.ticker !== selectedTicker)

  return (
    <section className="positioning-panel" aria-labelledby="positioning-heading">
      <div className="section-heading chart-heading">
        <div>
          <p className="utility-label">Peer positioning</p>
          <h2 id="positioning-heading">Growth × operating margin</h2>
        </div>
        <p>Crosshair: 0% growth · 20% margin</p>
      </div>
      {points.length ? (
        <>
          <div
            aria-label="Scatterplot of revenue growth and operating margin by company"
            className="positioning-chart"
            role="img"
          >
            <span className="quadrant-label quadrant-label--leaders">
              Growth + margin leaders
            </span>
            <span className="quadrant-label quadrant-label--defensive">Margin strength</span>
            <ResponsiveContainer height="100%" width="100%">
              <ScatterChart margin={{ top: 42, right: 32, bottom: 28, left: 6 }}>
                <CartesianGrid stroke="#c8d2d7" strokeDasharray="2 5" />
                <XAxis
                  dataKey="growth"
                  domain={['auto', 'auto']}
                  name="Revenue growth"
                  tickFormatter={(value: number) => formatPercent(value)}
                  tickLine={false}
                  type="number"
                />
                <YAxis
                  dataKey="margin"
                  domain={['auto', 'auto']}
                  name="Operating margin"
                  tickFormatter={(value: number) => formatPercent(value)}
                  tickLine={false}
                  type="number"
                />
                <ReferenceLine stroke="#7d8c94" strokeWidth={1.2} x={0} />
                <ReferenceLine stroke="#7d8c94" strokeWidth={1.2} y={0.2} />
                <Scatter
                  data={peers}
                  fill="#176c78"
                  isAnimationActive={false}
                  name="Peers"
                >
                  <LabelList
                    className="chart-point-label"
                    dataKey="ticker"
                    offset={10}
                    position="top"
                  />
                </Scatter>
                <Scatter
                  data={selected}
                  fill="#c5662d"
                  isAnimationActive={false}
                  name="Selected company"
                >
                  <LabelList
                    className="chart-point-label chart-point-label--selected"
                    dataKey="ticker"
                    offset={12}
                    position="top"
                  />
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
          <details className="chart-alternative">
            <summary>View positioning values</summary>
            <table>
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  <th scope="col">Revenue growth</th>
                  <th scope="col">Operating margin</th>
                </tr>
              </thead>
              <tbody>
                {companies.map((company) => (
                  <tr data-selected={company.ticker === selectedTicker} key={company.ticker}>
                    <th scope="row">{company.ticker}</th>
                    <td>{formatPercent(company.revenue_yoy_growth)}</td>
                    <td>{formatPercent(company.operating_margin)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      ) : (
        <p className="inline-empty">No peers have both positioning metrics available.</p>
      )}
      <span className="sr-only">Missing values are shown as {UNAVAILABLE} in the table.</span>
    </section>
  )
}
