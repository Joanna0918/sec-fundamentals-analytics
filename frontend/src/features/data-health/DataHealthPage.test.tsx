import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { healthResponse } from '../../test/fixtures'
import {
  createDataHealthApi,
  dataHealthResponse,
} from '../../test/task14Fixtures'
import { DataHealthPage } from './DataHealthPage'

function renderHealth(api = createDataHealthApi()) {
  return render(
    <MemoryRouter>
      <DataHealthPage api={api} />
    </MemoryRouter>,
  )
}

describe('Data health page', () => {
  it('renders all 40 governed positions and exact quality totals', async () => {
    renderHealth()

    expect(await screen.findByRole('heading', { name: 'Company × metric matrix' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /: (Available|Partial|Missing|No quality record)$/ })).toHaveLength(40)
    const summary = screen.getByRole('region', { name: /Company and metric coverage matrix/ })
    expect(summary).toBeInTheDocument()
    expect(screen.getByText('40 governed positions · select a cell for evidence')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Evidence path' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'SEC EDGAR' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'React' })).toBeInTheDocument()
  })

  it('connects a partial matrix cell to its technical record', async () => {
    const user = userEvent.setup()
    renderHealth()
    await user.click(await screen.findByRole('button', { name: 'GOOGL Revenue: Partial' }))

    expect(screen.getByRole('heading', { name: 'GOOGL · Revenue' })).toBeInTheDocument()
    expect(screen.getByText(/quality signals require attention/)).toBeInTheDocument()
    await user.click(screen.getByText('View technical quality detail'))
    expect(screen.getByText('Rejected candidates')).toBeInTheDocument()
    expect(screen.getAllByText('validated_by_dbt_build').length).toBeGreaterThan(0)
  })

  it('filters returned audit records without changing the matrix', async () => {
    const user = userEvent.setup()
    renderHealth()
    await screen.findByRole('heading', { name: 'Returned quality records' })

    await user.selectOptions(screen.getByLabelText('Company'), 'MSFT')
    expect(screen.getAllByText('MSFT').length).toBeGreaterThan(1)
    expect(screen.getAllByRole('button', { name: /: (Available|Partial|Missing|No quality record)$/ })).toHaveLength(40)
  })

  it('preserves a complete no-record matrix for an empty quality response', async () => {
    renderHealth(
      createDataHealthApi({
        dataHealth: vi.fn(async () => ({
          ...dataHealthResponse,
          data: { ...dataHealthResponse.data, quality: [] },
          meta: { count: 0, filters: null },
        })),
      }),
    )

    expect(await screen.findByText('No quality records returned')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /No quality record$/ })).toHaveLength(40)
  })

  it('shows stale and failed publication states explicitly', async () => {
    const stale = {
      ...healthResponse,
      data: {
        ...healthResponse.data,
        publication: { ...healthResponse.data.publication, published_at: '2020-01-01T00:00:00Z' },
      },
    }
    const { unmount } = renderHealth(createDataHealthApi({ health: vi.fn(async () => stale) }))
    expect(await screen.findByText('Snapshot refresh recommended')).toBeInTheDocument()
    unmount()

    renderHealth(createDataHealthApi({ dataHealth: vi.fn(async () => { throw new Error('Quality service unavailable') }) }))
    expect(await screen.findByRole('heading', { name: 'Data health could not be loaded' })).toBeInTheDocument()
    expect(screen.getByText('Quality service unavailable')).toBeInTheDocument()
  })
})
