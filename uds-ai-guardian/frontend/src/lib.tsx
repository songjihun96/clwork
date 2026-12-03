import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import type { Level, Me, TokenOut } from './types'

// ─── API ────────────────────────────────────────────────────────────────────
// access token 은 메모리에만 둔다(XSS 로 localStorage 를 훔쳐 가지 못하게). 새로고침하면 refresh 쿠키로 다시 받는다.
let access: string | null = null
export function setAccess(t: string | null) { access = t }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

function csrf(): string {
  const c = document.cookie.split('; ').find((x) => x.startsWith('guardian_csrf='))
  return c ? decodeURIComponent(c.slice('guardian_csrf='.length)) : ''
}

let refreshing: Promise<Me | null> | null = null
export function refreshSession(): Promise<Me | null> {
  refreshing ??= (async () => {
    try {
      const r = await fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf() } })
      if (!r.ok) { setAccess(null); return null }
      const d = (await r.json()) as TokenOut
      setAccess(d.access_token)
      return d.user
    } catch { return null } finally { setTimeout(() => { refreshing = null }, 0) }
  })()
  return refreshing
}

export async function api<T = unknown>(path: string, opt: { method?: string; body?: unknown } = {}): Promise<T> {
  const { method = 'GET', body } = opt
  const go = () => fetch('/api' + path, {
    method, credentials: 'same-origin',
    headers: {
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(access ? { Authorization: `Bearer ${access}` } : {}),
      ...(path.startsWith('/auth/') ? { 'X-CSRF-Token': csrf() } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let res = await go()
  if (res.status === 401 && access && !path.startsWith('/auth/')) {
    if (await refreshSession()) res = await go()
  }
  if (res.status === 204) return undefined as T
  let data: unknown = null
  try { data = await res.json() } catch { data = null }
  if (!res.ok) {
    const d = (data as { detail?: unknown } | null)?.detail
    const msg = typeof d === 'string' ? d : `오류 ${res.status}`
    if (res.status === 401 && !path.startsWith('/auth/login')) window.dispatchEvent(new CustomEvent('g-logout'))
    throw new ApiError(res.status, msg)
  }
  return data as T
}

export function useData<T>(path: string | null, every = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const alive = useRef(true)
  const load = useCallback(async () => {
    if (!path) return
    try {
      const d = await api<T>(path)
      if (alive.current) { setData(d); setError('') }
    } catch (e) { if (alive.current) setError((e as Error).message) }
  }, [path])
  useEffect(() => {
    alive.current = true
    setData(null)
    load()
    const t = every ? setInterval(() => document.visibilityState === 'visible' && load(), every * 1000) : undefined
    return () => { alive.current = false; clearInterval(t) }
  }, [load, every])
  return { data, error, reload: load, setData }
}

// ─── 주소 이동(운영실과 같은 작은 라우터) ─────────────────────────────────────
export function navigate(to: string, { replace = false } = {}) {
  if (to === location.pathname + location.search) return
  if (replace) history.replaceState({}, '', to); else history.pushState({}, '', to)
  window.dispatchEvent(new Event('g-nav'))
  window.scrollTo(0, 0)
}
export function useRoute() {
  const [path, setPath] = useState(location.pathname + location.search)
  useEffect(() => {
    const on = () => setPath(location.pathname + location.search)
    window.addEventListener('popstate', on)
    window.addEventListener('g-nav', on)
    return () => { window.removeEventListener('popstate', on); window.removeEventListener('g-nav', on) }
  }, [])
  return path
}
export function Link({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  return <a href={to} className={className} onClick={(e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return
    e.preventDefault(); navigate(to)
  }}>{children}</a>
}
export function back(fallback = '/') {
  if (history.length > 1 && history.state !== null) history.back(); else navigate(fallback)
}

// ─── 시간·숫자 ──────────────────────────────────────────────────────────────
const KST = 'Asia/Seoul'
export function when(s?: string | null, year = false) {
  if (!s) return '-'
  const d = new Date(s)
  if (isNaN(+d)) return '-'
  return d.toLocaleString('ko-KR', { timeZone: KST, ...(year ? { year: 'numeric' } : {}), month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
}
export function ago(s?: string | null) {
  if (!s) return '-'
  const sec = Math.round((Date.now() - new Date(s).getTime()) / 1000)
  if (sec < 45) return '방금'
  if (sec < 3600) return `${Math.round(sec / 60)}분 전`
  if (sec < 86400) return `${Math.round(sec / 3600)}시간 전`
  if (sec < 86400 * 7) return `${Math.round(sec / 86400)}일 전`
  return when(s)
}
export const n = (v: number | null | undefined) => (v === null || v === undefined ? '-' : Number(v).toLocaleString('ko-KR'))

// ─── 작은 부품 ──────────────────────────────────────────────────────────────
export function Icon({ name, className }: { name: string; className?: string }) {
  const p = { fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, viewBox: '0 0 24 24', className, 'aria-hidden': true }
  switch (name) {
    case 'check': return <svg {...p}><circle cx="12" cy="12" r="9" /><path d="m8 12.5 2.5 2.5L16 9.5" /></svg>
    case 'alert': return <svg {...p}><path d="M12 3 2.5 20h19L12 3Z" /><path d="M12 10v4.5M12 17.5v.01" /></svg>
    case 'x': return <svg {...p}><circle cx="12" cy="12" r="9" /><path d="m9 9 6 6M15 9l-6 6" /></svg>
    case 'dash': return <svg {...p}><circle cx="12" cy="12" r="9" /><path d="M8 12h8" /></svg>
    case 'clock': return <svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>
    case 'home': return <svg {...p}><path d="M3 11 12 4l9 7" /><path d="M5 10v10h14V10" /></svg>
    case 'bug': return <svg {...p}><path d="M8 8h8v7a4 4 0 0 1-8 0V8Z" /><path d="M9 8a3 3 0 0 1 6 0M4 12h4M16 12h4M5 18l3-2M19 18l-3-2M5 7l3 2M19 7l-3 2" /></svg>
    case 'server': return <svg {...p}><rect x="3" y="4" width="18" height="7" rx="2" /><rect x="3" y="13" width="18" height="7" rx="2" /><path d="M7 7.5h.01M7 16.5h.01" /></svg>
    case 'users': return <svg {...p}><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20a6.5 6.5 0 0 1 13 0" /><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.2a6.5 6.5 0 0 1 3.5 5.8" /></svg>
    case 'gear': return <svg {...p}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z" /></svg>
    default: return null
  }
}

const LEVEL: Record<Level, { label: string; icon: string }> = {
  ok: { label: '정상', icon: 'check' }, warn: { label: '주의', icon: 'alert' }, down: { label: '멈춤', icon: 'x' },
  unknown: { label: '확인 전', icon: 'dash' }, info: { label: '준비 중', icon: 'clock' },
}
export function Status({ level, text }: { level: Level; text?: string }) {
  const L = LEVEL[level]
  return <span className={`status ${level}`}><Icon name={L.icon} />{text ?? L.label}</span>
}
export function Switch({ on, onChange, disabled, label }: { on: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} className={`switch ${on ? 'on' : ''}`} disabled={disabled} onClick={() => onChange(!on)} />
}
export function Top({ title, sub, backTo, right }: { title: string; sub?: string; backTo?: string; right?: ReactNode }) {
  return (
    <div className="topbar">
      {backTo !== undefined && <button className="back" aria-label="뒤로" onClick={() => back(backTo)}>‹</button>}
      <div className="min-w-0 flex-1">
        <h1 className="truncate">{title}</h1>
        {sub && <div className="text-xs text-ink-3">{sub}</div>}
      </div>
      {right}
    </div>
  )
}
export function Soon({ title, desc, phase }: { title: string; desc: string; phase: string }) {
  return (
    <div className="list-row soon" aria-disabled="true">
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{title}</div>
        <div className="text-[13px] text-ink-3">{desc}</div>
      </div>
      <Status level="info" text={`준비 중 · ${phase}`} />
    </div>
  )
}

let toastTimer: ReturnType<typeof setTimeout> | undefined
export function toast(msg: string) {
  window.dispatchEvent(new CustomEvent('g-toast', { detail: msg }))
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => window.dispatchEvent(new CustomEvent('g-toast', { detail: '' })), 2800)
}
export function Toaster() {
  const [msg, setMsg] = useState('')
  useEffect(() => {
    const on = (e: Event) => setMsg((e as CustomEvent<string>).detail)
    window.addEventListener('g-toast', on)
    return () => window.removeEventListener('g-toast', on)
  }, [])
  return msg ? <div className="toast" role="status">{msg}</div> : null
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  const last = Math.max(1, Math.ceil(total / size))
  if (last <= 1) return null
  return (
    <div className="mt-3 flex items-center justify-center gap-3 text-sm text-ink-2">
      <button className="btn sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>이전</button>
      <span className="tabular-nums">{page} / {last}</span>
      <button className="btn sm" disabled={page >= last} onClick={() => onPage(page + 1)}>다음</button>
    </div>
  )
}

/** 막대 하나짜리 시계열(운영실 BarChart 를 옮김). 막대를 누르면 위에 값이 나온다. */
export function BarChart({ labels, values, name, unit = '', height = 110, fmt = (s: string) => s }: {
  labels: string[]; values: number[]; name: string; unit?: string; height?: number; fmt?: (s: string) => string
}) {
  const [sel, setSel] = useState<number | null>(null)
  const W = 320, H = height, padB = 18, padT = 8
  const max = Math.max(1, ...values)
  const nice = niceMax(max)
  const bw = W / Math.max(1, values.length)
  const barW = Math.max(3, bw - 4)
  const y = (v: number) => padT + (H - padB - padT) * (1 - v / nice)
  const i = sel ?? values.length - 1
  const pick = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    setSel(Math.max(0, Math.min(values.length - 1, Math.floor(((e.clientX - r.left) / r.width) * W / bw))))
  }
  return (
    <div>
      <div className="min-h-[18px] text-[12.5px] text-ink-2">{fmt(labels[i] ?? '')} {name} <b className="tabular-nums text-ink">{n(values[i])}{unit}</b></div>
      <svg viewBox={`0 0 ${W} ${H}`} height={H} className="block w-full overflow-visible" onPointerDown={pick}
        onPointerMove={(e) => (e.buttons || e.pointerType === 'mouse') && pick(e)} onPointerLeave={() => setSel(null)} role="img" aria-label={`${name} 막대 그래프`}>
        <line x1="0" x2={W} y1={y(nice)} y2={y(nice)} stroke="var(--grid)" />
        <line x1="0" x2={W} y1={y(nice / 2)} y2={y(nice / 2)} stroke="var(--grid)" />
        <text x={W} y={y(nice) - 2} textAnchor="end" fontSize="10" fill="var(--text-3)">{n(nice)}</text>
        {values.map((v, k) => {
          const h = Math.max(v > 0 ? 2 : 0, H - padB - y(v))
          return <rect key={k} x={k * bw + (bw - barW) / 2} y={H - padB - h} width={barW} height={h} rx={Math.min(3, barW / 2)}
            fill="var(--series-1)" opacity={sel === null || sel === k ? 1 : 0.45} />
        })}
        <line x1="0" x2={W} y1={H - padB} y2={H - padB} stroke="var(--axis)" />
        <text x="0" y={H - 4} fontSize="10" fill="var(--text-3)">{fmt(labels[0] ?? '')}</text>
        <text x={W} y={H - 4} fontSize="10" fill="var(--text-3)" textAnchor="end">{fmt(labels[labels.length - 1] ?? '')}</text>
      </svg>
    </div>
  )
}
function niceMax(v: number) {
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p
  return 10 * p
}

export const SEV_NAME: Record<string, string> = { critical: '치명', high: '높음', medium: '보통', low: '낮음', info: '정보' }
export const SEVS = ['critical', 'high', 'medium', 'low', 'info'] as const
export const sevLevel = (s: string): Level => (s === 'critical' || s === 'high' ? 'down' : s === 'medium' ? 'warn' : s === 'low' ? 'unknown' : 'info')
export const SOURCE_NAME: Record<string, string> = { backend: '서버', frontend: '화면', ops_room: '운영실', monitor: '감시' }
export const KIND_NAME: Record<string, string> = {
  exception: '처리 안 된 예외', http_error: 'HTTP 5xx', api_failure: 'API 요청 실패', js_error: '스크립트 오류',
  unhandled_rejection: 'Promise 오류', render_error: '렌더링 오류', page_load_failure: '화면 파일 로딩 실패',
  render_blank: '빈 화면', db_error: 'DB 연결 실패', db_slow: 'DB 지연', external_api: '외부 API 실패',
  timeout: '처리 시간 초과', background_job: '백그라운드 작업', log_error: '오류 로그', message: '알림',
  service_down: '서비스 멈춤', startup_failure: '시작 실패' }
export const STATE: Record<string, { level: Level; label: string }> = {
  ok: { level: 'ok', label: '정상' }, degraded: { level: 'warn', label: '주의' }, down: { level: 'down', label: '장애' },
  unknown: { level: 'unknown', label: '보고 없음' } }
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? '-' : `${Math.round(v)}%`)
export const STATUS_NAME: Record<string, string> = { open: '열림', resolved: '해결', muted: '무시' }
export const SVC_STATUS: Record<string, string> = { active: '운영 중', paused: '일시 중지', archived: '보관' }
export const SENSITIVITY: Record<string, string> = { low: '낮음', medium: '중간', high: '높음', very_high: '매우 높음' }
export const ENV_NAME: Record<string, string> = { production: '운영', staging: '스테이징', development: '개발' }
