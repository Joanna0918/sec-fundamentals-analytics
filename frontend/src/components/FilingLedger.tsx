import type { Filing } from '../api/contracts'
import { formatDate } from '../lib/format'

export function FilingLedger({ filings }: { filings: Filing[] }) {
  return (
    <section className="filing-ledger" aria-labelledby="filing-heading">
      <div className="section-heading detail-section-heading">
        <div>
          <p className="utility-label">SEC source record</p>
          <h2 id="filing-heading">Filing ledger</h2>
        </div>
        <p>{filings.length} governed filings returned</p>
      </div>
      {filings.length ? (
        <div className="table-scroll" role="region" tabIndex={0} aria-label="SEC filing ledger">
          <table className="filing-table">
            <thead>
              <tr>
                <th scope="col">Form</th>
                <th scope="col">Report date</th>
                <th scope="col">Filed date</th>
                <th scope="col">Accession</th>
                <th scope="col">Source</th>
              </tr>
            </thead>
            <tbody>
              {filings.map((filing) => (
                <tr key={filing.accession_number}>
                  <td>
                    <strong>{filing.form}</strong>
                    {filing.is_amendment && <span className="amendment-badge">Amendment</span>}
                  </td>
                  <td>{formatDate(filing.report_date)}</td>
                  <td>{formatDate(filing.filed_date)}</td>
                  <td>{filing.accession_number}</td>
                  <td>
                    <a href={filing.sec_filing_url} rel="noreferrer" target="_blank">
                      SEC filing (new tab)
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="inline-region-empty">No governed filings were returned for this company.</p>
      )}
    </section>
  )
}
