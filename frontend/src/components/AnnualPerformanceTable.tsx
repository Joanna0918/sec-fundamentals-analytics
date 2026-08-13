import type { MetricMetadata, MetricObservation } from '../api/contracts'
import { formatCurrency, UNAVAILABLE } from '../lib/format'
import {
  GOVERNED_METRICS,
  metricLabel,
  observationMap,
  type PeriodKey,
} from '../lib/presentation'

interface AnnualPerformanceTableProps {
  metadata: MetricMetadata[]
  observations: MetricObservation[]
  periods: PeriodKey[]
  onEvidence: (observation: MetricObservation) => void
}

export function AnnualPerformanceTable({
  metadata,
  observations,
  periods,
  onEvidence,
}: AnnualPerformanceTableProps) {
  const values = observationMap(observations)
  return (
    <section className="annual-section" aria-labelledby="annual-heading">
      <div className="section-heading detail-section-heading">
        <div>
          <p className="utility-label">Annual operating record</p>
          <h2 id="annual-heading">Five-year performance</h2>
        </div>
        <p>Eight governed metrics · issuer fiscal years</p>
      </div>
      <div
        aria-label="Annual operating performance; scroll horizontally for all fiscal years"
        className="table-scroll"
        role="region"
        tabIndex={0}
      >
        <table className="annual-table">
          <thead>
            <tr>
              <th scope="col">Metric</th>
              {periods.map((period) => (
                <th key={period.key} scope="col">{period.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {GOVERNED_METRICS.map((metric) => {
              const definition = metadata.find((item) => item.metric === metric)
              return (
                <tr key={metric}>
                  <th scope="row">
                    <span>{metricLabel(metric, metadata)}</span>
                    {definition && (
                      <details className="definition-disclosure">
                        <summary>Definition</summary>
                        <p>{definition.definition}</p>
                      </details>
                    )}
                  </th>
                  {periods.map((period) => {
                    const observation = values.get(`${period.key}-${metric}`)
                    return (
                      <td key={period.key}>
                        {observation && observation.value !== null ? (
                          <button
                            aria-controls="metric-evidence"
                            className="value-button"
                            onClick={() => onEvidence(observation)}
                            type="button"
                          >
                            {formatCurrency(observation.value)}
                          </button>
                        ) : (
                          <span className="unavailable-value">{UNAVAILABLE}</span>
                        )}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
