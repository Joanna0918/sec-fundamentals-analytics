import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { companiesResponse, healthResponse } from '../../test/fixtures'
import {
  annualObservations,
  createCompanyDetailApi,
  metricsResponse,
  quarterlyObservations,
} from '../../test/task14Fixtures'
import { CompanyDetailPage } from './CompanyDetailPage'

function LocationProbe() {
  return <output data-testid="location">{useLocation().pathname}</output>
}

function renderDetail(path = '/companies/MSFT', api = createCompanyDetailApi()) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route
          path="/companies/:ticker"
          element={<><CompanyDetailPage api={api} /><LocationProbe /></>}
        />
        <Route path="/" element={<LocationProbe />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('Company detail page', () => {
  it('renders five annual years, twelve quarterly periods, and governed filings', async () => {
    renderDetail()

    expect(await screen.findByRole('heading', { name: 'Microsoft Corporation' })).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Revenue and profitability' })).toBeInTheDocument()
    expect(screen.getAllByText('FY2022').length).toBeGreaterThan(0)
    expect(screen.getAllByText('FY2026').length).toBeGreaterThan(0)
    expect(screen.queryByText('FY2021')).not.toBeInTheDocument()
    expect(screen.getAllByText('FY2023 Q1').length).toBeGreaterThan(0)
    expect(screen.getAllByText('FY2025 Q4').length).toBeGreaterThan(0)
    expect(screen.queryByText('FY2022 Q4')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Five-year performance' })).toBeInTheDocument()
    expect(screen.getByText('Research and development expense')).toBeInTheDocument()
    expect(screen.getByText('10-K/A')).toBeInTheDocument()
    expect(screen.getByText('Amendment')).toBeInTheDocument()
    expect(screen.getByText('Partial company coverage')).toBeInTheDocument()
  })

  it('traces a populated value to the exact accession and SEC link', async () => {
    const user = userEvent.setup()
    renderDetail()
    const value = await screen.findByRole('button', { name: '$600.0B' })

    await user.click(value)

    expect(screen.getByRole('heading', { name: 'Revenue' })).toBeInTheDocument()
    expect(screen.getByText('0000789019-26-000010')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open SEC filing (new tab)' })).toHaveAttribute(
      'href',
      'https://www.sec.gov/Archives/edgar/data/789019/2026/msft.htm',
    )
  })

  it('labels derived values and explains their method', async () => {
    const user = userEvent.setup()
    renderDetail()
    await user.click(await screen.findByRole('button', { name: '$635.0B' }))

    expect(screen.getByText('derived')).toBeInTheDocument()
    expect(screen.getByText(/cash flow less capex/)).toBeInTheDocument()
  })

  it('does not request metric or filing data for an unknown ticker', async () => {
    const api = createCompanyDetailApi()
    renderDetail('/companies/NOPE', api)

    expect(await screen.findByRole('heading', { name: 'NOPE is not available' })).toBeInTheDocument()
    expect(api.metrics).not.toHaveBeenCalled()
    expect(api.filings).not.toHaveBeenCalled()
  })

  it('keeps metric history available when the filing ledger fails', async () => {
    const api = createCompanyDetailApi({
      filings: vi.fn(async () => { throw new Error('Filing service unavailable') }),
    })
    renderDetail('/companies/MSFT', api)

    expect(await screen.findByRole('heading', { name: 'Five-year performance' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Filing ledger could not be loaded' })).toBeInTheDocument()
  })

  it('changes the route when another governed company is selected', async () => {
    const user = userEvent.setup()
    renderDetail()

    await user.click(await screen.findByRole('radio', { name: /META/ }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/companies/META'))
    expect(await screen.findByRole('heading', { name: 'Meta Platforms, Inc.' })).toBeInTheDocument()
  })

  it('ignores slower metric responses after the route ticker changes', async () => {
    let resolveAnnual: ((value: ReturnType<typeof metricsResponse>) => void) | undefined
    let resolveQuarterly: ((value: ReturnType<typeof metricsResponse>) => void) | undefined
    const delayedAnnual = new Promise<ReturnType<typeof metricsResponse>>((resolve) => {
      resolveAnnual = resolve
    })
    const delayedQuarterly = new Promise<ReturnType<typeof metricsResponse>>((resolve) => {
      resolveQuarterly = resolve
    })
    const api = createCompanyDetailApi({
      metrics: vi.fn((requestedTicker, period) => {
        if (requestedTicker === 'MSFT') {
          return period === 'annual' ? delayedAnnual : delayedQuarterly
        }
        return Promise.resolve(
          period === 'annual'
            ? metricsResponse(annualObservations(requestedTicker), period)
            : metricsResponse(quarterlyObservations(requestedTicker), period),
        )
      }),
    })
    const user = userEvent.setup()
    renderDetail('/companies/MSFT', api)
    await user.click(await screen.findByRole('radio', { name: /META/ }))

    expect(await screen.findByRole('heading', { name: 'Meta Platforms, Inc.' })).toBeInTheDocument()
    resolveAnnual?.(metricsResponse(annualObservations('MSFT'), 'annual'))
    resolveQuarterly?.(metricsResponse(quarterlyObservations('MSFT'), 'quarterly'))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/companies/META'))
    expect(screen.getByRole('heading', { name: 'Meta Platforms, Inc.' })).toBeInTheDocument()
  })

  it('shows a company-specific empty state', async () => {
    const api = createCompanyDetailApi({
      metrics: vi.fn(async (_ticker, period) =>
        period === 'annual'
          ? metricsResponse([], period)
          : metricsResponse([], period),
      ),
    })
    renderDetail('/companies/MSFT', api)

    expect(await screen.findByRole('heading', { name: 'No MSFT history is available' })).toBeInTheDocument()
  })

  it('renders unavailable quarterly values without converting them to zero', async () => {
    const api = createCompanyDetailApi({
      metrics: vi.fn(async (_ticker, period) =>
        period === 'annual'
          ? metricsResponse([], period)
          : metricsResponse(quarterlyObservations(), period),
      ),
      companies: vi.fn(async () => companiesResponse),
    })
    renderDetail('/companies/MSFT', api)

    expect((await screen.findAllByText('Unavailable')).length).toBeGreaterThan(0)
    expect(screen.queryByText('$0')).not.toBeInTheDocument()
  })

  it('shows stale publication and core metric failures explicitly', async () => {
    const staleHealth = {
      ...healthResponse,
      data: {
        ...healthResponse.data,
        publication: { ...healthResponse.data.publication, published_at: '2020-01-01T00:00:00Z' },
      },
    }
    const { unmount } = renderDetail(
      '/companies/MSFT',
      createCompanyDetailApi({ health: vi.fn(async () => staleHealth) }),
    )
    expect(await screen.findByText('Snapshot refresh recommended')).toBeInTheDocument()
    unmount()

    renderDetail(
      '/companies/MSFT',
      createCompanyDetailApi({
        metrics: vi.fn(async () => { throw new Error('Metric history unavailable') }),
      }),
    )
    expect(await screen.findByRole('heading', { name: 'Company history could not be loaded' })).toBeInTheDocument()
    expect(screen.getByText('Metric history unavailable')).toBeInTheDocument()
  })
})
