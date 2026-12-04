// one icon family: 24px grid, 2px round stroke, drawn in currentColor
const PATHS = {
  check: 'M20 6 9 17l-5-5',
  spark: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z',
  x: 'M18 6 6 18M6 6l12 12',
  flag: 'M4 22V4c2-1.3 4-1.3 6 0s4 1.3 6 0 3-1 4-1v11c-1 0-2 .3-4 1s-4 1.3-6 0-4-1.3-6 0',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  link: 'M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7',
}

export function Icon({ name }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

const ICON = { APPROVE: 'check', REJECT: 'x', REFER: 'flag' }

export function DecisionBadge({ value, size }) {
  return (
    <span className={`badge ${value?.toLowerCase()} ${size ?? ''}`}>
      <Icon name={ICON[value]} />{value}
    </span>
  )
}

export function Kpi({ value, label, tone }) {
  return (
    <div className={`kpi ${tone ?? ''}`}>
      <div className="kpi-value">{value}</div>
      <div className="kpi-label">{label}</div>
    </div>
  )
}

export function Meter({ value, label, warnBelow }) {
  return (
    <div className={`meter ${value < warnBelow ? 'low' : ''}`} role="meter" aria-valuemin={0} aria-valuemax={1} aria-valuenow={value} aria-label={label}>
      <div style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
    </div>
  )
}
