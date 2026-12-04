import { useEffect, useMemo, useRef, useState } from 'react'
import { Background, Controls, MarkerType, ReactFlow } from '@xyflow/react'
import { API_BASE, api, pct } from '../api.js'
import { DecisionBadge, Icon, Kpi, Meter } from '../ui.jsx'
import { SOURCE_META } from './NewDecision.jsx'

const COLUMN = { source: 0, evidence: 190, feature: 700, decision: 1060 }
const FACTOR_HELP = {
  model_certainty: 'How far P(default) sits from the threshold',
  completeness: 'Share of expected evidence that arrived',
  conflict_factor: 'Penalty for sources that disagree',
  source_trust: 'Average learned trust of the evidence used',
}

const ROW = 40, GROUP_GAP = 28 // evidence row pitch, extra space between source groups

function EvidenceGraph({ graph, theme }) {
  const [focus, setFocus] = useState(null) // feature node whose evidence is traced (hover, or click on touch)
  const layout = useMemo(() => {
    // Lay out by source group: each source sits beside its own evidence rows, so "who reported what" reads left to right.
    const reportedBy = {}, supports = {}, conflicted = {}
    for (const e of graph.edges) {
      if (e.type === 'reported') reportedBy[e.to] = e.from
      if (e.type === 'supports') supports[e.from] = e.to
      if (e.type === 'conflicts') for (const id of [e.from, e.to]) conflicted[id] = e.severity
    }
    const y = {}
    let cursor = 0
    for (const src of graph.nodes.filter((n) => n.type === 'source')) {
      const rows = graph.nodes.filter((n) => n.type === 'evidence' && reportedBy[n.id] === src.id)
      rows.forEach((n, i) => { y[n.id] = cursor + i * ROW })
      y[src.id] = cursor + ((rows.length - 1) * ROW) / 2
      cursor += Math.max(rows.length, 1) * ROW + GROUP_GAP
    }
    // each feature sits level with the average of its evidence, nudged down so features never overlap
    const feats = graph.nodes.filter((n) => n.type === 'feature').map((n) => {
      const ys = Object.keys(supports).filter((ev) => supports[ev] === n.id).map((ev) => y[ev])
      return [n.id, ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0]
    }).sort((a, b) => a[1] - b[1])
    let last = -Infinity
    for (const [id, want] of feats) { y[id] = last = Math.max(want, last + 48) }
    y.decision = (cursor - GROUP_GAP - ROW) / 2

    const nodes = graph.nodes.map((n) => {
      const sev = conflicted[n.id]
      const fedBy = n.type === 'feature' ? Object.values(supports).filter((f) => f === n.id).length : 0
      const base = n.trust != null ? `${n.label} · trust ${pct(n.trust)}`
        : fedBy ? `${n.label} · ${fedBy} source${fedBy > 1 ? 's' : ''}` : n.label.replace('src:', '')
      return {
        id: n.id,
        position: { x: COLUMN[n.type], y: y[n.id] ?? 0 },
        data: { label: sev ? `${base}  ≠ conflict (${sev})` : base },
        // severity class matches the tables: low = amber, high/critical = red
        className: `gnode ${n.type}${n.type === 'decision' ? ` ${n.label.toLowerCase()}` : ''}${sev ? ` conflict ${sev}` : ''}`,
        sourcePosition: 'right', targetPosition: 'left',
      }
    })
    // conflicts are marked on the rows themselves; evidence→feature links stay hidden (13 overlapping hairlines)
    // until a feature is hovered or tapped, then only that feature's links show
    const edges = graph.edges.filter((e) => e.type !== 'conflicts').map((e, i) => ({
      id: `e${i}`, source: e.from, target: e.to, data: { kind: e.type }, // `type` would name a custom React Flow edge
      className: `gedge ${e.type}`, markerEnd: { type: MarkerType.ArrowClosed },
    }))
    return { nodes, edges, supports }
  }, [graph])

  const { nodes, edges } = useMemo(() => {
    const lit = (id) => focus && layout.supports[id] === focus
    return {
      nodes: layout.nodes.map((n) => (lit(n.id) || n.id === focus ? { ...n, className: `${n.className} lit` } : n)),
      edges: layout.edges.map((e) => (e.data.kind === 'supports' && e.target === focus ? { ...e, className: `${e.className} show` } : e)),
    }
  }, [layout, focus])

  const pick = (_, n) => n.id.startsWith('feat:') && setFocus(n.id)
  // keyboard: graph nodes are focusable, so tabbing onto a feature traces it the same way hover does
  const onFocus = (e) => {
    const id = e.target.closest?.('.react-flow__node')?.dataset.id
    if (id?.startsWith('feat:')) setFocus(id)
  }
  return (
    <div className="graph" aria-label="Evidence graph: sources, evidence, resolved features and decision. Hover, tap or tab to a feature to trace its evidence."
      onFocus={onFocus} onBlur={() => setFocus(null)}>
      <ReactFlow forceColorMode={theme} nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: 0.04 }} minZoom={0.2} nodesConnectable={false} proOptions={{ hideAttribution: true }}
        onNodeMouseEnter={pick} onNodeClick={pick} onNodeMouseLeave={() => setFocus(null)} onPaneClick={() => setFocus(null)}>
        <Background gap={24} />
        <Controls showInteractive={false} position="top-right" />
      </ReactFlow>
    </div>
  )
}

