import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import type { DataHealthApi } from '../../api/client'
import { AppShell } from '../../components/AppShell'
import { CoverageMatrix } from '../../components/CoverageMatrix'
import { LineageSummary } from '../../components/LineageSummary'
import { Breadcrumbs } from '../../components/ProductNav'
import { QualityRecordDetail } from '../../components/QualityRecordDetail'
import { DataNotice, ErrorState, LoadingState } from '../../components/States'
import { formatDate, isStale } from '../../lib/format'
import { metricLabel, type MatrixCell } from '../../lib/presentation'
import { useDataHealth } from './useDataHealth'

export function DataHealthPage({ api }: { api?: DataHealthApi }) {
  const health = useDataHealth(api)
  const [selected, setSelected] = useState<MatrixCell | null>(null)
  const [companyFilter, setCompanyFilter] = useState('all')
  const [metricFilter, setMetricFilter] = useState('all')

  useEffect(() => {
    if (!health.matrix.length) return
    setSelected((current) => {
      if (current) {
        return health.matrix.find(
          (cell) => cell.ticker === current.ticker && cell.metric === current.metric,
        ) ?? null
      }
      return health.matrix.find((cell) => cell.status !== 'available') ?? health.matrix[0]
    })
  }, [health.matrix])

  const filtered = useMemo(
    () =>
      health.quality.filter(
        (record) =>
          (companyFilter === 'all' || record.ticker === companyFilter) &&
          (metricFilter === 'all' || record.metric === metricFilter),
      ),
    [companyFilter, health.quality, metricFilter],
  )

  if (health.state === 'loading') {
    return (
      <AppShell pageTitle="Data health" registerLabel="Coverage" registerValue="5 × 8">
        <LoadingState label="Loading data health" />
      </AppShell>
    )
  }
  if (health.state === 'error' || !health.publication) {
    return (
      <AppShell pageTitle="Data health" registerLabel="Coverage" registerValue="Unavailable">
        <main className="dashboard">
          <ErrorState
            message={health.error ?? 'Quality records are unavailable.'}
            onRetry={health.retry}
            title="Data health could not be loaded"
          />
        </main>
      </AppShell>
    )
  }

  const dbtValidated =
    health.quality.length > 0 &&
    health.quality.every((record) =>
      record.dbt_validation_status.toLowerCase().includes('validated'),
    )
  const selectedKey = selected ? `${selected.ticker}-${selected.metric}` : null

  return (
    <AppShell
      pageTitle="Data health"
      publishedAt={health.publication.published_at}
      registerLabel="Coverage"
      registerValue="5 × 8"
    >
      <main className="dashboard health-dashboard">
        <Breadcrumbs items={[{ label: 'Peer overview', to: '/' }, { label: 'Data health' }]} />
        <header className="health-context">
          <div>
            <p className="utility-label">Published quality register</p>
            <h2>Coverage, validation, and lineage</h2>
            <p>Latest successful publication: {formatDate(health.publication.published_at)}</p>
          </div>
          <Link to={selected ? `/companies/${selected.ticker}` : '/'}>
            {selected ? `Open ${selected.ticker} detail` : 'Return to peer overview'}
          </Link>
        </header>

        <div className="notice-stack">
          {!health.quality.length && (
            <DataNotice title="No quality records returned" tone="warning">
              All governed positions remain visible as no quality record; the interface does not infer availability.
            </DataNotice>
          )}
          {isStale(health.publication.published_at) && (
            <DataNotice title="Snapshot refresh recommended" tone="warning">
              The latest successful publication is more than seven days old. Returned quality states remain visible.
            </DataNotice>
          )}
        </div>

        <section className="quality-register" aria-label="Quality summary">
          <dl>
            <div data-status="available"><dt>Available</dt><dd>{health.totals.available}</dd></div>
            <div data-status="partial"><dt>Partial</dt><dd>{health.totals.partial}</dd></div>
            <div data-status="missing"><dt>Missing</dt><dd>{health.totals.missing}</dd></div>
            <div data-status="no-record"><dt>No record</dt><dd>{health.totals.noRecord}</dd></div>
            <div><dt>Rejected</dt><dd>{health.totals.rejectedCandidates}</dd></div>
            <div><dt>Normalization</dt><dd>{health.totals.normalizationRejections}</dd></div>
            <div><dt>Conflicts</dt><dd>{health.totals.conflicts}</dd></div>
            <div><dt>Derived quarters</dt><dd>{health.totals.derivedQuarters}</dd></div>
          </dl>
        </section>

        <div className="matrix-detail-grid">
          <CoverageMatrix
            cells={health.matrix}
            companies={health.companies}
            metadata={health.metadata}
            onSelect={setSelected}
            selectedKey={selectedKey}
          />
          <QualityRecordDetail cell={selected} metadata={health.metadata} />
        </div>

        <section className="audit-section" aria-labelledby="audit-heading">
          <div className="section-heading detail-section-heading">
            <div>
              <p className="utility-label">Engineering audit</p>
              <h2 id="audit-heading">Returned quality records</h2>
            </div>
            <p>Plain-language status · technical detail on demand</p>
          </div>
          <div className="audit-filters">
            <label>
              Company
              <select value={companyFilter} onChange={(event) => setCompanyFilter(event.target.value)}>
                <option value="all">All companies</option>
                {health.companies.map((company) => <option key={company.ticker} value={company.ticker}>{company.ticker}</option>)}
              </select>
            </label>
            <label>
              Metric
              <select value={metricFilter} onChange={(event) => setMetricFilter(event.target.value)}>
                <option value="all">All metrics</option>
                {health.metadata.map((metric) => <option key={metric.metric} value={metric.metric}>{metric.display_name}</option>)}
              </select>
            </label>
          </div>
          <div className="audit-list">
            {filtered.length ? filtered.map((record) => {
              const hasAttention =
                record.coverage_status !== 'available' ||
                record.rejected_candidate_count > 0 ||
                record.normalization_rejection_count > 0 ||
                record.conflicting_fact_count > 0
              return (
                <details key={`${record.ticker}-${record.metric}`}>
                  <summary>
                    <span>{record.ticker}</span>
                    <strong>{metricLabel(record.metric, health.metadata)}</strong>
                    <em>{hasAttention ? 'Review quality signals' : 'Available and validated'}</em>
                  </summary>
                  <dl>
                    <div><dt>Coverage</dt><dd>{record.coverage_status}</dd></div>
                    <div><dt>Validation</dt><dd>{record.validation_status}</dd></div>
                    <div><dt>dbt</dt><dd>{record.dbt_validation_status}</dd></div>
                    <div><dt>Accession</dt><dd>{record.accession_number ?? 'Unavailable'}</dd></div>
                    <div><dt>Rejected</dt><dd>{record.rejected_candidate_count}</dd></div>
                    <div><dt>Conflicts</dt><dd>{record.conflicting_fact_count}</dd></div>
                  </dl>
                </details>
              )
            }) : <p className="inline-region-empty">No returned quality records match these filters.</p>}
          </div>
        </section>

        <LineageSummary dbtValidated={dbtValidated} publicationReady={Boolean(health.publication.run_id)} />
      </main>
    </AppShell>
  )
}
