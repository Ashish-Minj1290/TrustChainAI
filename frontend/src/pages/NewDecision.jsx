import { useEffect, useRef, useState } from 'react'
import { api, pct } from '../api.js'
import { DecisionBadge, Icon } from '../ui.jsx'

export const SOURCE_META = {
  application_form: { label: 'Application form', note: 'Self-reported by the applicant' },
  credit_bureau: { label: 'Credit bureau', note: 'External credit agency' },
  bank_statements: { label: 'Bank statements', note: 'Six months of transactions' },
  employer_verification: { label: 'Employer verification', note: 'Confirmed by employer HR' },
  kyc_registry: { label: 'KYC registry', note: 'Government identity check' },
}
const FIELD_LABEL = {
  income: 'Monthly income', debt: 'Monthly debt', employment_years: 'Years employed', age: 'Age',
  loan_amount: 'Loan requested', credit_score: 'Credit score', identity_verified: 'Identity verified',
}
const LAYOUT = {
  home_credit: 'Home Credit format',
  facts: 'one value per field',
  sources: 'source columns, used as-is',
}
const IMPORT_MAX = { model: 1000, ai: 20 } // matches importer.MAX_ROWS on the server
const FILTERS = [['all', 'All'], ['pending', 'Pending'], ['wrong', 'Wrong']]

function SourceCard({ name, fields, off, onToggle, onEdit }) {
  const meta = SOURCE_META[name]
  return (
    <div className={`source ${off ? 'off' : ''}`}>
      <div className="source-head">
        <div><strong>{meta.label}</strong><span>{meta.note}</span></div>
        <label className="switch" title={off ? 'Include this source' : 'Treat this source as unavailable'}>
          <input type="checkbox" checked={!off} onChange={onToggle} aria-label={`Use ${meta.label}`} />
          <span aria-hidden="true" />
        </label>
      </div>
      <div className="fields">
        {Object.entries(fields).map(([f, v]) => (
          <label key={f} className="field">
            <span>{FIELD_LABEL[f]}</span>
            {typeof v === 'boolean'
              ? <select value={String(v)} disabled={off} onChange={(e) => onEdit(f, e.target.value === 'true')}>
                  <option value="true">Yes</option><option value="false">No</option>
                </select>
              : <input inputMode="decimal" value={v} disabled={off} onChange={(e) => onEdit(f, e.target.value)} />}
          </label>
        ))}
      </div>
    </div>
  )
}