function Stage({ n, title, children }) {
  return (
    <section className="stage" id={`stage-${n}`}>
      <h3><span className="step">{n}</span>{title}</h3>
      {children}
    </section>
  )
}

function Contributions({ items }) {
  const max = Math.max(...items.map((c) => Math.abs(c.log_odds)), 0.01)
  return (
    <div className="contrib">
      <div className="contrib-axis small"><span>← toward repay</span><span>toward default →</span></div>
      {items.map((c) => (
        <div key={c.feature} className="contrib-row" title={`${c.feature}: ${c.log_odds} log-odds`}>
          <span className="contrib-label">{c.feature.replaceAll('_', ' ')} <code className="faint">{c.value}</code></span>
          <div className="contrib-track">
            <div className={`contrib-bar ${c.pushes_toward}`}
              style={{ width: `${(Math.abs(c.log_odds) / max) * 50}%`, [c.log_odds > 0 ? 'left' : 'right']: '50%' }} />
          </div>
          <span className="num small">{c.log_odds > 0 ? '+' : ''}{c.log_odds.toFixed(2)}</span>
        </div>
      ))}
    </div>
  )
}

// Advisory AI second opinion, streamed from the backend's provider chain (Gemini / OpenRouter / Grok).
const VERDICT = { AGREE: ['approve', 'check', 'AI agrees'], DISAGREE: ['reject', 'x', 'AI disagrees'], UNSURE: ['refer', 'flag', 'AI is unsure'] }

