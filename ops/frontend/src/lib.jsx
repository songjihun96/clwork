import { useCallback, useEffect, useRef, useState } from 'react'

// ─── API ────────────────────────────────────────────────────────────────────
export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status }
}

export async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch('/api' + path, {
    method,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'x-ops': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let data = null
  try { data = await res.json() } catch (_) { data = null }
  if (!res.ok) {
    const msg = (data && (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail))) || `오류 ${res.status}`
    if (res.status === 401) window.dispatchEvent(new CustomEvent('ops-logout'))
    throw new ApiError(res.status, msg)
  }
  return data
}

/** 데이터 불러오기 + 주기적 새로고침(화면이 보일 때만) */
export function useData(path, { every = 0 } = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const alive = useRef(true)
  const load = useCallback(async () => {
    if (!path) return
    try {
      const d = await api(path)
      if (alive.current) { setData(d); setError('') }
    } catch (e) {
      if (alive.current) setError(e.message)
    }
  }, [path])
  useEffect(() => {
    alive.current = true
    setData(null)
    load()
    let t
    if (every) {
      t = setInterval(() => { if (document.visibilityState === 'visible') load() }, every * 1000)
    }
    const onVis = () => { if (document.visibilityState === 'visible') load() }
    document.addEventListener('visibilitychange', onVis)
    return () => { alive.current = false; clearInterval(t); document.removeEventListener('visibilitychange', onVis) }
  }, [load, every])
  return { data, error, reload: load, setData }
}

// ─── 주소 이동 ───────────────────────────────────────────────────────────────
export function navigate(to, { replace = false } = {}) {
  if (to === location.pathname + location.search) return
  if (replace) history.replaceState({}, '', to)
  else history.pushState({}, '', to)
  window.dispatchEvent(new Event('ops-nav'))
  window.scrollTo(0, 0)
}

export function useRoute() {
  const [path, setPath] = useState(location.pathname + location.search)
  useEffect(() => {
    const on = () => setPath(location.pathname + location.search)
    window.addEventListener('popstate', on)
    window.addEventListener('ops-nav', on)
    return () => { window.removeEventListener('popstate', on); window.removeEventListener('ops-nav', on) }
  }, [])
  return path
}

export function Link({ to, children, className, style, onClick }) {
  return (
    <a href={to} className={className} style={style} onClick={(e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return
      e.preventDefault()
      onClick && onClick()
      navigate(to)
    }}>{children}</a>
  )
}

export function back(fallback = '/') {
  if (history.length > 1 && document.referrer !== undefined && history.state !== null) history.back()
  else navigate(fallback)
}

// ─── 시간·숫자 ──────────────────────────────────────────────────────────────
const KST = 'Asia/Seoul'

export function parse(s) {
  if (!s) return null
  const d = new Date(s)
  return isNaN(d) ? null : d
}

export function ago(s) {
  const d = parse(s)
  if (!d) return '-'
  const sec = Math.round((Date.now() - d.getTime()) / 1000)
  if (sec < 45) return '방금'
  if (sec < 3600) return `${Math.round(sec / 60)}분 전`
  if (sec < 86400) return `${Math.round(sec / 3600)}시간 전`
  if (sec < 86400 * 7) return `${Math.round(sec / 86400)}일 전`
  return when(s)
}

export function when(s, withYear = false) {
  const d = parse(s)
  if (!d) return '-'
  const o = { timeZone: KST, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }
  if (withYear) o.year = 'numeric'
  return d.toLocaleString('ko-KR', o)
}

export function hm(s) {
  const d = parse(s)
  return d ? d.toLocaleTimeString('ko-KR', { timeZone: KST, hour: '2-digit', minute: '2-digit', hour12: false }) : ''
}

export function n(v) {
  if (v === null || v === undefined || v === '') return '-'
  return Number(v).toLocaleString('ko-KR')
}

export function md(day) {
  const [, m, d] = (day || '').split('-')
  return m ? `${Number(m)}/${Number(d)}` : day
}

// ─── 작은 부품 ──────────────────────────────────────────────────────────────
export const LEVEL = {
  ok: { label: '정상', icon: 'check' },
  warn: { label: '주의', icon: 'alert' },
  down: { label: '멈춤', icon: 'x' },
  unknown: { label: '확인 전', icon: 'dash' },
}

