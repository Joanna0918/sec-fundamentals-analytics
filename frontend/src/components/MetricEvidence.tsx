import type { MetricObservation } from '../api/contracts'
import { formatCurrency, formatDate, UNAVAILABLE } from '../lib/format'

export function MetricEvidence({ observation }: { observation: MetricObservation | null }) {
  return (
    <section aria-live="polite" className="evidence-panel" id="metric-evidence">
      <p className="utility-label">Value evidence</p>
      {!observation ? (
        <>
          <h2>Select a reported value</h2>
          <p>Choose a populated chart-table or annual-table value to inspect its SEC lineage.</p>
        </>
      ) : (
        <>
          <div className="evidence-heading">
            <div>
              <h2>{observation.display_name}</h2>
              <p>{observation.definition}</p>
            </div>
            <span className="source-badge" data-source={observation.value_source ?? 'unknown'}>
              {observation.value_source ?? 'Source unavailable'}
            </span>
          </div>
          <dl className="evidence-grid">
            <div>
              <dt>Reported value</dt>
              <dd>{formatCurrency(observation.value)}</dd>
            </div>
            <div>
              <dt>Fiscal period</dt>
              <dd>{`FY${observation.fiscal_year} ${observation.fiscal_period}`}</dd>
            </div>
            <div>
              <dt>Period end</dt>
              <dd>{formatDate(observation.period_end_date)}</dd>
            </div>
            <div>
              <dt>Filed</dt>
              <dd>{observation.filing_date ? formatDate(observation.filing_date) : UNAVAILABLE}</dd>
            </div>
            <div>
              <dt>Accession</dt>
              <dd>{observation.accession_number ?? UNAVAILABLE}</dd>
            </div>
            <div>
              <dt>Validation</dt>
              <dd>{observation.validation_status ?? UNAVAILABLE}</dd>
            </div>
            <div>
              <dt>Coverage</dt>
              <dd>{observation.coverage_status ?? UNAVAILABLE}</dd>
            </div>
            <div>
              <dt>Freshness</dt>
              <dd>{observation.freshness_at ? formatDate(observation.freshness_at) : UNAVAILABLE}</dd>
            </div>
            <div>
              <dt>Display unit</dt>
              <dd>{observation.display_unit}</dd>
            </div>
          </dl>
          {observation.derivation_method && (
            <p className="derivation-note">
              <strong>Derivation:</strong> {observation.derivation_method.replaceAll('_', ' ')}
            </p>
          )}
          {observation.sec_filing_url ? (
            <a
              className="evidence-link"
              href={observation.sec_filing_url}
              rel="noreferrer"
              target="_blank"
            >
              Open SEC filing (new tab)
            </a>
          ) : (
            <p className="lineage-unavailable">A filing link is unavailable for this observation.</p>
          )}
        </>
      )}
    </section>
  )
}
