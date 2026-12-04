import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { Icon } from './ui.jsx'
import NewDecision from './pages/NewDecision.jsx'
// the graph (xyflow) and chart (recharts) libraries load only when their page opens, keeping first load small
const DecisionView = lazy(() => import('./pages/DecisionView.jsx'))
const Learning = lazy(() => import('./pages/Learning.jsx'))

function LedgerPill({ ledger, onVerify }) {
  if (!ledger) return null
  const ok = ledger.valid
  return (
    <button className={`ledger-pill ${ok ? 'ok' : 'broken'}`} onClick={onVerify}
      title={ok ? `Head ${ledger.head}` : `Hash mismatch at entry #${ledger.broken_at_seq}`}>
      <span className="dot" aria-hidden="true" />
      {ok ? `Ledger verified · ${ledger.entries} entries` : `Ledger tampered · entry #${ledger.broken_at_seq}`}
    </button>
  )
}

export default function App() {
  const [page, setPage] = useState('decide')
  const [decisionId, setDecisionId] = useState(null)
  const [ledger, setLedger] = useState(null)
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('theme', theme)
  }, [theme])
  const open = (id) => { setDecisionId(id); setPage('decision'); window.scrollTo(0, 0) }
  const verifyLedger = useCallback(() => api('/ledger/verify').then(setLedger).catch(() => setLedger(null)), [])
  useEffect(() => { verifyLedger() }, [verifyLedger, page])
  // warm the lazy pages once the first screen is up, so switching tabs never waits on a download
  useEffect(() => { import('./pages/DecisionView.jsx'); import('./pages/Learning.jsx') }, [])

  const tabs = [['decide', 'Decide'], ['decision', 'Audit trail'], ['learning', 'Learning & ledger']]
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="mark" aria-hidden="true"><i /><i /><i /></span>
          <strong>TrustChain AI</strong>
          <span className="brand-sub">Self-auditing loan decisions</span>
        </div>
        <nav aria-label="Pages">
          {tabs.map(([key, label]) => (
            <button key={key} className={page === key ? 'tab active' : 'tab'} aria-current={page === key ? 'page' : undefined}
              onClick={() => setPage(key)} disabled={key === 'decision' && !decisionId}
              title={key === 'decision' && !decisionId ? 'Open a decision from a list first' : undefined}>{label}</button>
          ))}
        </nav>
        <LedgerPill ledger={ledger} onVerify={verifyLedger} />
        <button className="ghost theme-toggle" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
          <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
        </button>
      </header>
      <main>
        <Suspense fallback={<p className="muted">Loading…</p>}>
          {page === 'decide' && <NewDecision onOpen={open} onChange={verifyLedger} />}
          {page === 'decision' && decisionId && <DecisionView id={decisionId} onChange={verifyLedger} theme={theme} />}
          {page === 'learning' && <Learning onOpen={open} onChange={verifyLedger} />}
        </Suspense>
      </main>
    </div>
  )
}
