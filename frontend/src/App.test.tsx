import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { PeerOverviewPage } from './features/peer-overview/PeerOverviewPage'
import {
  comparisonResponse,
  createMockApi,
  healthResponse,
  summaryResponse,
} from './test/fixtures'

function LocationProbe() {
  return <output data-testid="location">{useLocation().search}</output>
}

function renderOverview(
  api = createMockApi(),
  initialEntry = '/',
) {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <PeerOverviewPage api={api} />
      <LocationProbe />
    </MemoryRouter>,
  )
}

describe('Peer overview', () => {
  it('renders all peers, selected-company KPIs, and accessible comparisons', async () => {
    renderOverview()

    expect(await screen.findByRole('heading', { name: 'Peer overview' })).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Apple Inc.' })).toBeInTheDocument()
    expect(screen.getAllByRole('radio')).toHaveLength(5)
    expect(screen.getByRole('radio', { name: /AAPL/ })).toBeChecked()
    expect(screen.getByText('$383.3B')).toBeInTheDocument()
    expect(screen.getByText('FY2025 reported revenue')).toBeInTheDocument()
    expect(
      await screen.findByRole('img', {
        name: 'Scatterplot of revenue growth and operating margin by company',
      }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'R&D intensity' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Free-cash-flow margin' })).toBeInTheDocument()
    expect(screen.getByText('Partial peer coverage')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open AAPL company detail' })).toHaveAttribute(
      'href',
      '/companies/AAPL',
    )
    expect(screen.getByRole('link', { name: 'Review data health' })).toHaveAttribute(
      'href',
      '/data-health',
    )
  })

  it('preserves URL selection and states a fiscal-period mismatch', async () => {
    renderOverview(createMockApi(), '/?ticker=MSFT')

    expect(await screen.findByRole('heading', { name: 'Microsoft Corporation' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /MSFT/ })).toBeChecked()
    expect(screen.getByText('Fiscal periods differ')).toBeInTheDocument()
    expect(screen.getByText(/MSFT KPIs use FY2026; peer comparisons use FY2025/)).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('?ticker=MSFT')
  })

  it('replaces an unknown URL ticker with the first available company', async () => {
    const api = createMockApi()
    renderOverview(api, '/?ticker=NOPE')

    expect(await screen.findByRole('heading', { name: 'Apple Inc.' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /AAPL/ })).toBeChecked()
    await waitFor(() => {
      expect(screen.getByTestId('location')).toHaveTextContent('?ticker=AAPL')
    })
    expect(api.summary).toHaveBeenCalledWith('AAPL', expect.any(AbortSignal))
  })

  it('supports keyboard company selection and updates the URL', async () => {
    const user = userEvent.setup()
    renderOverview()
    const meta = await screen.findByRole('radio', { name: /META/ })

    meta.focus()
    await user.keyboard('[Space]')

    expect(await screen.findByRole('heading', { name: 'Meta Platforms, Inc.' })).toBeInTheDocument()
    expect(meta).toBeChecked()
    expect(screen.getByTestId('location')).toHaveTextContent('?ticker=META')
  })

  it('shows loading without fabricated values', () => {
    const pending = new Promise<never>(() => {})
    renderOverview(
      createMockApi({
        companies: vi.fn(() => pending),
        comparison: vi.fn(() => pending),
        health: vi.fn(() => pending),
      }),
    )

    expect(screen.getByText('Loading peer overview')).toBeInTheDocument()
    expect(screen.queryByText('$0.0B')).not.toBeInTheDocument()
  })

  it('offers a retry after an API failure', async () => {
    let attempts = 0
    const api = createMockApi({
      companies: vi.fn(async () => {
        attempts += 1
        if (attempts === 1) throw new Error('Fixture service unavailable')
        return (await createMockApi().companies())
      }),
    })
    const user = userEvent.setup()
    renderOverview(api)

    expect(await screen.findByRole('alert')).toHaveTextContent('Fixture service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('heading', { name: 'Apple Inc.' })).toBeInTheDocument()
    expect(attempts).toBe(2)
  })

  it('shows an empty state for a valid comparison with no rows', async () => {
    renderOverview(
      createMockApi({
        comparison: vi.fn(async () => ({
          ...comparisonResponse,
          data: [],
          meta: { count: 0, filters: { period: 'annual' } },
        })),
      }),
    )

    expect(
      await screen.findByRole('heading', { name: 'No aligned peer data is available' }),
    ).toBeInTheDocument()
  })

  it('labels unavailable values instead of rendering them as zero', async () => {
    renderOverview(createMockApi(), '/?ticker=AMZN')

    expect(await screen.findByRole('heading', { name: 'Amazon.com, Inc.' })).toBeInTheDocument()
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(1)
    expect(screen.queryByText('0.0%')).not.toBeInTheDocument()
    expect(screen.queryByText('$0')).not.toBeInTheDocument()
  })

  it('warns when publication freshness exceeds seven days', async () => {
    renderOverview(
      createMockApi({
        health: vi.fn(async () => ({
          ...healthResponse,
          data: {
            ...healthResponse.data,
            publication: {
              ...healthResponse.data.publication,
              published_at: '2020-01-01T00:00:00Z',
            },
          },
        })),
      }),
    )

    expect(await screen.findByText('Snapshot refresh recommended')).toBeInTheDocument()
  })

  it('ignores a slower summary after selection changes', async () => {
    let resolveApple: ((value: ReturnType<typeof summaryResponse>) => void) | undefined
    const appleSummary = new Promise<ReturnType<typeof summaryResponse>>((resolve) => {
      resolveApple = resolve
    })
    const api = createMockApi({
      summary: vi.fn((ticker: string) =>
        ticker === 'AAPL' ? appleSummary : Promise.resolve(summaryResponse(ticker)),
      ),
    })
    const user = userEvent.setup()
    renderOverview(api)
    const meta = await screen.findByRole('radio', { name: /META/ })

    await user.click(meta)
    expect(await screen.findByRole('heading', { name: 'Meta Platforms, Inc.' })).toBeInTheDocument()
    resolveApple?.(summaryResponse('AAPL'))

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Meta Platforms, Inc.' })).toBeInTheDocument()
    })
  })
})