export function Icon({ name, ...p }) {
  const s = { fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round', viewBox: '0 0 24 24', ...p }
  switch (name) {
    case 'check': return <svg {...s}><circle cx="12" cy="12" r="9" /><path d="m8 12.5 2.5 2.5L16 9.5" /></svg>
    case 'alert': return <svg {...s}><path d="M12 3 2.5 20h19L12 3Z" /><path d="M12 10v4.5M12 17.5v.01" /></svg>
    case 'x': return <svg {...s}><circle cx="12" cy="12" r="9" /><path d="m9 9 6 6M15 9l-6 6" /></svg>
    case 'dash': return <svg {...s}><circle cx="12" cy="12" r="9" /><path d="M8 12h8" /></svg>
    case 'home': return <svg {...s}><path d="M3 11 12 4l9 7" /><path d="M5 10v10h14V10" /></svg>
    case 'bug': return <svg {...s}><path d="M8 8h8v7a4 4 0 0 1-8 0V8Z" /><path d="M9 8a3 3 0 0 1 6 0M4 12h4M16 12h4M5 18l3-2M19 18l-3-2M5 7l3 2M19 7l-3 2" /></svg>
    case 'inbox': return <svg {...s}><path d="M4 13h4l2 3h4l2-3h4" /><path d="M5 5h14l1 8v6H4v-6l1-8Z" /></svg>
    case 'list': return <svg {...s}><path d="M9 6h11M9 12h11M9 18h11" /><path d="m3.5 6 1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2" /></svg>
    case 'gear': return <svg {...s}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z" /></svg>
    case 'star': return <svg {...s}><path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9L12 3Z" /></svg>
    case 'server': return <svg {...s}><rect x="3" y="4" width="18" height="7" rx="2" /><rect x="3" y="13" width="18" height="7" rx="2" /><path d="M7 7.5h.01M7 16.5h.01" /></svg>
    case 'users': return <svg {...s}><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20a6.5 6.5 0 0 1 13 0" /><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.2a6.5 6.5 0 0 1 3.5 5.8" /></svg>
    case 'chart': return <svg {...s}><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></svg>
    case 'ext': return <svg {...s}><path d="M14 4h6v6M20 4l-9 9M18 14v5H5V6h5" /></svg>
    default: return null
  }
}

export function Status({ level, text }) {
  const L = LEVEL[level] || LEVEL.unknown
  return <span className={`status ${level || 'unknown'}`}><Icon name={L.icon} />{text || L.label}</span>
}

export function Switch({ on, onChange, disabled, label }) {
  return <button type="button" role="switch" aria-checked={!!on} aria-label={label} className={`switch ${on ? 'on' : ''}`}
    disabled={disabled} onClick={() => onChange(!on)} />
}

export function Top({ title, sub, backTo, right }) {
  return (
    <div className="topbar">
      {backTo !== undefined && <button className="back" aria-label="뒤로" onClick={() => back(backTo)}>‹</button>}
      <div className="grow">
        <h1 className="ellipsis">{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {right}
    </div>
  )
}

let toastTimer
export function toast(msg) {
  window.dispatchEvent(new CustomEvent('ops-toast', { detail: msg }))
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => window.dispatchEvent(new CustomEvent('ops-toast', { detail: '' })), 2600)
}

export function Toaster() {
  const [msg, setMsg] = useState('')
  useEffect(() => {
    const on = (e) => setMsg(e.detail)
    window.addEventListener('ops-toast', on)
    return () => window.removeEventListener('ops-toast', on)
  }, [])
  return msg ? <div className="toast" role="status">{msg}</div> : null
}

export const CATEGORY_NAME = {
  down: '멈춤', errors: '오류 급증', infra: '디스크·인증서·백업', request: '문의·신청', error_new: '새 오류',
  resource: 'CPU·메모리', mail: '메일', signup: '가입', school_qna: '학교 몫 문의', daily: '아침 요약', test: '시험',
}

// ─── 차트 ───────────────────────────────────────────────────────────────────
/** 막대 하나짜리 시계열. 막대를 누르면 위에 값이 나온다. */
export function BarChart({ labels, values, unit = '', height = 120, color = 'var(--series-1)', name = '', fmt = md }) {
  const [sel, setSel] = useState(null)
  const W = 320, H = height, padB = 18, padT = 8
  const vals = values.map((v) => (v === null || v === undefined ? null : Number(v)))
  const max = Math.max(1, ...vals.filter((v) => v !== null))
  const nice = niceMax(max)
  const bw = W / vals.length
  const barW = Math.max(3, bw - 4)
  const y = (v) => padT + (H - padB - padT) * (1 - v / nice)
  const i = sel ?? vals.length - 1
  const pick = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    const x = ((e.clientX - r.left) / r.width) * W
    setSel(Math.max(0, Math.min(vals.length - 1, Math.floor(x / bw))))
  }
  return (
    <div className="chart">
      <div className="readout">
        <span>{fmt(labels[i])} {name} <b>{vals[i] === null ? '기록 없음' : `${n(vals[i])}${unit}`}</b></span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} height={H} onPointerDown={pick} onPointerMove={(e) => e.buttons || e.pointerType === 'mouse' ? pick(e) : null}
        onPointerLeave={() => setSel(null)} role="img" aria-label={`${name} 막대 그래프`}>
        <line x1="0" x2={W} y1={y(nice)} y2={y(nice)} stroke="var(--grid)" strokeWidth="1" />
        <line x1="0" x2={W} y1={y(nice / 2)} y2={y(nice / 2)} stroke="var(--grid)" strokeWidth="1" />
        <text x={W} y={y(nice) - 2} textAnchor="end" fontSize="10" fill="var(--text-3)">{n(nice)}</text>
        {vals.map((v, k) => {
          if (v === null) return null
          const h = Math.max(v > 0 ? 2 : 0, H - padB - y(v))
          const x = k * bw + (bw - barW) / 2
          const r = Math.min(4, barW / 2, h)
          return <path key={k} d={roundTop(x, H - padB - h, barW, h, r)} fill={color} opacity={sel === null || sel === k ? 1 : 0.45} />
        })}
        <line x1="0" x2={W} y1={H - padB} y2={H - padB} stroke="var(--axis)" strokeWidth="1" />
        <text x="0" y={H - 4} fontSize="10" fill="var(--text-3)">{fmt(labels[0])}</text>
        <text x={W} y={H - 4} fontSize="10" fill="var(--text-3)" textAnchor="end">{fmt(labels[labels.length - 1])}</text>
      </svg>
    </div>
  )
}

