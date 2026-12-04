import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, pct } from '../api.js'
import { DecisionBadge, Kpi } from '../ui.jsx'

// Plain-language result line for each action.
const DESCRIBE = {
  simulate: (r) => `Created ${r.created} decisions: ${Object.entries(r.by_decision).map(([k, v]) => `${v} ${k}`).join(', ')}.`,
  reveal: (r) => r.resolved ? `Revealed ${r.resolved} outcomes. ${r.correct} predictions were right (${pct(r.accuracy, 1)}). Source trust updated.` : 'No pending decisions to reveal.',
  retrain: (r) => `Model v${r.version} trained on ${r.trained_on} rows (${r.from_outcomes} from real outcomes). New decisions will use it.`,
  verify: (r) => r.valid ? `All ${r.entries} ledger entries verified. Head ${r.head.slice(0, 16)}…` : `Hash chain broken at entry #${r.broken_at_seq} (${r.kind} ${r.ref_id}).`,
  tamper: (r) => `Flipped the verdict stored in entry #${r.tampered_seq}. Verification now fails at entry #${r.verify.broken_at_seq}.`,
  reset: () => 'Demo data cleared. Simulate decisions to start again, or run python -m app.seed.',
}

// CSS variables from styles.css, so charts follow the light/dark switch without re-rendering.
// orange/amber is reserved for severity, so comparison series are neutral grey
// lime stays reserved for verified/approved, so the third series is a pale blue (dashed, see TRACKED lines)
const C = { s1: 'var(--data)', s2: 'var(--ink-2)', s3: 'var(--code)', low: 'var(--warn)', grid: 'var(--line)', axis: 'var(--line-strong)', ink2: 'var(--ink-2)', ref: 'var(--ink-3)' }
const TRACKED = ['application_form.income', 'application_form.debt', 'bank_statements.income']
const axis = { stroke: C.axis, tick: { fill: C.ink2, fontSize: 12 } }
// legend text stays in text ink; the colored marker carries series identity
const legendText = (v) => <span style={{ color: C.ink2 }}>{v}</span>
const tip = {
  contentStyle: { borderRadius: 8, background: 'var(--raised)', border: '1px solid var(--line-strong)', fontSize: 12, color: 'var(--ink)' },
  labelStyle: { color: 'var(--ink)' }, cursor: { stroke: 'var(--line-strong)', fill: 'var(--data-bg)' },
}

function ChartCard({ title, subtitle, children, height = 260 }) {
  return (
    <section className="chart">
      <h2>{title}</h2>
      {subtitle && <p className="muted small">{subtitle}</p>}
      <div style={{ height }}><ResponsiveContainer>{children}</ResponsiveContainer></div>
    </section>
  )
}

const DECIDERS = [['ai', 'AI-driven'], ['model', 'Risk model'], ['guardrail', 'Safety rule']]
const graded = (x) => `${x.correct} of ${x.graded} right${x.referred ? ` · ${x.referred} referred` : ''}`

// Who decides better? Head-to-head grades both calls on the same applicants; REFER is never graded,
// so the referral count is shown beside every accuracy (referring the hard cases flatters accuracy).
function AiVsModel({ v }) {
  if (!v) return null
  const h = v.head_to_head
  const few = h.ai.graded < 20
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>AI vs model accuracy</h2>
          <p className="muted small">Graded against real outcomes: APPROVE is right if the loan repaid, REJECT if it defaulted. REFER is not graded.</p>
        </div>
      </div>
      {!h.ai.resolved ? (
        <p className="muted">No AI-driven decision has an outcome yet.</p>
      ) : (
        <>
          <h3>Head to head, on the {h.ai.resolved} applicant{h.ai.resolved === 1 ? '' : 's'} the AI decided</h3>
          <div className="kpis vs">
            <Kpi value={pct(h.ai.accuracy, 1)} label={`AI · ${graded(h.ai)}`} />
            <Kpi value={pct(h.model.accuracy, 1)} label={`Model on the same applicants · ${graded(h.model)}`} />
          </div>
          <p className="small">{h.disagreed
            ? <>They disagreed on {h.disagreed}. AI right: {h.ai_right_when_disagreed} · model right: {h.model_right_when_disagreed} · AI referred to a human instead: {h.ai_referred_when_disagreed}.</>
            : 'They made the same call every time.'}</p>
          {few && <p className="small warn-note">Only {h.ai.graded} graded AI call{h.ai.graded === 1 ? '' : 's'} so far: too few to say which is better.</p>}
        </>
      )}
      <h3 className="spaced">All decisions, by who made them</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Decided by</th><th className="num">Outcomes known</th><th className="num">Right</th><th className="num">Referred</th><th className="num">Accuracy</th></tr></thead>
          <tbody>{DECIDERS.map(([k, label]) => {
            const x = v.by_decider[k]
            return (
              <tr key={k}><td>{label}</td><td className="num">{x.resolved}</td><td className="num">{x.correct} / {x.graded}</td>
                <td className="num">{x.referred}</td><td className="num">{pct(x.accuracy, 1)}</td></tr>
            )
          })}</tbody>
        </table>
      </div>
      <p className="faint small">Different rows saw different applicants, so only the head-to-head above is a like-for-like comparison.</p>
    </section>
  )
}

