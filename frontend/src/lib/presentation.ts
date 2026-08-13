import type {
  Company,
  DataQuality,
  MetricMetadata,
  MetricObservation,
} from '../api/contracts'

export const GOVERNED_METRICS = [
  'revenue',
  'gross_profit',
  'operating_income',
  'net_income',
  'research_and_development_expense',
  'operating_cash_flow',
  'capital_expenditures',
  'free_cash_flow',
] as const

export type CoverageState = 'available' | 'partial' | 'missing' | 'no-record'

export interface PeriodKey {
  fiscalYear: number
  fiscalQuarter: number | null
  fiscalPeriod: string
  key: string
  label: string
}

export interface MatrixCell {
  ticker: string
  metric: string
  status: CoverageState
  record: DataQuality | null
}

export interface QualityTotals {
  available: number
  partial: number
  missing: number
  noRecord: number
  rejectedCandidates: number
  normalizationRejections: number
  conflicts: number
  derivedQuarters: number
}

function periodFromObservation(observation: MetricObservation): PeriodKey {
  const quarter = observation.fiscal_quarter
  return {
    fiscalYear: observation.fiscal_year,
    fiscalQuarter: quarter,
    fiscalPeriod: observation.fiscal_period,
    key: `${observation.fiscal_year}-${observation.fiscal_period}`,
    label:
      quarter === null
        ? `FY${observation.fiscal_year}`
        : `FY${observation.fiscal_year} Q${quarter}`,
  }
}

function periodOrder(period: PeriodKey): number {
  return period.fiscalYear * 10 + (period.fiscalQuarter ?? 5)
}

export function latestPeriods(
  observations: MetricObservation[],
  count: number,
): PeriodKey[] {
  const unique = new Map<string, PeriodKey>()
  observations.forEach((observation) => {
    const period = periodFromObservation(observation)
    unique.set(period.key, period)
  })
  return [...unique.values()]
    .sort((left, right) => periodOrder(left) - periodOrder(right))
    .slice(-count)
}

export function observationMap(
  observations: MetricObservation[],
): Map<string, MetricObservation> {
  return new Map(
    observations.map((observation) => [
      `${observation.fiscal_year}-${observation.fiscal_period}-${observation.metric}`,
      observation,
    ]),
  )
}

function passes(status: string): boolean {
  return new Set([
    'pass',
    'passed',
    'valid',
    'validated',
    'available',
    'validated_by_dbt_build',
  ]).has(status.toLowerCase())
}

export function classifyQuality(record: DataQuality | null): CoverageState {
  if (!record) return 'no-record'
  if (record.coverage_status.toLowerCase() !== 'available') return 'missing'
  const hasQualitySignal =
    record.rejected_candidate_count > 0 ||
    record.normalization_rejection_count > 0 ||
    record.conflicting_fact_count > 0 ||
    !passes(record.validation_status) ||
    !passes(record.dbt_validation_status)
  return hasQualitySignal ? 'partial' : 'available'
}

export function buildCoverageMatrix(
  companies: Company[],
  metadata: MetricMetadata[],
  quality: DataQuality[],
): MatrixCell[] {
  const metadataMetrics = new Set(metadata.map((item) => item.metric))
  const metrics = [
    ...GOVERNED_METRICS.filter((metric) => metadataMetrics.has(metric)),
    ...GOVERNED_METRICS.filter((metric) => !metadataMetrics.has(metric)),
  ]
  const records = new Map(
    quality.map((record) => [`${record.ticker}-${record.metric}`, record]),
  )
  return companies.flatMap((company) =>
    metrics.map((metric) => {
      const record = records.get(`${company.ticker}-${metric}`) ?? null
      return {
        ticker: company.ticker,
        metric,
        status: classifyQuality(record),
        record,
      }
    }),
  )
}

export function qualityTotals(cells: MatrixCell[]): QualityTotals {
  const records = cells.flatMap((cell) => (cell.record ? [cell.record] : []))
  return {
    available: cells.filter((cell) => cell.status === 'available').length,
    partial: cells.filter((cell) => cell.status === 'partial').length,
    missing: cells.filter((cell) => cell.status === 'missing').length,
    noRecord: cells.filter((cell) => cell.status === 'no-record').length,
    rejectedCandidates: records.reduce(
      (total, record) => total + record.rejected_candidate_count,
      0,
    ),
    normalizationRejections: records.reduce(
      (total, record) => total + record.normalization_rejection_count,
      0,
    ),
    conflicts: records.reduce(
      (total, record) => total + record.conflicting_fact_count,
      0,
    ),
    derivedQuarters: records.reduce(
      (total, record) => total + record.derived_quarter_count,
      0,
    ),
  }
}

export function metricLabel(metric: string, metadata: MetricMetadata[]): string {
  return metadata.find((item) => item.metric === metric)?.display_name ?? metric.replaceAll('_', ' ')
}