function roundTop(x, y, w, h, r) {
  if (h <= 0) return ''
  return `M${x},${y + h} L${x},${y + r} Q${x},${y} ${x + r},${y} L${x + w - r},${y} Q${x + w},${y} ${x + w},${y + r} L${x + w},${y + h} Z`
}

function niceMax(v) {
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p
  return 10 * p
}

/** 0~100% 선 그래프(서버 CPU·메모리). 손가락을 대면 그 시각 값이 나온다. */
export function PctLines({ times, series, height = 130 }) {
  const [sel, setSel] = useState(null)
  const W = 320, H = height, padB = 18, padT = 6
  const N = times.length
  if (!N) return <div className="muted small">아직 기록이 없습니다</div>
  const x = (k) => (N === 1 ? W : (k / (N - 1)) * W)
  const y = (v) => padT + (H - padB - padT) * (1 - Math.min(100, Math.max(0, v)) / 100)
  const i = sel ?? N - 1
  const pick = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    setSel(Math.max(0, Math.min(N - 1, Math.round(((e.clientX - r.left) / r.width) * (N - 1)))))
  }
  return (
    <div className="chart">
      <div className="readout">
        <span>{hm(times[i])}</span>
        {series.map((s) => <span key={s.name}><i style={{ display: 'inline-block', width: 10, height: 3, borderRadius: 2, background: s.color, verticalAlign: 'middle', marginRight: 4 }} />{s.name} <b>{s.values[i] === null || s.values[i] === undefined ? '-' : `${Math.round(s.values[i])}%`}</b></span>)}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} height={H} onPointerDown={pick} onPointerMove={(e) => e.buttons || e.pointerType === 'mouse' ? pick(e) : null}
        onPointerLeave={() => setSel(null)} role="img" aria-label="CPU·메모리 24시간">
        {[0, 50, 100].map((g) => <line key={g} x1="0" x2={W} y1={y(g)} y2={y(g)} stroke={g === 0 ? 'var(--axis)' : 'var(--grid)'} strokeWidth="1" />)}
        <text x={W} y={y(100) + 10} textAnchor="end" fontSize="10" fill="var(--text-3)">100%</text>
        <text x={W} y={y(50) - 2} textAnchor="end" fontSize="10" fill="var(--text-3)">50%</text>
        {series.map((s) => (
          <polyline key={s.name} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"
            points={s.values.map((v, k) => (v === null || v === undefined ? null : `${x(k)},${y(v)}`)).filter(Boolean).join(' ')} />
        ))}
        {sel !== null && <line x1={x(i)} x2={x(i)} y1={padT} y2={H - padB} stroke="var(--text-3)" strokeWidth="1" strokeDasharray="3 3" />}
        {series.map((s) => (s.values[i] === null || s.values[i] === undefined ? null :
          <circle key={s.name} cx={x(i)} cy={y(s.values[i])} r="4" fill={s.color} stroke="var(--surface)" strokeWidth="2" />))}
        <text x="0" y={H - 4} fontSize="10" fill="var(--text-3)">{hm(times[0])}</text>
        <text x={W} y={H - 4} fontSize="10" fill="var(--text-3)" textAnchor="end">{hm(times[N - 1])}</text>
      </svg>
      <div className="legend">{series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
    </div>
  )
}
