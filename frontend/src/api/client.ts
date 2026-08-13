import type {
  ApiErrorEnvelope,
  CompaniesResponse,
  ComparisonResponse,
  DataHealthResponse,
  Envelope,
  FilingsResponse,
  HealthResponse,
  MetricMetadataResponse,
  MetricSeriesResponse,
  SummaryResponse,
} from './contracts'

const configuredOrigin = import.meta.env.VITE_API_ORIGIN?.replace(/\/$/, '') ?? ''

export class ApiClientError extends Error {
  readonly code: string
  readonly status: number | null

  constructor(message: string, code = 'request_failed', status: number | null = null) {
    super(message)
    this.name = 'ApiClientError'
    this.code = code
    this.status = status
  }
}

function isEnvelope(value: unknown): value is Envelope<unknown> {
  if (!value || typeof value !== 'object') return false
  const candidate = value as Partial<Envelope<unknown>>
  return (
    'data' in candidate &&
    !!candidate.meta &&
    typeof candidate.meta === 'object' &&
    typeof candidate.meta.count === 'number'
  )
}

function errorMessage(value: unknown): { code: string; message: string } | null {
  if (!value || typeof value !== 'object' || !('error' in value)) return null
  const error = (value as ApiErrorEnvelope).error
  if (!error || typeof error.code !== 'string' || typeof error.message !== 'string') return null
  return { code: error.code, message: error.message }
}

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${configuredOrigin}${path}`, {
      headers: { Accept: 'application/json' },
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiClientError('The analytics service could not be reached.', 'network_error')
  }

  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new ApiClientError('The analytics service returned an unreadable response.', 'invalid_response')
  }

  if (!response.ok) {
    const publicError = errorMessage(payload)
    throw new ApiClientError(
      publicError?.message ?? 'The analytics request failed.',
      publicError?.code ?? 'request_failed',
      response.status,
    )
  }
  if (!isEnvelope(payload)) {
    throw new ApiClientError('The analytics response did not match the expected contract.', 'invalid_response')
  }
  return payload as T
}

export const apiClient = {
  companies: (signal?: AbortSignal) => request<CompaniesResponse>('/api/companies', signal),
  comparison: (signal?: AbortSignal) =>
    request<ComparisonResponse>('/api/comparison?period=annual', signal),
  health: (signal?: AbortSignal) => request<HealthResponse>('/health', signal),
  summary: (ticker: string, signal?: AbortSignal) =>
    request<SummaryResponse>(
      `/api/companies/${encodeURIComponent(ticker)}/summary`,
      signal,
    ),
  metrics: (
    ticker: string,
    period: 'annual' | 'quarterly',
    signal?: AbortSignal,
  ) =>
    request<MetricSeriesResponse>(
      `/api/companies/${encodeURIComponent(ticker)}/metrics?period=${period}`,
      signal,
    ),
  filings: (ticker: string, signal?: AbortSignal, limit = 20) =>
    request<FilingsResponse>(
      `/api/filings/${encodeURIComponent(ticker)}?limit=${limit}`,
      signal,
    ),
  metricMetadata: (signal?: AbortSignal) =>
    request<MetricMetadataResponse>('/api/metadata/metrics', signal),
  dataHealth: (signal?: AbortSignal) =>
    request<DataHealthResponse>('/api/data-health', signal),
}

export type PeerOverviewApi = Pick<
  typeof apiClient,
  'companies' | 'comparison' | 'health' | 'summary'
>
export type CompanyDetailApi = Pick<
  typeof apiClient,
  'companies' | 'metrics' | 'filings' | 'metricMetadata' | 'health'
>
export type DataHealthApi = Pick<
  typeof apiClient,
  'companies' | 'metricMetadata' | 'dataHealth' | 'health'
>
