import { vi } from 'vitest'

import type { CompanyDetailApi, DataHealthApi } from '../api/client'
import type {
  DataHealthResponse,
  DataQuality,
  Filing,
  FilingsResponse,
  MetricMetadata,
  MetricMetadataResponse,
  MetricObservation,
  MetricSeriesResponse,
} from '../api/contracts'
import { GOVERNED_METRICS } from '../lib/presentation'
import { companies, companiesResponse, healthResponse } from './fixtures'

const DISPLAY_NAMES: Record<string, string> = {
  revenue: 'Revenue',
  gross_profit: 'Gross profit',
  operating_income: 'Operating income',
  net_income: 'Net income',
  research_and_development_expense: 'Research and development expense',
  operating_cash_flow: 'Operating cash flow',
  capital_expenditures: 'Capital expenditures',
  free_cash_flow: 'Free cash flow',
}

export const metricMetadata: MetricMetadata[] = GOVERNED_METRICS.map((metric, index) => ({
  metric_id: `metric-${index + 1}`,
  metric,
  display_name: DISPLAY_NAMES[metric],
  definition: `Governed definition for ${DISPLAY_NAMES[metric].toLowerCase()}.`,
  expected_unit: 'USD',
  display_unit: 'USD millions',
  aggregation_behavior: 'additive',
}))

export const metricMetadataResponse: MetricMetadataResponse = {
  data: metricMetadata,
  meta: { count: metricMetadata.length, filters: null },
}

function metricObservation(
  ticker: string,
  metric: string,
  fiscalYear: number,
  fiscalPeriod: string,
  fiscalQuarter: number | null,
  value: string | null,
): MetricObservation {
  const derived = metric === 'free_cash_flow'
  return {
    ticker,
    metric,
    display_name: DISPLAY_NAMES[metric],
    definition: `Governed definition for ${DISPLAY_NAMES[metric].toLowerCase()}.`,
    value,
    unit: 'USD',
    display_unit: 'USD millions',
    fiscal_year: fiscalYear,
    fiscal_period: fiscalPeriod,
    fiscal_quarter: fiscalQuarter,
    period_start_date: `${fiscalYear - 1}-07-01`,
    period_end_date: `${fiscalYear}-06-30`,
    filing_date: `${fiscalYear}-07-31`,
    accession_number: `0000789019-${String(fiscalYear).slice(-2)}-000010`,
    sec_filing_url: `https://www.sec.gov/Archives/edgar/data/789019/${fiscalYear}/msft.htm`,
    value_source: derived ? 'derived' : 'direct',
    derivation_method: derived ? 'cash_flow_less_capex' : null,
    freshness_at: new Date().toISOString(),
    coverage_status: value === null ? 'missing' : 'available',
    validation_status: value === null ? 'warning' : 'pass',
  }
}

export function annualObservations(ticker = 'MSFT'): MetricObservation[] {
  return [2021, 2022, 2023, 2024, 2025, 2026].flatMap((year) =>
    GOVERNED_METRICS.map((metric, index) =>
      metricObservation(
        ticker,
        metric,
        year,
        'FY',
        null,
        metric === 'gross_profit' && year === 2023
          ? null
          : String((year - 2020) * 100_000_000_000 + index * 5_000_000_000),
      ),
    ),
  )
}

export function quarterlyObservations(ticker = 'MSFT'): MetricObservation[] {
  return [2022, 2023, 2024, 2025].flatMap((year) =>
    [1, 2, 3, 4].flatMap((quarter) =>
      ['revenue', 'operating_income', 'net_income'].map((metric, index) =>
        metricObservation(
          ticker,
          metric,
          year,
          `Q${quarter}`,
          quarter,
          metric === 'net_income' && year === 2023 && quarter === 2
            ? null
            : String((year - 2020) * 10_000_000_000 + quarter * 1_000_000_000 + index * 500_000_000),
        ),
      ),
    ),
  )
}

export const filings: Filing[] = [
  {
    ticker: 'MSFT',
    cik: '0000789019',
    accession_number: '0000789019-25-000010',
    form: '10-K',
    filed_date: '2025-07-31',
    accepted_at: '2025-07-31T12:00:00Z',
    report_date: '2025-06-30',
    primary_document: 'msft-20250630.htm',
    is_amendment: false,
    sec_filing_url: 'https://www.sec.gov/Archives/edgar/data/789019/2025/msft.htm',
  },
  {
    ticker: 'MSFT',
    cik: '0000789019',
    accession_number: '0000789019-25-000011',
    form: '10-K/A',
    filed_date: '2025-08-05',
    accepted_at: '2025-08-05T12:00:00Z',
    report_date: '2025-06-30',
    primary_document: 'msft-20250630a.htm',
    is_amendment: true,
    sec_filing_url: 'https://www.sec.gov/Archives/edgar/data/789019/2025/msft-a.htm',
  },
]

export function metricsResponse(data: MetricObservation[], period: string): MetricSeriesResponse {
  return { data, meta: { count: data.length, filters: { period } } }
}

export const filingsResponse: FilingsResponse = {
  data: filings,
  meta: { count: filings.length, filters: { ticker: 'MSFT', limit: 20 } },
}

export const quality: DataQuality[] = companies.flatMap((company) =>
  GOVERNED_METRICS.map((metric) => {
    const missing = company.ticker === 'AMZN' && metric === 'free_cash_flow'
    const partial = company.ticker === 'GOOGL' && metric === 'revenue'
    return {
      ticker: company.ticker,
      metric,
      fiscal_year: 2025,
      coverage_status: missing ? 'missing' : 'available',
      latest_annual_value: missing ? null : '100000000000.000000000',
      value_source: metric === 'free_cash_flow' ? 'derived' : 'direct',
      accession_number: missing ? null : '0000789019-25-000010',
      latest_filing_date: missing ? null : '2025-07-31',
      freshness_at: new Date().toISOString(),
      freshness_status: 'current',
      rejected_candidate_count: partial ? 2 : 0,
      normalization_rejection_count: 0,
      conflicting_fact_count: 0,
      derived_quarter_count: company.ticker === 'META' && metric === 'operating_income' ? 3 : 0,
      validation_status: 'pass',
      dbt_validation_status: 'validated_by_dbt_build',
    }
  }),
)

export const dataHealthResponse: DataHealthResponse = {
  data: { publication: healthResponse.data.publication, quality },
  meta: { count: quality.length, filters: null },
}

export function createCompanyDetailApi(
  overrides: Partial<CompanyDetailApi> = {},
): CompanyDetailApi {
  return {
    companies: overrides.companies ?? vi.fn(async () => companiesResponse),
    metricMetadata: overrides.metricMetadata ?? vi.fn(async () => metricMetadataResponse),
    health: overrides.health ?? vi.fn(async () => healthResponse),
    metrics:
      overrides.metrics ??
      vi.fn(async (ticker: string, period: 'annual' | 'quarterly') =>
        period === 'annual'
          ? metricsResponse(annualObservations(ticker), period)
          : metricsResponse(quarterlyObservations(ticker), period),
      ),
    filings: overrides.filings ?? vi.fn(async () => filingsResponse),
  }
}

export function createDataHealthApi(overrides: Partial<DataHealthApi> = {}): DataHealthApi {
  return {
    companies: overrides.companies ?? vi.fn(async () => companiesResponse),
    metricMetadata: overrides.metricMetadata ?? vi.fn(async () => metricMetadataResponse),
    dataHealth: overrides.dataHealth ?? vi.fn(async () => dataHealthResponse),
    health: overrides.health ?? vi.fn(async () => healthResponse),
  }
}
