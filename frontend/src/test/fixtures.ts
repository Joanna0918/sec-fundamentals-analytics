import { vi } from 'vitest'

import type { PeerOverviewApi } from '../api/client'
import type {
  CompaniesResponse,
  Company,
  CompanyComparison,
  CompanySummary,
  ComparisonResponse,
  HealthResponse,
  MetricObservation,
  SummaryResponse,
} from '../api/contracts'

export const companies: Company[] = [
  ['AAPL', 'Apple Inc.', '0000320193', '09-30'],
  ['AMZN', 'Amazon.com, Inc.', '0001018724', '12-31'],
  ['GOOGL', 'Alphabet Inc.', '0001652044', '12-31'],
  ['META', 'Meta Platforms, Inc.', '0001326801', '12-31'],
  ['MSFT', 'Microsoft Corporation', '0000789019', '06-30'],
].map(([ticker, name, cik, fiscalYearEnd]) => ({
  ticker,
  name,
  cik,
  exchange: 'Nasdaq',
  fiscal_year_end: fiscalYearEnd,
}))

const ratios: Record<string, [number, number, number | null, number | null]> = {
  AAPL: [0.08, 0.31, 0.08, 0.22],
  AMZN: [0.11, 0.12, null, null],
  GOOGL: [0.13, 0.32, 0.14, 0.18],
  META: [0.17, 0.45, 0.27, 0.34],
  MSFT: [0.1, 0.46, 0.11, 0.31],
}

export const comparison: CompanyComparison[] = companies.map((company, index) => {
  const [growth, operatingMargin, researchRatio, freeCashFlowMargin] = ratios[company.ticker]
  return {
    ticker: company.ticker,
    fiscal_year: 2025,
    fiscal_period: 'FY',
    period_end_date: '2025-06-30',
    revenue: `${(index + 1) * 100_000_000_000}.000000000`,
    revenue_yoy_growth: growth,
    operating_margin: operatingMargin,
    research_and_development_ratio: researchRatio,
    free_cash_flow_margin: freeCashFlowMargin,
    freshness_at: '2025-08-01T12:00:00Z',
  }
})

function observation(
  ticker: string,
  fiscalYear: number,
  metric: string,
  value: string | null,
  valueSource: string | null = 'direct',
): MetricObservation {
  return {
    ticker,
    metric,
    display_name: metric.replaceAll('_', ' '),
    definition: `Fixture definition for ${metric}`,
    value,
    unit: 'USD',
    display_unit: 'USD millions',
    fiscal_year: fiscalYear,
    fiscal_period: 'FY',
    fiscal_quarter: null,
    period_start_date: `${fiscalYear - 1}-07-01`,
    period_end_date: `${fiscalYear}-06-30`,
    filing_date: `${fiscalYear}-07-31`,
    accession_number: '0000789019-25-000010',
    sec_filing_url: 'https://www.sec.gov/example',
    value_source: valueSource,
    derivation_method: valueSource === 'derived' ? 'cash_flow_less_capex' : null,
    freshness_at: '2025-08-01T12:00:00Z',
    coverage_status: value === null ? 'missing' : 'available',
    validation_status: value === null ? 'warning' : 'pass',
  }
}

export function summaryFor(ticker: string): CompanySummary {
  const company = companies.find((item) => item.ticker === ticker) ?? companies[0]
  const fiscalYear = ticker === 'MSFT' ? 2026 : 2025
  const companyRatios = ratios[ticker]
  const revenue = ticker === 'AAPL' ? '383285000000.000000000' : '500000000000.000000000'
  const freeCashFlow = ticker === 'AMZN' ? null : '100000000000.000000000'
  const metrics = [
    observation(ticker, fiscalYear, 'revenue', revenue),
    observation(ticker, fiscalYear, 'gross_profit', '200000000000.000000000'),
    observation(ticker, fiscalYear, 'operating_income', '120000000000.000000000'),
    observation(ticker, fiscalYear, 'net_income', '90000000000.000000000'),
    observation(
      ticker,
      fiscalYear,
      'research_and_development_expense',
      ticker === 'AMZN' ? null : '40000000000.000000000',
    ),
    observation(ticker, fiscalYear, 'operating_cash_flow', '130000000000.000000000'),
    observation(
      ticker,
      fiscalYear,
      'capital_expenditures',
      ticker === 'AMZN' ? null : '30000000000.000000000',
    ),
    observation(ticker, fiscalYear, 'free_cash_flow', freeCashFlow, 'derived'),
  ]
  return {
    company,
    fiscal_year: fiscalYear,
    period_start_date: `${fiscalYear - 1}-07-01`,
    period_end_date: `${fiscalYear}-06-30`,
    metrics,
    ratios: {
      revenue_yoy_growth: companyRatios[0],
      gross_margin: 0.6,
      operating_margin: companyRatios[1],
      research_and_development_ratio: companyRatios[2],
      free_cash_flow_margin: companyRatios[3],
    },
    freshness_at: '2025-08-01T12:00:00Z',
  }
}

export const companiesResponse: CompaniesResponse = {
  data: companies,
  meta: { count: companies.length, filters: null },
}

export const comparisonResponse: ComparisonResponse = {
  data: comparison,
  meta: { count: comparison.length, filters: { period: 'annual', fiscal_year: 2025 } },
}

export const healthResponse: HealthResponse = {
  data: {
    status: 'ok',
    publication: {
      run_id: 'fixture-run',
      build_hash: 'build-hash',
      business_checksum: 'business-checksum',
      published_at: new Date().toISOString(),
    },
  },
  meta: { count: 1, filters: null },
}

export interface MockApiOverrides {
  companies?: PeerOverviewApi['companies']
  comparison?: PeerOverviewApi['comparison']
  health?: PeerOverviewApi['health']
  summary?: PeerOverviewApi['summary']
}

export function summaryResponse(ticker: string): SummaryResponse {
  return {
    data: summaryFor(ticker),
    meta: { count: 1, filters: { ticker } },
  }
}

export function createMockApi(overrides: MockApiOverrides = {}): PeerOverviewApi {
  return {
    companies: overrides.companies ?? vi.fn(async () => companiesResponse),
    comparison: overrides.comparison ?? vi.fn(async () => comparisonResponse),
    health: overrides.health ?? vi.fn(async () => healthResponse),
    summary: overrides.summary ?? vi.fn(async (ticker: string) => summaryResponse(ticker)),
  }
}