function SecondOpinion({ id }) {
  const [state, setState] = useState({ status: 'idle', text: '', via: '', error: '' })
  const ctrl = useRef(null)
  useEffect(() => () => ctrl.current?.abort(), [id]) // leaving the decision cancels an answer in flight

  const run = async () => {
    ctrl.current?.abort()
    ctrl.current = new AbortController()
    setState({ status: 'loading', text: '', via: '', error: '' })
    try {
      const res = await fetch(`${API_BASE}/api/decisions/${id}/review`, { method: 'POST', signal: ctrl.current.signal })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body.detail ?? res.statusText)
      }
      const via = `${res.headers.get('X-AI-Provider')} · ${res.headers.get('X-AI-Model')}`
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let text = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        text += decoder.decode(value, { stream: true })
        setState({ status: 'streaming', text, via, error: '' })
      }
      setState({ status: 'done', text, via, error: '' })
    } catch (e) {
      if (e.name !== 'AbortError') setState((s) => ({ ...s, status: 'error', error: e.message }))
    }
  }

  const busy = state.status === 'loading' || state.status === 'streaming'
  // Line 1 is "VERDICT: AGREE|DISAGREE|UNSURE - one sentence"; anything else is shown as plain text.
  const m = state.text.match(/^\s*VERDICT:\s*(AGREE|DISAGREE|UNSURE)\b\s*[-–—:]?\s*/i)
  const verdict = m && VERDICT[m[1].toUpperCase()]
  const body = m ? state.text.slice(m[0].length) : state.text
  return (
    <section className="panel explain">
      <div className="panel-head">
        <div>
          <h2>AI second opinion</h2>
          <p className="muted small">Reviews this decision using only what was known at the time. Advisory: it doesn't change the decision.</p>
        </div>
        <button className={state.status === 'idle' ? 'primary' : ''} onClick={run} disabled={busy}>
          {busy ? 'Asking…' : state.status === 'idle' ? 'Get a second opinion' : 'Ask again'}
        </button>
      </div>
      {verdict && <p><span className={`badge ${verdict[0]}`}><Icon name={verdict[1]} />{verdict[2]}</span></p>}
      {state.text && <p className={`explain-text ${state.status === 'streaming' ? 'streaming' : ''}`} aria-live="polite">{body}</p>}
      {state.via && <p className="faint small">via {state.via}</p>}
      {state.status === 'error' && <p className="error" role="alert">{state.error}</p>}
    </section>
  )
}

