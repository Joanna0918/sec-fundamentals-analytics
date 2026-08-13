import type { MetricMetadata } from '../api/contracts'
import { formatCurrency, formatDate, UNAVAILABLE } from '../lib/format'
import { metricLabel, type MatrixCell } from '../lib/presentation'

export function QualityRecordDetail({
  cell,
  metadata,
}: {
  cell: MatrixCell | null
  metadata: MetricMetadata[]
}) {
  if (!cell) {
    return (
      <section className="quality-detail" aria-live="polite">
        <p className="utility-label">Quality evidence</p>
        <h2>Select a matrix cell</h2>
        <p>Choose a company and metric position to inspect its validation record.</p>
      </section>
    )
  }
  const record = cell.record
  return (
    <section className="quality-detail" aria-live="polite">
      <p className="utility-label">Quality evidence · {cell.status.replace('-', ' ')}</p>
      <h2>{cell.ticker} · {metricLabel(cell.metric, metadata)}</h2>
      {!record ? (
        <p>No quality record was returned for this governed matrix position.</p>
      ) : (
        <>
          <p className="quality-explanation">
            {cell.status === 'available' && 'The latest annual value is present with passing returned validation signals.'}
            {cell.status === 'partial' && 'A value is present, but one or more returned quality signals require attention.'}
            {cell.status === 'missing' && 'The API explicitly reports missing coverage for this company and metric.'}
          </p>
          <dl className="quality-detail-grid">
            <div><dt>Latest annual value</dt><dd>{formatCurrency(record.latest_annual_value)}</dd></div>
            <div><dt>Fiscal year</dt><dd>FY{record.fiscal_year}</dd></div>
            <div><dt>Value source</dt><dd>{record.value_source ?? UNAVAILABLE}</dd></div>
            <div><dt>Latest filing</dt><dd>{record.latest_filing_date ? formatDate(record.latest_filing_date) : UNAVAILABLE}</dd></div>
            <div><dt>Accession</dt><dd>{record.accession_number ?? UNAVAILABLE}</dd></div>
            <div><dt>Freshness</dt><dd>{record.freshness_status}</dd></div>
          </dl>
          <details className="technical-detail">
            <summary>View technical quality detail</summary>
            <dl>
              <div><dt>Coverage status</dt><dd>{record.coverage_status}</dd></div>
              <div><dt>Validation status</dt><dd>{record.validation_status}</dd></div>
              <div><dt>dbt status</dt><dd>{record.dbt_validation_status}</dd></div>
              <div><dt>Rejected candidates</dt><dd>{record.rejected_candidate_count}</dd></div>
              <div><dt>Normalization rejections</dt><dd>{record.normalization_rejection_count}</dd></div>
              <div><dt>Conflicting facts</dt><dd>{record.conflicting_fact_count}</dd></div>
              <div><dt>Derived quarters</dt><dd>{record.derived_quarter_count}</dd></div>
            </dl>
          </details>
        </>
      )}
    </section>
  )
}
