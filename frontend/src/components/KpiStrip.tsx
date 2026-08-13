import type { CompanySummary, MetricObservation } from '../api/contracts'
import { formatCurrency, formatFiscalYear, formatPercent } from '../lib/format'

interface KpiStripProps {
  summary: CompanySummary
}

function metric(summary: CompanySummary, key: string): MetricObservation | undefined {
  return summary.metrics.find((item) => item.metric === key)
}

interface KpiProps {
  label: string
  value: string
  detail: string
  unavailable?: boolean
}

function Kpi({ label, value, detail, unavailable = false }: KpiProps) {
  return (
    <div className="kpi" data-unavailable={unavailable}>
      <dt>{label}</dt>
      <dd>{value}</dd>
      <span>{detail}</span>
    </div>
  )
}

export function KpiStrip({ summary }: KpiStripProps) {
  const revenue = metric(summary, 'revenue')
  const freeCashFlow = metric(summary, 'free_cash_flow')
  const fiscalLabel = formatFiscalYear(summary.fiscal_year)
  return (
    <section className="company-focus" aria-labelledby="company-focus-heading">
      <div className="section-heading focus-heading">
        <div>
          <p className="utility-label">Highlighted company · {fiscalLabel}</p>
          <h2 id="company-focus-heading">{summary.company.name}</h2>
        </div>
        <p className="coverage-caption">
          {summary.metrics.filter((item) => item.value !== null).length} of{' '}
          {summary.metrics.length} governed metrics available
        </p>
      </div>
      <dl className="kpi-strip">
        <Kpi
          detail={`${fiscalLabel} reported revenue`}
          label="Revenue"
          unavailable={revenue?.value === null || !revenue}
          value={formatCurrency(revenue?.value ?? null)}
        />
        <Kpi
          detail="Versus prior fiscal year"
          label="Revenue growth"
          unavailable={summary.ratios.revenue_yoy_growth === null}
          value={formatPercent(summary.ratios.revenue_yoy_growth)}
        />
        <Kpi
          detail="Reported operating income / revenue"
          label="Operating margin"
          unavailable={summary.ratios.operating_margin === null}
          value={formatPercent(summary.ratios.operating_margin)}
        />
        <Kpi
          detail={
            freeCashFlow?.value_source === 'derived'
              ? 'Derived from operating cash flow and capex'
              : 'Reported or selected filing value'
          }
          label="Free cash flow"
          unavailable={freeCashFlow?.value === null || !freeCashFlow}
          value={formatCurrency(freeCashFlow?.value ?? null)}
        />
      </dl>
    </section>
  )
}
