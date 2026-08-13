export interface ResponseMeta {
  count: number
  filters: Record<string, string | number | null> | null
}

export interface Envelope<T> {
  data: T
  meta: ResponseMeta
}

export interface ApiErrorDetail {
  field: string | null
  reason: string
}

export interface ApiErrorEnvelope {
  error: {
    code: string
    message: string
    details: ApiErrorDetail[] | null
  }
}

export interface Company {
  ticker: string
  name: string
  cik: string
  exchange: string
  fiscal_year_end: string
}

export interface Publication {
  run_id: string
  build_hash: string
  business_checksum: string
  published_at: string
}

export interface Health {
  status: string
  publication: Publication
}

export interface MetricObservation {
  ticker: string
  metric: string
  display_name: string
  definition: string
  value: string | null
  unit: string
  display_unit: string
  fiscal_year: number
  fiscal_period: string
  fiscal_quarter: number | null
  period_start_date: string | null
  period_end_date: string
  filing_date: string | null
  accession_number: string | null
  sec_filing_url: string | null
  value_source: string | null
  derivation_method: string | null
  freshness_at: string | null
  coverage_status: string | null
  validation_status: string | null
}

export interface SummaryRatios {
  revenue_yoy_growth: number | null
  gross_margin: number | null
  operating_margin: number | null
  research_and_development_ratio: number | null
  free_cash_flow_margin: number | null
}

export interface CompanySummary {
  company: Company
  fiscal_year: number
  period_start_date: string | null
  period_end_date: string
  metrics: MetricObservation[]
  ratios: SummaryRatios
  freshness_at: string | null
}

export interface CompanyComparison {
  ticker: string
  fiscal_year: number
  fiscal_period: string
  period_end_date: string
  revenue: string | null
  revenue_yoy_growth: number | null
  operating_margin: number | null
  research_and_development_ratio: number | null
  free_cash_flow_margin: number | null
  freshness_at: string | null
}

export interface Filing {
  ticker: string
  cik: string
  accession_number: string
  form: string
  filed_date: string
  accepted_at: string | null
  report_date: string
  primary_document: string
  is_amendment: boolean
  sec_filing_url: string
}

export interface MetricMetadata {
  metric_id: string
  metric: string
  display_name: string
  definition: string
  expected_unit: string
  display_unit: string
  aggregation_behavior: string
}

export interface DataQuality {
  ticker: string
  metric: string
  fiscal_year: number
  coverage_status: string
  latest_annual_value: string | null
  value_source: string | null
  accession_number: string | null
  latest_filing_date: string | null
  freshness_at: string | null
  freshness_status: string
  rejected_candidate_count: number
  normalization_rejection_count: number
  conflicting_fact_count: number
  derived_quarter_count: number
  validation_status: string
  dbt_validation_status: string
}

export interface DataHealth {
  publication: Publication
  quality: DataQuality[]
}

export type CompaniesResponse = Envelope<Company[]>
export type ComparisonResponse = Envelope<CompanyComparison[]>
export type SummaryResponse = Envelope<CompanySummary>
export type HealthResponse = Envelope<Health>
export type MetricSeriesResponse = Envelope<MetricObservation[]>
export type FilingsResponse = Envelope<Filing[]>
export type MetricMetadataResponse = Envelope<MetricMetadata[]>
export type DataHealthResponse = Envelope<DataHealth>
