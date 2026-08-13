import { afterEach, describe, expect, it, vi } from 'vitest'

import { apiClient, ApiClientError } from './client'
import { companiesResponse } from '../test/fixtures'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('API client', () => {
  it('returns a valid small envelope', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify(companiesResponse), { status: 200 })),
    )

    await expect(apiClient.companies()).resolves.toEqual(companiesResponse)
  })

  it('uses the public API error without exposing response internals', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              error: { code: 'snapshot_unavailable', message: 'Snapshot unavailable.' },
            }),
            { status: 503 },
          ),
      ),
    )

    await expect(apiClient.companies()).rejects.toMatchObject({
      code: 'snapshot_unavailable',
      message: 'Snapshot unavailable.',
      status: 503,
    })
  })

  it('rejects malformed success responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ companies: [] }), { status: 200 })),
    )

    await expect(apiClient.companies()).rejects.toBeInstanceOf(ApiClientError)
    await expect(apiClient.companies()).rejects.toMatchObject({ code: 'invalid_response' })
  })

  it('uses the governed Task 14 endpoint paths and parameters', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL) =>
      new Response(JSON.stringify({ data: [], meta: { count: 0, filters: null } }), {
        status: 200,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await apiClient.metrics('MSFT', 'annual')
    await apiClient.metrics('MSFT', 'quarterly')
    await apiClient.filings('MSFT')
    await apiClient.metricMetadata()
    await apiClient.dataHealth()

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      '/api/companies/MSFT/metrics?period=annual',
      '/api/companies/MSFT/metrics?period=quarterly',
      '/api/filings/MSFT?limit=20',
      '/api/metadata/metrics',
      '/api/data-health',
    ])
  })
})
