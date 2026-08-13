import { Link, Route, Routes } from 'react-router-dom'

import { AppShell } from './components/AppShell'
import { CompanyDetailPage } from './features/company-detail/CompanyDetailPage'
import { DataHealthPage } from './features/data-health/DataHealthPage'
import { PeerOverviewPage } from './features/peer-overview/PeerOverviewPage'
import './App.css'

function App() {
  return (
    <Routes>
      <Route element={<PeerOverviewPage />} path="/" />
      <Route element={<CompanyDetailPage />} path="/companies/:ticker" />
      <Route element={<DataHealthPage />} path="/data-health" />
      <Route
        element={
          <AppShell pageTitle="Page not found" registerLabel="Route" registerValue="Not found">
            <main className="dashboard">
              <section className="state-panel" role="alert">
                <p className="utility-label">Unknown destination</p>
                <h2>This research view does not exist</h2>
                <p>Use the governed product navigation or return to the peer overview.</p>
                <Link className="state-link" to="/">Return to peer overview</Link>
              </section>
            </main>
          </AppShell>
        }
        path="*"
      />
    </Routes>
  )
}

export default App