function ChainRail({ links }) {
  return (
    <nav className="rail" aria-label="Audit chain">
      <div className="rail-title">Audit chain</div>
      <ol>
        {links.map(([n, title, summary, tone, hash]) => (
          <li key={n} className={tone ?? ''}>
            <a href={`#stage-${n}`} onClick={(e) => { e.preventDefault(); document.getElementById(`stage-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>
              <span className="rail-dot">{n}</span>
              <span>
                <span className="rail-name">{title}</span><span className="rail-sum">{summary}</span>
                {hash && <code className="rail-hash" title={`Ledger entry hash: ${hash}`}><Icon name="link" /> {hash.slice(0, 8)}…{hash.slice(-4)}</code>}
              </span>
            </a>
          </li>
        ))}
      </ol>
    </nav>
  )
}

export default function DecisionView({ id, onChange, theme }) {
  const [t, setT] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [showJson, setShowJson] = useState(false)
  // on phones the fitted graph is too small to read, so the readable evidence rows come first and the graph is opt-in
  const [showGraph, setShowGraph] = useState(() => !window.matchMedia('(max-width: 720px)').matches)

  const load = () => api(`/decisions/${id}`).then(setT).catch((e) => setError(e.message))
  useEffect(() => { setT(null); load() }, [id])

  const record = async (actualDefault) => {
    setBusy(true)
    try { await api('/outcomes', { method: 'POST', body: { decision_id: id, actual_default: actualDefault } }); await load(); onChange?.() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  if (error && !t) return <p className="error" role="alert">{error}</p>
  if (!t) return <p className="muted">Loading audit trail…</p>
  const { reasoning: r, uncertainty: u, outcome: o } = t
  const m = u.missing_info
  const sources = new Set(t.evidence.map((e) => e.source)).size
  const missingCount = m.missing_sources.length + m.missing_fields.length
  const overridden = r.model_says && r.model_says !== t.decision.outcome
  const conflictSev = {} // "source.field" → severity, for marking each disagreeing claim
  for (const c of t.conflicts) for (const s of c.sources) conflictSev[`${s.source}.${c.field}`] = c.severity
  const claims = Object.keys(conflictSev).length
  const by = t.decision.decided_by // the API fills this in for records from before decision modes existed
  const decidedBy = by === 'ai' ? `Decided by AI · ${r.ai.provider} · ${r.ai.model}`
    : by === 'model' ? 'Decided by the risk model'
    : t.decision.mode === 'ai' ? 'Decided by a safety rule, before the AI was asked' : 'Decided by a safety rule'

  const links = [
    [1, 'Evidence', `${t.evidence.length} items · ${sources} sources`],
    [2, 'Reasoning', r.p_default == null ? 'model not run' : `P(default) ${pct(r.p_default, 1)}`],
    [3, 'Uncertainty', `confidence ${pct(u.confidence)} · ${missingCount ? `${missingCount} missing` : 'complete'}`, missingCount ? 'warn' : ''],
    [4, 'Conflicts', t.conflicts.length ? `${t.conflicts.length} found` : 'none', t.conflicts.length ? 'warn' : ''],
    [5, 'Policy', t.policy.fired.length ? `${t.policy.fired.join(', ')} fired` : 'all rules passed', t.policy.fired.length ? 'warn' : ''],
    // only steps 6 and 7 are ledger entries: the decision trace (steps 1–6) and the outcome are each sealed by one hash
    [6, 'Decision', t.decision.outcome, '', t._hash],
    [7, 'Outcome', !o ? 'pending' : `${o.actual_default ? 'defaulted' : 'repaid'}${o.correct == null ? '' : o.correct ? ' · correct' : ' · wrong'}`,
      o?.correct === false ? 'bad' : o?.correct ? 'good' : 'pending', o?._hash],
  ]

  return (
    <div className="audit">
      <ChainRail links={links} />
      <div className="audit-main">
        <section className="verdict">
          <div className="verdict-main">
            <DecisionBadge value={t.decision.outcome} size="lg" />
            {o && (
              <span className={`verdict-outcome ${o.correct === false ? 'bad' : o.correct ? 'ok' : ''}`}>
                → {o.actual_default ? 'defaulted' : 'repaid'}{o.correct == null ? '' : o.correct ? ' · correct' : ' · wrong'}
              </span>
            )}
            <div>
              <h1>{t.decision.reason}</h1>
              <p className={`decided-by ${by}`}><Icon name={by === 'ai' ? 'spark' : by === 'model' ? 'check' : 'flag'} />{decidedBy}</p>
              <p className="muted small">Decision <code>{t.id}</code> · {new Date(t.created_at).toLocaleString()}
                {overridden && <> · the model alone would say <strong>{r.model_says}</strong></>}</p>
            </div>
          </div>
          <div className="kpis">
            <Kpi value={pct(u.confidence)} label="Confidence" />
            <Kpi value={pct(r.p_default, 1)} label="P(default)" />
            <Kpi value={t.conflicts.length} label="Fields in conflict" tone={t.conflicts.length ? 'warn' : ''} />
            <Kpi value={missingCount} label="Missing" tone={missingCount ? 'warn' : ''} />
          </div>
        </section>

        <SecondOpinion id={t.id} />

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Evidence graph</h2>
              <p className="muted small">Sources → reported values (with trust) → features → decision. Hover or tap a feature to trace its evidence.
                {t.conflicts.length > 0 && ` ${claims} claims marked ≠ disagree on ${t.conflicts.length} field${t.conflicts.length > 1 ? 's' : ''}.`}</p>
            </div>
          </div>
          {showGraph ? <EvidenceGraph graph={t.graph} theme={theme} />
            : <button onClick={() => setShowGraph(true)}>Show evidence graph</button>}
        </section>

        {error && <p className="error" role="alert">{error}</p>}

        <div className="stages">
          <Stage n={1} title="Evidence used & provenance">
            <table className="evidence-table">
              <thead><tr><th>Source</th><th>Field</th><th className="num">Reported</th><th>Learned trust</th></tr></thead>
              <tbody>{t.evidence.map((e) => (
                <tr key={e.id}>
                  <td>{SOURCE_META[e.source]?.label ?? e.source}</td>
                  <td>{e.field.replaceAll('_', ' ')}
                    {conflictSev[`${e.source}.${e.field}`] && <> <span className={`sev ${conflictSev[`${e.source}.${e.field}`]}`}>≠ conflict</span></>}</td>
                  <td className="num"><code>{String(e.value)}</code></td>
                  {/* amber below the 80% starting trust, same rule as the Learning page's trust chart */}
                  <td><div className="trust-cell"><Meter value={e.trust} label={`${e.id} trust`} warnBelow={0.8} /><span className="num small">{pct(e.trust)}</span></div></td>
                </tr>
              ))}</tbody>
            </table>
            <p className="muted small">Retrieved {new Date(t.evidence[0]?.retrieved_at).toLocaleString()}</p>
          </Stage>

          <Stage n={2} title="Reasoning path">
            {r.path ? <ol className="path">{r.path.map((p) => <li key={p}>{p}</li>)}</ol> : <p>{r.note}</p>}
            <table>
              <thead><tr><th>Feature</th><th className="num">Value</th><th>How it was resolved</th></tr></thead>
              <tbody>{Object.entries(r.resolved_features).map(([f, v]) => (
                <tr key={f}><td>{f.replaceAll('_', ' ')}</td><td className="num"><code>{String(v.value)}</code></td><td className="muted small">{v.reason}</td></tr>
              ))}</tbody>
            </table>
            {r.contributions && <>
              <h4>What drove the model (log-odds)</h4>
              <Contributions items={r.contributions} />
            </>}
          </Stage>

          <Stage n={3} title="Uncertainty & missing information">
            {u.factors ? (
              <div className="factors">
                {Object.entries(u.factors).map(([k, v]) => (
                  <div key={k} className="factor">
                    <div className="factor-top"><span>{k.replaceAll('_', ' ')}</span><span className="num">{v.toFixed(2)}</span></div>
                    <Meter value={v} label={k} />
                    <span className="faint small">{FACTOR_HELP[k]}</span>
                  </div>
                ))}
                <div className="factor-result">
                  <span>Raw (product) <strong className="num">{u.raw_confidence.toFixed(2)}</strong></span>
                  <span aria-hidden="true">→</span>
                  <span>Calibrated <strong className="num">{u.confidence.toFixed(2)}</strong></span>
                  <span className="muted small">band {u.calibration.bin}: {u.calibration.n} past outcomes, observed accuracy {pct(u.calibration.observed_accuracy)}</span>
                </div>
              </div>
            ) : <p>Model not run, so confidence is 0.</p>}
            <dl className="missing">
              <dt>Completeness</dt><dd>{pct(m.completeness)}</dd>
              <dt>Missing sources</dt><dd>{m.missing_sources.map((s) => SOURCE_META[s]?.label ?? s).join(', ') || 'none'}</dd>
              <dt>Missing fields</dt><dd>{m.missing_fields.join(', ') || 'none'}</dd>
              <dt>Single-source fields</dt><dd>{m.uncorroborated_fields.join(', ') || 'none'}</dd>
            </dl>
          </Stage>

          <Stage n={4} title="Conflicting evidence">
            {t.conflicts.length === 0 ? <p className="muted">No sources disagree beyond tolerance.</p> : (
              <table>
                <thead><tr><th>Field</th><th>Severity</th><th className="num">Spread</th><th>What each source claimed</th></tr></thead>
                <tbody>{t.conflicts.map((c) => (
                  <tr key={c.field}><td>{c.field.replaceAll('_', ' ')}</td><td><span className={`sev ${c.severity}`}>{c.severity}</span></td>
                    <td className="num">{pct(c.spread)} <span className="faint small">tol {pct(c.tolerance)}</span></td>
                    <td className="small">{c.sources.map((s) => <div key={s.source}>{SOURCE_META[s.source]?.label}: <code>{String(s.value)}</code></div>)}</td></tr>
                ))}</tbody>
              </table>
            )}
          </Stage>

          <Stage n={5} title="Policy constraints">
            <ul className="rules">
              {t.policy.rules.map((p) => (
                <li key={p.id} className={p.fired ? 'fired' : ''}>
                  <span className="rule-state" aria-hidden="true">{p.fired ? '●' : '○'}</span>
                  <code>{p.id}</code><span>{p.rule}</span>
                  <span className="rule-effect">{p.fired ? `Fired → ${p.effect}` : `Passed`}</span>
                </li>
              ))}
              {!t.policy.rules.length && <li className="muted">Policy not evaluated: the model could not run.</li>}
            </ul>
          </Stage>

          <Stage n={6} title="Decision">
            <p className="decision-line"><DecisionBadge value={t.decision.outcome} /> {t.decision.reason}</p>
            {r.ai && <details><summary className="small">The AI's exact reply (stored in the ledger)</summary><pre className="json">{r.ai.raw}</pre></details>}
            {r.model_says && <p className="muted small">Model alone: {r.model_says} (P(default) {pct(r.p_default, 1)} vs threshold {pct(r.threshold)}), model v{r.model.version}.</p>}
            <div className="hash"><span className="faint small">Ledger hash</span><code>{t._hash}</code></div>
          </Stage>

          <Stage n={7} title="Post-decision outcome & error attribution">
            {!o ? (
              <div className="record">
                <p className="muted">No outcome yet. What happened to this loan?</p>
                <div className="row">
                  <button onClick={() => record(false)} disabled={busy}>Repaid</button>
                  <button onClick={() => record(true)} disabled={busy}>Defaulted</button>
                </div>
              </div>
            ) : (
              <>
                <p className="outcome-line">
                  Actual <strong>{o.actual_default ? 'defaulted' : 'repaid'}</strong> · model predicted {o.predicted_default == null ? '—' : o.predicted_default ? 'default' : 'repay'} ·{' '}
                  {o.correct == null ? 'not scored' : o.correct ? <span className="ok"><Icon name="check" /> prediction correct</span> : <span className="bad"><Icon name="x" /> prediction wrong</span>}
                </p>
                {o.attribution && (
                  <div className="callout">
                    <strong>Cause: {o.attribution.cause.replace('_', ' ')}</strong>
                    <p>{o.attribution.explanation}</p>
                    {o.attribution.p_default_on_verified_facts != null && <p className="small">P(default) on verified facts: {pct(o.attribution.p_default_on_verified_facts, 1)}</p>}
                    {o.attribution.misleading_evidence.length > 0 && <p className="small">Misleading evidence: {o.attribution.misleading_evidence.map((x) => `${x.evidence} (said ${x.reported}, was ${x.verified})`).join('; ')}</p>}
                    <p className="small">Pushed toward the wrong answer: {o.attribution.drivers_toward_wrong_answer.map((d) => d.feature.replaceAll('_', ' ')).join(', ') || '—'}</p>
                  </div>
                )}
                {o.source_audit.length > 0 && <>
                  <h4>Source audit against verified facts</h4>
                  <table>
                    <thead><tr><th>Evidence</th><th className="num">Reported</th><th className="num">Verified</th><th className="num">Error</th><th>Trust</th></tr></thead>
                    <tbody>{o.source_audit.map((a) => (
                      <tr key={a.evidence}><td>{a.evidence}</td><td className="num"><code>{String(a.reported)}</code></td><td className="num"><code>{String(a.verified)}</code></td>
                        <td className="num">{pct(a.rel_error, 1)}</td><td>{a.accurate ? <span className="ok"><Icon name="check" /> raised</span> : <span className="bad"><Icon name="x" /> lowered</span>}</td></tr>
                    ))}</tbody>
                  </table>
                </>}
              </>
            )}
          </Stage>
        </div>

        <section className="panel">
          <button className="ghost" onClick={() => setShowJson(!showJson)} aria-expanded={showJson}>{showJson ? 'Hide' : 'Show'} machine-readable trace (JSON)</button>
          {showJson && <pre className="json">{JSON.stringify(t, null, 2)}</pre>}
        </section>
      </div>
    </div>
  )
}
