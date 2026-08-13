import { describe, expect, it } from 'vitest'

import {
  formatCurrency,
  formatDate,
  formatFiscalYear,
  formatPercent,
  isStale,
  UNAVAILABLE,
} from './format'

describe('display formatting', () => {
  it('formats decimal strings without converting them into business metrics', () => {
    expect(formatCurrency('383285000000.000000000')).toBe('$383.3B')
    expect(formatCurrency('-20140000000.000000000')).toBe('-$20.1B')
  })

  it('preserves missing values', () => {
    expect(formatCurrency(null)).toBe(UNAVAILABLE)
    expect(formatPercent(null)).toBe(UNAVAILABLE)
  })

  it('formats ratios, fiscal years, and dates explicitly', () => {
    expect(formatPercent(0.1234)).toBe('12.3%')
    expect(formatFiscalYear(2025)).toBe('FY2025')
    expect(formatDate('2025-08-01T12:00:00Z')).toBe('Aug 1, 2025')
  })

  it('applies the seven-day freshness threshold', () => {
    const now = new Date('2025-08-09T00:00:00Z')
    expect(isStale('2025-08-03T00:00:00Z', now)).toBe(false)
    expect(isStale('2025-08-01T00:00:00Z', now)).toBe(true)
  })
})
