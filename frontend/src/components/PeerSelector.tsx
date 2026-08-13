import type { Company } from '../api/contracts'

interface PeerSelectorProps {
  companies: Company[]
  selectedTicker: string
  onSelect: (ticker: string) => void
}

export function PeerSelector({ companies, selectedTicker, onSelect }: PeerSelectorProps) {
  return (
    <fieldset className="peer-selector">
      <legend className="sr-only">Highlight a company</legend>
      {companies.map((company, index) => (
        <label
          className="peer-option"
          data-selected={company.ticker === selectedTicker}
          key={company.ticker}
        >
          <input
            checked={company.ticker === selectedTicker}
            name="selected-company"
            onChange={() => onSelect(company.ticker)}
            type="radio"
            value={company.ticker}
          />
          <span className="peer-index">{String(index + 1).padStart(2, '0')}</span>
          <span className="peer-ticker">{company.ticker}</span>
          <span className="peer-name">{company.name}</span>
        </label>
      ))}
    </fieldset>
  )
}