export default function NewDecision({ onOpen, onChange }) {
  const [applicant, setApplicant] = useState(null) // { applicant_id, sources }
  const [off, setOff] = useState(new Set())
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null)
  const [rows, setRows] = useState([])
  const [filter, setFilter] = useState('all')
  const [mode, setMode] = useState(() => localStorage.getItem('decisionMode') || 'model')
  const [imported, setImported] = useState(null)
  const [importLimit, setImportLimit] = useState(() => (localStorage.getItem('decisionMode') === 'ai' ? IMPORT_MAX.ai : 100))
  const fileInput = useRef(null)
  const pickMode = (m) => { setMode(m); localStorage.setItem('decisionMode', m); setImportLimit((l) => Math.min(Number(l) || 1, IMPORT_MAX[m])) }

  const refresh = () => api('/decisions').then(setRows).catch((e) => setError(e.message))
  useEffect(() => { refresh() }, [])

  const run = async (what, fn) => {
    setBusy(what); setError(null)
    try { await fn() } catch (e) { setError(e.message) } finally { setBusy(null) }
  }

  const load = () => run('load', async () => { setApplicant(await api('/applicants/random')); setOff(new Set()) })

  const edit = (src, field, value) =>
    setApplicant((a) => ({ ...a, sources: { ...a.sources, [src]: { ...a.sources[src], [field]: value } } }))
  const toggle = (src) => setOff((s) => { const n = new Set(s); n.has(src) ? n.delete(src) : n.add(src); return n })

  const scenarios = applicant && [
    ['Inflate stated income ×1.8', () => edit('application_form', 'income', Math.round(Number(applicant.sources.application_form.income) * 180) / 100)],
    ['KYC unavailable', () => setOff((s) => new Set(s).add('kyc_registry'))],
    ['Underage applicant', () => { edit('application_form', 'age', 16); applicant.sources.kyc_registry && edit('kyc_registry', 'age', 16) }],
  ]

  const decide = () => run('decide', async () => {
    const sources = {}
    for (const [src, fields] of Object.entries(applicant.sources)) {
      if (off.has(src)) continue
      sources[src] = {}
      for (const [f, v] of Object.entries(fields)) {
        if (typeof v === 'boolean') { sources[src][f] = v; continue }
        const n = Number(v)
        if (v === '' || Number.isNaN(n)) throw new Error(`${SOURCE_META[src].label}: enter a number for ${FIELD_LABEL[f].toLowerCase()}`)
        sources[src][f] = n
      }
    }
    if (!Object.keys(sources).length) throw new Error('Turn on at least one source')
    const t = await api('/decisions', { method: 'POST', body: { sources, applicant_id: applicant.applicant_id, mode } })
    onChange?.()
    onOpen(t.id)
  })

  const importFile = (e) => {
    const file = e.target.files[0]
    e.target.value = ''  // picking the same file again should re-trigger
    if (!file) return
    setImported(null)  // never leave the previous file's summary next to a new error
    run('import', async () => {
      const body = new FormData()
      body.append('file', file)
      setImported({ name: file.name, ...await api(`/import?mode=${mode}&limit=${importLimit}`, { method: 'POST', body }) })
      await refresh(); onChange?.()
    })
  }

  const simulate = () => run('simulate', async () => { await api('/simulate/decisions?n=30', { method: 'POST' }); await refresh(); onChange?.() })

  const shown = rows.filter((r) => filter === 'all' || (filter === 'pending' ? r.status === 'pending' : r.correct === false))

  return (
    <div className="decide">
      <section className="panel bare">
        <div className="panel-head">
          <div>
            <h1>New decision</h1>
            <p className="muted">Edit any value or switch a source off, then run the decision.</p>
          </div>
          {applicant && (
            <div className="row">
              <button onClick={load} disabled={!!busy}>{busy === 'load' ? 'Loading…' : 'New applicant'}</button>
              <button className="primary" onClick={decide} disabled={!!busy}>
                {busy === 'decide' ? (mode === 'ai' ? 'AI is deciding…' : 'Auditing…') : 'Run decision'}</button>
            </div>
          )}
        </div>

        {error && <p className="error" role="alert">{error}</p>}

        <div className="mode-pick">
          <span className="muted small" id="mode-label">Who decides</span>
          <div className="segmented" role="radiogroup" aria-labelledby="mode-label">
            {[['model', 'Model-driven'], ['ai', 'AI-driven']].map(([k, label]) => (
              <button key={k} role="radio" aria-checked={mode === k} className={mode === k ? 'on' : ''}
                onClick={() => pickMode(k)} disabled={!!busy}>{label}</button>
            ))}
          </div>
          <span className="faint small">{mode === 'ai'
            ? 'An outside AI decides from the evidence (a few seconds). Safety rules apply first.'
            : 'The risk model decides (under 50 ms). Safety rules apply first.'}</span>
        </div>

        {!applicant ? (
          <div className="empty">
            <div className="empty-chain" aria-hidden="true"><i /><i /><i /><i /><i /></div>
            <p><strong>No applicant loaded</strong></p>
            <p className="muted">Five sources report on each applicant. Some of them are unreliable.</p>
            <button className="primary" onClick={load} disabled={!!busy}>{busy === 'load' ? 'Loading…' : 'Load applicant'}</button>
          </div>
        ) : (
          <>
            <div className="scenarios">
              <span className="muted small">Try a scenario</span>
              {scenarios.map(([label, fn]) => <button key={label} className="chip" onClick={fn}>{label}</button>)}
            </div>
            <div className="sources">
              {Object.keys(SOURCE_META).filter((src) => applicant.sources[src]).map((src) => (
                <SourceCard key={src} name={src} fields={applicant.sources[src]} off={off.has(src)}
                  onToggle={() => toggle(src)} onEdit={(f, v) => edit(src, f, v)} />
              ))}
            </div>
            {Object.keys(SOURCE_META).some((src) => !applicant.sources[src]) && (
              <p className="unavailable muted small">Not available for this applicant: {
                Object.keys(SOURCE_META).filter((src) => !applicant.sources[src]).map((src) => SOURCE_META[src].label).join(', ')}</p>
            )}
            <p className="muted small">Applicant <code>{applicant.applicant_id}</code> · outcome hidden until revealed on the Learning page.</p>
          </>
        )}
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Decisions <span className="count">{rows.length}</span></h2>
          </div>
          <div className="row">
            <label className="faint small import-limit">Rows
              <input type="number" min="1" max={IMPORT_MAX[mode]} value={importLimit}
                onChange={(e) => setImportLimit(e.target.value)} disabled={!!busy} />
            </label>
            <input ref={fileInput} type="file" accept=".csv,.xlsx,.xlsm" onChange={importFile} hidden />
            <button className="ghost" onClick={() => fileInput.current.click()} disabled={!!busy}
              title={`Upload a .csv or .xlsx; each row is decided ${mode === 'ai' ? 'by the AI' : 'by the model'}`}>
              {busy === 'import' ? 'Importing…' : 'Import CSV / Excel'}</button>
            <button className="ghost" onClick={simulate} disabled={!!busy}>{busy === 'simulate' ? 'Simulating…' : 'Simulate 30'}</button>
          </div>
        </div>
        {imported && (
          <div className="import-result" role="status">
            <p><strong>{imported.name}</strong>: {imported.decided} of {imported.rows_read} rows decided
              ({LAYOUT[imported.layout]}).{imported.decided > 0 && ` ${Object.entries(imported.by_decision).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(', ')}.`}
              {imported.with_outcome_labels > 0 && ` ${imported.with_outcome_labels} outcomes hidden until you reveal them on the Learning page.`}</p>
            {imported.skipped > 0 && (
              <details><summary className="bad">{imported.skipped} rows skipped</summary>
                <ul className="small">{imported.errors.map((e) => <li key={e.row}>Row {e.row}: {e.error}</li>)}</ul>
              </details>
            )}
          </div>
        )}
        <div className="segmented" role="tablist" aria-label="Filter decisions">
          {FILTERS.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={filter === k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{label}</button>
          ))}
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Decision</th><th className="num">Confidence</th><th className="num">P(default)</th><th>Outcome</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.id} className="clickable" onClick={() => onOpen(r.id)} tabIndex={0}
                  onKeyDown={(e) => e.key === 'Enter' && onOpen(r.id)}>
                  <td><DecisionBadge value={r.decision} />{r.mode === 'ai' && <span className="mode-tag" title="AI-driven decision">AI</span>} <code className="faint">{r.id}</code></td>
                  <td className="num">{pct(r.confidence)}</td>
                  <td className="num">{pct(r.p_default, 1)}</td>
                  <td>{r.status === 'pending' ? <span className="faint">Pending</span>
                    : <span className={r.correct === false ? 'bad' : ''}>{r.actual_default ? 'Defaulted' : 'Repaid'}{r.correct == null ? '' : <> <Icon name={r.correct ? 'check' : 'x'} /></>}</span>}</td>
                </tr>
              ))}
              {!shown.length && <tr><td colSpan={4} className="muted">Nothing here yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
