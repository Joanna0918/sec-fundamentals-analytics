import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { Breadcrumbs, ProductNav } from './ProductNav'

describe('Product navigation', () => {
  it('marks any governed company route as the current company-detail view', () => {
    render(
      <MemoryRouter initialEntries={['/companies/MSFT']}>
        <ProductNav companyTicker="MSFT" />
      </MemoryRouter>,
    )

    expect(screen.getByRole('link', { name: 'Company detail' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('link', { name: 'Company detail' })).toHaveAttribute(
      'href',
      '/companies/MSFT',
    )
  })

  it('uses only the final breadcrumb as the current page', () => {
    render(
      <MemoryRouter initialEntries={['/data-health']}>
        <Breadcrumbs items={[{ label: 'Peer overview', to: '/' }, { label: 'Data health' }]} />
      </MemoryRouter>,
    )

    expect(screen.getByRole('link', { name: 'Peer overview' })).not.toHaveAttribute(
      'aria-current',
    )
    expect(screen.getByText('Data health')).toHaveAttribute('aria-current', 'page')
  })
})
