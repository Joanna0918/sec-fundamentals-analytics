import { lazy, Suspense } from 'react'
import { Link } from 'react-router-dom'

import type { PeerOverviewApi } from '../../api/client'
import { AppShell } from '../../components/AppShell'
import { DataNotice, EmptyState, ErrorState, LoadingState } from '../../components/States'
import { KpiStrip } from '../../components/KpiStrip'
import { MetricRanking } from '../../components/MetricRanking'
import { PeerSelector } from '../../components/PeerSelector'
import { formatFiscalYear, isStale } from '../../lib/format'
import { usePeerOverview } from './usePeerOverview'

const PositioningMap = lazy(() =>
  import('../../components/PositioningMap').then((module) => ({
    default: module.PositioningMap,
  })),
)

interface PeerOverviewPageProps {
  api?: PeerOverviewApi
}

export function PeerOverviewPage({ api }: PeerOverviewPageProps) {
  const overview = usePeerOverview(api)
  if (overview.state === 'loading') {
    return (
      <AppShell>
        <LoadingState />
      </AppShell>
    )
  }
  if (overview.state === 'error' || !overview.data) {
    return (
      <AppShell>
        <main className="dashboard">
          <ErrorState
            message={overview.error ?? 'The analytics service is unavailable.'}
            onRetry={overview.retry}
          />
        </main>
      </AppShell>
    )
  }

  const { companies, comparison, comparisonYear, publication } = overview.data
  if (!companies.length || !overview.selectedTicker) {
    return (
      <AppShell publishedAt={publication.published_at}>
        <main className="dashboard">
          <EmptyState />
        </main>
      </AppShell>
    )
  }

  const comparisonHasMissingValues = comparison.some(
    (company) =>
      company.revenue_yoy_growth === null ||
      company.operating_margin === null ||
      company.research_and_development_ratio === null ||
      company.free_cash_flow_margin === null,
  )
  const isPartial = comparison.length < companies.length || comparisonHasMissingValues
  const hasMismatch =
    overview.summary !== null &&
    comparisonYear !== null &&
    overview.summary.fiscal_year !== comparisonYear

  return (
    <AppShell
      companyTicker={overview.selectedTicker}
      comparisonYear={comparisonYear}
      publishedAt={publication.published_at}
    >
      <main className="dashboard">
        <PeerSelector
          companies={companies}
          onSelect={overview.selectTicker}
          selectedTicker={overview.selectedTicker}
        />

        <div className="route-actions" aria-label="Overview actions">
          <Link className="primary-route-action" to={`/companies/${overview.selectedTicker}`}>
            Open {overview.selectedTicker} company detail
          </Link>
          <Link to="/data-health">Review data health</Link>
        </div>

        {overview.summaryState === 'loading' && (
          <section className="summary-loading" aria-live="polite">
            <span />
            <span />
            <span />
            <span />
            <p className="sr-only">Loading selected company summary</p>
          </section>
        )}
        {overview.summaryState === 'error' && (
          <ErrorState
            compact
            message={overview.summaryError ?? 'The selected company summary is unavailable.'}
            onRetry={overview.retrySummary}
          />
        )}
        {overview.summaryState === 'ready' && overview.summary && (
          <KpiStrip summary={overview.summary} />
        )}

        <div className="notice-stack">
          {hasMismatch && overview.summary && comparisonYear && (
            <DataNotice title="Fiscal periods differ" tone="information">
              {`${overview.selectedTicker} KPIs use ${formatFiscalYear(overview.summary.fiscal_year)}; peer comparisons use ${formatFiscalYear(comparisonYear)}.`}
            </DataNotice>
          )}
          {isPartial && (
            <DataNotice title="Partial peer coverage" tone="information">
              Some peer metrics are unavailable in this aligned period. Missing values are excluded from chart geometry and remain labeled.
            </DataNotice>
          )}
          {isStale(publication.published_at) && (
            <DataNotice title="Snapshot refresh recommended" tone="warning">
              This published snapshot is more than seven days old. Values remain available with their original fiscal labels.
            </DataNotice>
          )}
        </div>

        {comparison.length ? (
          <div className="analysis-grid">
            <Suspense
              fallback={
                <section className="positioning-panel chart-loading" aria-live="polite">
                  Loading positioning map
                </section>
              }
            >
              <PositioningMap
                companies={comparison}
                selectedTicker={overview.selectedTicker}
              />
            </Suspense>
            <div className="ranking-column">
              <MetricRanking
                companies={comparison}
                description="Reported R&D expense as a share of revenue."
                metric="research_and_development_ratio"
                selectedTicker={overview.selectedTicker}
                title="R&D intensity"
              />
              <MetricRanking
                companies={comparison}
                description="Free cash flow as a share of revenue."
                metric="free_cash_flow_margin"
                selectedTicker={overview.selectedTicker}
                title="Free-cash-flow margin"
              />
            </div>
          </div>
        ) : (
          <EmptyState />
        )}
      </main>
    </AppShell>
  )
}
