import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import type { CompanyDetailApi } from '../../api/client'
import type { MetricObservation } from '../../api/contracts'
import { AnnualPerformanceTable } from '../../components/AnnualPerformanceTable'
import { AppShell } from '../../components/AppShell'
import { FilingLedger } from '../../components/FilingLedger'
import { MetricEvidence } from '../../components/MetricEvidence'
import { PeerSelector } from '../../components/PeerSelector'
import { Breadcrumbs } from '../../components/ProductNav'
import { DataNotice, EmptyState, ErrorState, LoadingState } from '../../components/States'
import { formatDate, isStale } from '../../lib/format'
import { GOVERNED_METRICS } from '../../lib/presentation'
import { useCompanyDetail } from './useCompanyDetail'

const CompanyTrendChart = lazy(() =>
  import('../../components/CompanyTrendChart').then((module) => ({
    default: module.CompanyTrendChart,
  })),
)

export function CompanyDetailPage({ api }: { api?: CompanyDetailApi }) {
  const { ticker } = useParams()
  const navigate = useNavigate()
  const detail = useCompanyDetail(ticker, api)
  const [evidence, setEvidence] = useState<MetricObservation | null>(null)

  useEffect(() => setEvidence(null), [detail.ticker])

  if (detail.baseState === 'loading') {
    return (
      <AppShell pageTitle="Company detail">
        <LoadingState label="Loading company detail" />
      </AppShell>
    )
  }
  if (detail.baseState === 'error' || !detail.baseData) {
    return (
      <AppShell pageTitle="Company detail">
        <main className="dashboard">
          <ErrorState
            message={detail.baseError ?? 'Company context is unavailable.'}
            onRetry={detail.retryBase}
            title="Company detail could not be loaded"
          />
        </main>
      </AppShell>
    )
  }
  if (detail.invalidTicker || !detail.company) {
    return (
      <AppShell
        pageTitle="Company detail"
        publishedAt={detail.baseData.publication.published_at}
        registerLabel="Route"
        registerValue="Not found"
      >
        <main className="dashboard">
          <section className="state-panel" role="alert">
            <p className="utility-label">Unknown governed company</p>
            <h2>{detail.ticker || 'This ticker'} is not available</h2>
            <p>Company detail is limited to the five approved issuers.</p>
            <Link className="state-link" to="/">Return to peer overview</Link>
          </section>
        </main>
      </AppShell>
    )
  }

  const { company, baseData } = detail
  const trendMetrics = new Set(['revenue', 'operating_income', 'net_income'])
  const annualPeriodKeys = new Set(detail.annualPeriods.map((period) => period.key))
  const quarterlyPeriodKeys = new Set(detail.quarterlyPeriods.map((period) => period.key))
  const availableAnnual = detail.annual.filter(
    (observation) =>
      annualPeriodKeys.has(`${observation.fiscal_year}-${observation.fiscal_period}`) &&
      GOVERNED_METRICS.includes(observation.metric as (typeof GOVERNED_METRICS)[number]) &&
      observation.value !== null,
  ).length
  const availableQuarterly = detail.quarterly.filter(
    (observation) =>
      quarterlyPeriodKeys.has(`${observation.fiscal_year}-${observation.fiscal_period}`) &&
      trendMetrics.has(observation.metric) &&
      observation.value !== null,
  ).length
  const totalObservations = detail.annual.length + detail.quarterly.length
  const expectedVisibleObservations =
    detail.annualPeriods.length * GOVERNED_METRICS.length +
    detail.quarterlyPeriods.length * trendMetrics.size
  const partial = availableAnnual + availableQuarterly < expectedVisibleObservations

  return (
    <AppShell
      companyTicker={company.ticker}
      pageTitle="Company detail"
      publishedAt={baseData.publication.published_at}
      registerLabel="Issuer"
      registerValue={company.ticker}
    >
      <main className="dashboard detail-dashboard">
        <Breadcrumbs
          items={[
            { label: 'Peer overview', to: '/' },
            { label: `${company.ticker} company detail` },
          ]}
        />
        <PeerSelector
          companies={baseData.companies}
          onSelect={(selected) => navigate(`/companies/${selected}`)}
          selectedTicker={company.ticker}
        />
        <header className="detail-context">
          <div>
            <p className="utility-label">Governed issuer · {company.exchange}</p>
            <h2>{company.name}</h2>
          </div>
          <dl>
            <div><dt>Fiscal year end</dt><dd>{company.fiscal_year_end}</dd></div>
            <div><dt>CIK</dt><dd>{company.cik}</dd></div>
            <div><dt>Published</dt><dd>{formatDate(baseData.publication.published_at)}</dd></div>
          </dl>
        </header>

        <div className="notice-stack">
          {partial && detail.coreState === 'ready' && (
            <DataNotice title="Partial company coverage" tone="information">
              Some returned fiscal observations are unavailable. Tables preserve those gaps instead of displaying zero.
            </DataNotice>
          )}
          {isStale(baseData.publication.published_at) && (
            <DataNotice title="Snapshot refresh recommended" tone="warning">
              This published snapshot is more than seven days old. Filing and fiscal labels remain unchanged.
            </DataNotice>
          )}
        </div>

        {detail.coreState === 'loading' && (
          <section aria-busy="true" aria-live="polite" className="detail-loading">
            Loading annual and quarterly company history
          </section>
        )}
        {detail.coreState === 'error' && (
          <ErrorState
            compact
            message={detail.coreError ?? 'Metric history is unavailable.'}
            onRetry={detail.retryCore}
            title="Company history could not be loaded"
          />
        )}
        {detail.coreState === 'ready' && totalObservations === 0 && (
          <EmptyState
            eyebrow="No company history"
            message={`The published snapshot contains no annual or quarterly metric observations for ${company.ticker}.`}
            title={`No ${company.ticker} history is available`}
          />
        )}
        {detail.coreState === 'ready' && totalObservations > 0 && (
          <>
            <Suspense fallback={<section className="detail-loading">Loading quarterly chart</section>}>
              <CompanyTrendChart
                observations={detail.quarterly}
                onEvidence={setEvidence}
                periods={detail.quarterlyPeriods}
              />
            </Suspense>
            <AnnualPerformanceTable
              metadata={baseData.metadata}
              observations={detail.annual}
              onEvidence={setEvidence}
              periods={detail.annualPeriods}
            />
            <MetricEvidence observation={evidence} />
          </>
        )}

        {detail.filingState === 'loading' && (
          <section aria-live="polite" className="inline-region-empty">Loading filing ledger</section>
        )}
        {detail.filingState === 'error' && (
          <ErrorState
            compact
            message={detail.filingError ?? 'Filing history is unavailable.'}
            onRetry={detail.retryFilings}
            title="Filing ledger could not be loaded"
          />
        )}
        {detail.filingState === 'ready' && <FilingLedger filings={detail.filings} />}

        <div className="detail-next-step">
          <span>Need to audit cross-company coverage?</span>
          <Link to="/data-health">Continue to data health</Link>
        </div>
      </main>
    </AppShell>
  )
}
