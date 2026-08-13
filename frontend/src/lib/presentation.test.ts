import { describe, expect, it } from 'vitest'

import { companies } from '../test/fixtures'
import {
  annualObservations,
  metricMetadata,
  quality,
  quarterlyObservations,
} from '../test/task14Fixtures'
import {
  buildCoverageMatrix,
  classifyQuality,
  latestPeriods,
  qualityTotals,
} from './presentation'

describe('Task 14 presentation models', () => {
  it('selects the latest five annual periods and twelve fiscal quarters', () => {
    expect(latestPeriods(annualObservations(), 5).map((period) => period.label)).toEqual([
      'FY2022',
      'FY2023',
      'FY2024',
      'FY2025',
      'FY2026',
    ])
    const quarters = latestPeriods(quarterlyObservations(), 12)
    expect(quarters).toHaveLength(12)
    expect(quarters[0].label).toBe('FY2023 Q1')
    expect(quarters.at(-1)?.label).toBe('FY2025 Q4')
  })

  it('builds every governed matrix position and classifies quality signals', () => {
    const matrix = buildCoverageMatrix(companies, metricMetadata, quality)
    expect(matrix).toHaveLength(40)
    expect(matrix.find((cell) => cell.ticker === 'GOOGL' && cell.metric === 'revenue')?.status).toBe('partial')
    expect(matrix.find((cell) => cell.ticker === 'AMZN' && cell.metric === 'free_cash_flow')?.status).toBe('missing')
    expect(classifyQuality(null)).toBe('no-record')

    expect(qualityTotals(matrix)).toMatchObject({
      available: 38,
      partial: 1,
      missing: 1,
      noRecord: 0,
      rejectedCandidates: 2,
      derivedQuarters: 3,
    })
  })

  it('preserves all 40 no-record positions if quality rows are absent', () => {
    const matrix = buildCoverageMatrix(companies, metricMetadata, [])
    expect(matrix).toHaveLength(40)
    expect(matrix.every((cell) => cell.status === 'no-record')).toBe(true)
  })
})
