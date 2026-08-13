import type { CompanyComparison } from '../api/contracts'
import { formatPercent } from '../lib/format'

type RatioKey = 'research_and_development_ratio' | 'free_cash_flow_margin'

interface MetricRankingProps {
  companies: CompanyComparison[]
  description: string
  metric: RatioKey
  selectedTicker: string
  title: string
}

export function MetricRanking({
  companies,
  description,
  metric,
  selectedTicker,
  title,
}: MetricRankingProps) {
  const ranked = [...companies].sort((left, right) => {
    const leftValue = left[metric]
    const rightValue = right[metric]
    if (leftValue === null) return 1
    if (rightValue === null) return -1
    return rightValue - leftValue
  })
  return (
    <section className="ranking-panel" aria-labelledby={`${metric}-heading`}>
      <div className="section-heading ranking-heading">
        <div>
          <p className="utility-label">Peer ranking</p>
          <h2 id={`${metric}-heading`}>{title}</h2>
        </div>
      </div>
      <p className="ranking-description">{description}</p>
      <ol className="ranking-list">
        {ranked.map((company) => {
          const value = company[metric]
          const width = value === null ? 0 : Math.min(Math.abs(value) * 200, 100)
          return (
            <li
              data-negative={value !== null && value < 0}
              data-selected={company.ticker === selectedTicker}
              key={company.ticker}
            >
              <span className="ranking-ticker">{company.ticker}</span>
              <span className="ranking-track" aria-hidden="true">
                {value !== null && (
                  <span className="ranking-fill" style={{ width: `${width}%` }} />
                )}
              </span>
              <span className="ranking-value">{formatPercent(value)}</span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