export default function Learning({ onOpen, onChange }) {
  const [s, setS] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(null)

  const load = () => api('/stats').then(setS).catch((e) => setMsg({ error: e.message }))
  useEffect(() => { load() }, [])

  const act = (kind, path, method = 'POST') => async () => {
    setBusy(kind)
    try {
      const r = await api(path, { method })
      const bad = r.valid === false || r.verify?.valid === false
      setMsg({ text: DESCRIBE[kind](r), tone: bad ? 'error' : 'note' })
      await load(); onChange?.()
    } catch (e) { setMsg({ text: e.message, tone: 'error' }) } finally { setBusy(null) }
  }

  if (!s) return <p className="muted">Loading…</p>

  const MIN_N = 5 // bands with fewer outcomes are noise, not signal
  const acc = (b) => (b.n >= MIN_N ? b.accuracy : null)
  const calib = s.calibration.raw.map((b, i) => ({
    band: +((b.lo + b.hi) / 2).toFixed(2), raw: acc(b), calibrated: acc(s.calibration.calibrated[i]),
  })).filter((b) => b.raw != null || b.calibrated != null)

  const history = {}
  for (const h of s.trust_history) if (TRACKED.includes(h.key)) (history[h.resolved] ??= { resolved: h.resolved })[h.key] = +h.trust.toFixed(3)
  const historyRows = [{ resolved: 0, ...Object.fromEntries(TRACKED.map((k) => [k, 0.8])) }, ...Object.values(history)]

  return (
    <div className="stack">
      <div className="kpi-strip">
        <Kpi value={s.decisions} label="Decisions" />
        <Kpi value={s.resolved} label="Outcomes known" />
        <Kpi value={pct(s.model_accuracy, 1)} label="Prediction accuracy" />
        <Kpi value={pct(s.decision_accuracy, 1)} label="Decision accuracy (excl. REFER)" />
        <Kpi value={`v${s.model.version}`} label={`Model · ${s.model.trained_on.toLocaleString()} rows`} />
        <Kpi value={`${s.error_causes.evidence_error ?? 0} / ${s.error_causes.model_error ?? 0}`} label="Errors: evidence / model" />
      </div>

      <section className="panel controls">
        <div className="loop">
          <h2>Learning loop</h2>
          <div className="steps">
            <button className="ghost" onClick={act('simulate', '/simulate/decisions?n=30')} disabled={!!busy}>
              <span className="step">1</span>{busy === 'simulate' ? 'Simulating…' : 'Simulate 30 decisions'}</button>
            <span className="arrow" aria-hidden="true">→</span>
            <button className="primary" onClick={act('reveal', '/simulate/outcomes?n=50')} disabled={!!busy || !s.pending}>
              <span className="step">2</span>{busy === 'reveal' ? 'Revealing…' : `Reveal outcomes (${s.pending} pending)`}</button>
            <span className="arrow" aria-hidden="true">→</span>
            <button className="ghost" onClick={act('retrain', '/model/retrain')} disabled={!!busy || !s.resolved}>
              <span className="step">3</span>{busy === 'retrain' ? 'Retraining…' : 'Retrain model'}</button>
          </div>
        </div>
        <div className="integrity">
          <h2>Ledger integrity</h2>
          <div className="row">
            <button onClick={act('verify', '/ledger/verify', 'GET')} disabled={!!busy}>Verify chain</button>
            <button className="danger" onClick={act('tamper', '/demo/tamper')} disabled={!!busy || !s.decisions}>Tamper with a record</button>
            <button className="ghost" onClick={act('reset', '/demo/reset')} disabled={!!busy}>Reset demo</button>
          </div>
        </div>
        {msg && <p className={`msg ${msg.tone}`} role={msg.tone === 'error' ? 'alert' : 'status'}>{msg.text}</p>}
      </section>

      <AiVsModel v={s.ai_vs_model} />

      <div className="panel charts">
        <ChartCard title="Calibration: does confidence mean what it says?"
          subtitle="Observed accuracy per confidence band (5+ outcomes). Closer to the diagonal is better.">
          <LineChart data={calib} margin={{ top: 8, right: 16, bottom: 16, left: 0 }}>
            <CartesianGrid stroke={C.grid} vertical={false} />
            <XAxis dataKey="band" type="number" domain={[0, 1]} tickFormatter={(v) => pct(v)} {...axis}
              label={{ value: 'Stated confidence', position: 'insideBottom', offset: -8, fill: C.ink2, fontSize: 12 }} />
            <YAxis domain={[0, 1]} tickFormatter={(v) => pct(v)} {...axis} />
            <Tooltip {...tip} formatter={(v, name) => [pct(v, 1), name]} labelFormatter={(v) => `confidence band ≈ ${pct(v)}`} />
            <Legend verticalAlign="top" height={28} formatter={legendText} iconType="plainline" iconSize={22} />
            <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke={C.ref} strokeDasharray="4 4" ifOverflow="extendDomain" />
            <Line isAnimationActive={false} dataKey="raw" name="Raw confidence" stroke={C.s2} strokeDasharray="5 4" strokeWidth={2} dot={{ r: 4 }} connectNulls />
            <Line isAnimationActive={false} dataKey="calibrated" name="Calibrated confidence" stroke={C.s1} strokeWidth={2} dot={{ r: 4 }} connectNulls />
          </LineChart>
        </ChartCard>

        <ChartCard title="Learning curve" subtitle="Rolling prediction accuracy (last 25 outcomes).">
          <LineChart data={s.learning_curve} margin={{ top: 8, right: 16, bottom: 16, left: 0 }}>
            <CartesianGrid stroke={C.grid} vertical={false} />
            <XAxis dataKey="resolved" type="number" {...axis} label={{ value: 'Outcomes observed', position: 'insideBottom', offset: -8, fill: C.ink2, fontSize: 12 }} />
            <YAxis domain={[0, 1]} tickFormatter={(v) => pct(v)} {...axis} />
            <Tooltip {...tip} formatter={(v) => [pct(v, 1), 'Rolling accuracy']} labelFormatter={(v) => `after ${v} outcomes`} />
            <Line isAnimationActive={false} dataKey="accuracy" stroke={C.s1} strokeWidth={2} dot={false} />
          </LineChart>
        </ChartCard>

        <ChartCard title="Source trust over time" subtitle="Every field starts at 80%. Fields caught misreporting lose trust.">
          <LineChart data={historyRows} margin={{ top: 8, right: 16, bottom: 16, left: 0 }}>
            <CartesianGrid stroke={C.grid} vertical={false} />
            <XAxis dataKey="resolved" type="number" {...axis} label={{ value: 'Outcomes observed', position: 'insideBottom', offset: -8, fill: C.ink2, fontSize: 12 }} />
            <YAxis domain={[0, 1]} tickFormatter={(v) => pct(v)} {...axis} />
            <Tooltip {...tip} formatter={(v, name) => [pct(v, 1), name]} labelFormatter={(v) => `after ${v} outcomes`} />
            <Legend verticalAlign="top" height={28} formatter={legendText} iconType="plainline" iconSize={22} />
            {TRACKED.map((k, i) => <Line isAnimationActive={false} key={k} dataKey={k} name={k} stroke={[C.s1, C.s2, C.s3][i]} strokeDasharray={i === 2 ? '6 3' : undefined} strokeWidth={2} dot={false} connectNulls />)}
          </LineChart>
        </ChartCard>

        <ChartCard title="Current trust by source field" subtitle="Lowest first. Amber: below the 80% start. Used to weight evidence in new decisions." height={Math.max(260, s.trust.length * 26)}>
          <BarChart data={s.trust} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 40 }} barCategoryGap={4}>
            <CartesianGrid stroke={C.grid} horizontal={false} />
            <XAxis type="number" domain={[0, 1]} tickFormatter={(v) => pct(v)} {...axis} />
            <YAxis type="category" dataKey="key" width={240} {...axis} />
            <Tooltip {...tip} formatter={(v, _n, p) => [`${pct(v, 1)} (${p.payload.observations} checks)`, 'Trust']} />
            <Bar isAnimationActive={false} dataKey="trust" fill={C.s1} radius={[0, 4, 4, 0]}>
              {/* below the 80% starting trust = this field has been caught misreporting */}
              {s.trust.map((t) => <Cell key={t.key} fill={t.trust < 0.8 ? C.low : C.s1} />)}
              <LabelList dataKey="trust" position="right" formatter={(v) => pct(v)} style={{ fill: C.ink2, fontSize: 11 }} />
            </Bar>
          </BarChart>
        </ChartCard>
      </div>

      <section className="panel">
        <h2>Error attribution: recent wrong predictions</h2>
        <p className="muted small">"Evidence error": with the verified facts the model would have been right. Open a row to see the full audit trail.</p>
        {s.recent_errors.length === 0 ? <p className="muted">No wrong predictions yet.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Decision</th><th>Was</th><th>P(default)</th><th>Actual</th><th>Cause</th><th>Misleading evidence</th></tr></thead>
              <tbody>{s.recent_errors.map((e) => (
                <tr key={e.decision_id} className="clickable" tabIndex={0} onClick={() => onOpen(e.decision_id)}
                  onKeyDown={(ev) => ev.key === 'Enter' && onOpen(e.decision_id)}>
                  <td><code>{e.decision_id}</code></td><td><DecisionBadge value={e.decision} /></td><td>{pct(e.p_default, 1)}</td>
                  <td>{e.actual_default ? 'defaulted' : 'repaid'}</td><td>{e.cause.replace('_', ' ')}</td>
                  <td className="small">{e.misleading.join(', ') || '—'}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
