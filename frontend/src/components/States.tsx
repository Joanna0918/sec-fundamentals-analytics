interface ErrorStateProps {
  message: string
  onRetry: () => void
  compact?: boolean
  title?: string
}

export function LoadingState({ label = 'Loading peer overview' }: { label?: string }) {
  return (
    <main className="dashboard loading-dashboard" aria-busy="true" aria-live="polite">
      <p className="sr-only">{label}</p>
      <div className="loading-peer-tape" />
      <div className="loading-kpis">
        {Array.from({ length: 4 }, (_, index) => (
          <span key={index} />
        ))}
      </div>
      <div className="loading-analysis" />
    </main>
  )
}

export function ErrorState({
  message,
  onRetry,
  compact = false,
  title = 'Peer overview could not be loaded',
}: ErrorStateProps) {
  return (
    <section className={compact ? 'state-panel state-panel--compact' : 'state-panel'} role="alert">
      <p className="utility-label">Data unavailable</p>
      <h2>{title}</h2>
      <p>{message}</p>
      <button onClick={onRetry} type="button">
        Retry
      </button>
    </section>
  )
}

export function EmptyState({
  eyebrow = 'No comparison period',
  title = 'No aligned peer data is available',
  message = 'The published snapshot does not contain one annual period shared by all five peers.',
}: {
  eyebrow?: string
  title?: string
  message?: string
}) {
  return (
    <section className="state-panel" role="status">
      <p className="utility-label">{eyebrow}</p>
      <h2>{title}</h2>
      <p>{message}</p>
    </section>
  )
}

interface DataNoticeProps {
  tone: 'information' | 'warning'
  title: string
  children: string
}

export function DataNotice({ tone, title, children }: DataNoticeProps) {
  return (
    <aside className="data-notice" data-tone={tone} role="status">
      <span aria-hidden="true" className="notice-marker" />
      <div>
        <strong>{title}</strong>
        <p>{children}</p>
      </div>
    </aside>
  )
}
