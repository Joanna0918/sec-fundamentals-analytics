const STAGES = [
  ['SEC EDGAR', 'Governed submissions and company facts from the public source.'],
  ['Immutable JSON', 'Source payloads retained with request and snapshot identity.'],
  ['Normalized Parquet', 'Typed filings, facts, and rejected candidates.'],
  ['DuckDB / dbt marts', 'Canonical metrics, fiscal logic, tests, and dashboard marts.'],
  ['Published snapshot', 'Only a validated candidate atomically becomes active.'],
  ['FastAPI', 'Read-only allowlisted contracts with filing lineage.'],
  ['React', 'Presentation, navigation, and evidence disclosure only.'],
] as const

export function LineageSummary({
  dbtValidated,
  publicationReady,
}: {
  dbtValidated: boolean
  publicationReady: boolean
}) {
  return (
    <section className="lineage-section" aria-labelledby="lineage-heading">
      <div className="section-heading detail-section-heading">
        <div>
          <p className="utility-label">Source-to-mart lineage</p>
          <h2 id="lineage-heading">Evidence path</h2>
        </div>
        <p>Architecture stages · validation-backed states are identified</p>
      </div>
      <ol className="lineage-flow">
        {STAGES.map(([name, description], index) => {
          const apiBacked = name === 'DuckDB / dbt marts' || name === 'Published snapshot'
          const validated = name === 'DuckDB / dbt marts' ? dbtValidated : publicationReady
          return (
            <li key={name}>
              <span className="lineage-index">{String(index + 1).padStart(2, '0')}</span>
              <h3>{name}</h3>
              <p>{description}</p>
              <span className="lineage-state">
                {apiBacked ? (validated ? 'API-backed · validated' : 'API-backed · attention') : 'Architecture context'}
              </span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
