import type { Company, MetricMetadata } from '../api/contracts'
import { GOVERNED_METRICS, metricLabel, type MatrixCell } from '../lib/presentation'

const STATUS_LABELS = {
  available: 'Available',
  partial: 'Partial',
  missing: 'Missing',
  'no-record': 'No quality record',
} as const

interface CoverageMatrixProps {
  cells: MatrixCell[]
  companies: Company[]
  metadata: MetricMetadata[]
  selectedKey: string | null
  onSelect: (cell: MatrixCell) => void
}

export function CoverageMatrix({
  cells,
  companies,
  metadata,
  selectedKey,
  onSelect,
}: CoverageMatrixProps) {
  const metrics = [...GOVERNED_METRICS]
  return (
    <section className="matrix-section" aria-labelledby="matrix-heading">
      <div className="section-heading detail-section-heading">
        <div>
          <p className="utility-label">Coverage control</p>
          <h2 id="matrix-heading">Company × metric matrix</h2>
        </div>
        <p>40 governed positions · select a cell for evidence</p>
      </div>
      <div className="matrix-legend" aria-label="Coverage statuses">
        {Object.entries(STATUS_LABELS).map(([status, label]) => (
          <span data-status={status} key={status}><i aria-hidden="true" />{label}</span>
        ))}
      </div>
      <div
        aria-label="Company and metric coverage matrix; scroll horizontally for all metrics"
        className="matrix-scroll"
        role="region"
        tabIndex={0}
      >
        <table className="coverage-matrix">
          <thead>
            <tr>
              <th scope="col">Company</th>
              {metrics.map((metric) => (
                <th key={metric} scope="col">
                  <abbr title={metricLabel(metric, metadata)}>{metricLabel(metric, metadata)}</abbr>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {companies.map((company) => (
              <tr key={company.ticker}>
                <th scope="row">{company.ticker}</th>
                {metrics.map((metric) => {
                  const cell = cells.find(
                    (candidate) => candidate.ticker === company.ticker && candidate.metric === metric,
                  )
                  if (!cell) return <td key={metric}>—</td>
                  const key = `${cell.ticker}-${cell.metric}`
                  return (
                    <td data-status={cell.status} key={metric}>
                      <button
                        aria-label={`${company.ticker} ${metricLabel(metric, metadata)}: ${STATUS_LABELS[cell.status]}`}
                        aria-pressed={selectedKey === key}
                        onClick={() => onSelect(cell)}
                        type="button"
                      >
                        <span aria-hidden="true" className="matrix-mark" />
                        <span className="sr-only">{STATUS_LABELS[cell.status]}</span>
                      </button>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
