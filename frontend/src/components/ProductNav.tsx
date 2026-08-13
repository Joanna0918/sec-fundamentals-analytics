import { Link, NavLink, useLocation } from 'react-router-dom'

export function ProductNav({ companyTicker = 'AAPL' }: { companyTicker?: string }) {
  const location = useLocation()
  return (
    <nav aria-label="Product views" className="product-nav">
      <NavLink end to="/">
        Peer overview
      </NavLink>
      <Link
        aria-current={location.pathname.startsWith('/companies/') ? 'page' : undefined}
        to={`/companies/${companyTicker}`}
      >
        Company detail
      </Link>
      <NavLink to="/data-health">Data health</NavLink>
    </nav>
  )
}

interface Breadcrumb {
  label: string
  to?: string
}

export function Breadcrumbs({ items }: { items: Breadcrumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="breadcrumbs">
      <ol>
        {items.map((item, index) => (
          <li key={item.label}>
            {item.to ? <Link to={item.to}>{item.label}</Link> : <span aria-current="page">{item.label}</span>}
            {index < items.length - 1 && <span aria-hidden="true">/</span>}
          </li>
        ))}
      </ol>
    </nav>
  )
}
