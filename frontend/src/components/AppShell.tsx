import type { ReactNode } from 'react'

import { formatDate, formatFiscalYear } from '../lib/format'
import { ProductNav } from './ProductNav'

interface AppShellProps {
  children: ReactNode
  comparisonYear?: number | null
  publishedAt?: string | null
  pageTitle?: string
  registerLabel?: string
  registerValue?: string | null
  companyTicker?: string
}

export function AppShell({
  children,
  comparisonYear,
  publishedAt,
  pageTitle = 'Peer overview',
  registerLabel = 'Comparison',
  registerValue,
  companyTicker,
}: AppShellProps) {
  return (
    <div className="app-shell">
      <header className="masthead">
        <div className="brand-block">
          <span className="brand-mark" aria-hidden="true">
            SF
          </span>
          <div>
            <p className="utility-label">SEC fundamentals analytics</p>
            <h1>{pageTitle}</h1>
          </div>
        </div>
        <dl className="snapshot-register" aria-label="Snapshot context">
          <div>
            <dt>{registerLabel}</dt>
            <dd>{registerValue ?? (comparisonYear ? formatFiscalYear(comparisonYear) : 'Loading')}</dd>
          </div>
          <div>
            <dt>Published</dt>
            <dd>{publishedAt ? formatDate(publishedAt) : 'Loading'}</dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd>SEC EDGAR</dd>
          </div>
        </dl>
      </header>
      <ProductNav companyTicker={companyTicker} />
      {children}
      <footer className="page-footer">
        <span>Reported fundamentals · fiscal periods follow each issuer</span>
        <span>Educational analytics · not investment advice</span>
      </footer>
    </div>
  )
}
