import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react'

export function Modal({ title, onClose, children, footer, wide, icon }: { title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean; icon?: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          {icon}
          <h2 style={{ flex: 1 }}>{title}</h2>
          <button className="btn btn-ghost btn-icon btn-sm" onClick={onClose} aria-label="닫기">
            <X size={16} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  )
}

export function Alert({ kind = 'info', children }: { kind?: 'info' | 'warning' | 'danger' | 'success'; children: ReactNode }) {
  const Icon = kind === 'success' ? CheckCircle2 : kind === 'danger' ? XCircle : kind === 'warning' ? AlertTriangle : Info
  return (
    <div className={`alert alert-${kind}`}>
      <Icon size={16} />
      <div>{children}</div>
    </div>
  )
}

export function Badge({ kind, children }: { kind?: 'accent' | 'success' | 'warning' | 'danger' | 'info'; children: ReactNode }) {
  return <span className={`badge ${kind ? `badge-${kind}` : ''}`}>{children}</span>
}

export function Stat({ label, value, sub, icon }: { label: ReactNode; value: ReactNode; sub?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="card stat">
      <div className="stat-label">
        {icon}
        {label}
      </div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  )
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: ReactNode }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} className={`tab ${value === t.id ? 'active' : ''}`} onClick={() => onChange(t.id)}>
          {t.label}
        </button>
      ))}
    </div>
  )
}

export function Empty({ icon, children }: { icon?: ReactNode; children: ReactNode }) {
  return (
    <div className="empty">
      {icon}
      <div>{children}</div>
    </div>
  )
}

export function Spinner() {
  return <span className="spinner" aria-label="불러오는 중" />
}

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}

// ── 알림(토스트) ──

interface Toast {
  id: number
  text: string
  error?: boolean
}
const ToastCtx = createContext<(text: string, error?: boolean) => void>(() => {})

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const seq = useRef(0)
  const push = useCallback((text: string, error = false) => {
    const id = ++seq.current
    setItems((x) => [...x, { id, text, error }])
    window.setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), error ? 6000 : 3200)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.error ? 'toast-error' : ''}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export const useToast = () => useContext(ToastCtx)

/** 비동기 데이터 불러오기. reload() 로 다시 부른다. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const fnRef = useRef(fn)
  fnRef.current = fn
  const seq = useRef(0)
  const reload = useCallback(async () => {
    const my = ++seq.current // 겹친 요청은 가장 나중에 보낸 응답만 반영한다(늦게 도착한 옛 응답 무시)
    try {
      const d = await fnRef.current()
      if (my !== seq.current) return
      setData(d)
      setError(null)
    } catch (e: any) {
      if (my !== seq.current) return
      setError(e?.message || '불러오지 못했습니다.')
    } finally {
      if (my === seq.current) setLoading(false)
    }
  }, [])
  useEffect(() => {
    setLoading(true)
    reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return { data, setData, error, loading, reload }
}

/** 버튼 클릭용: 실행 중 표시와 오류 알림 */
export function useAction() {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const run = useCallback(
    async <T,>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> => {
      setBusy(true)
      try {
        const r = await fn()
        if (ok) toast(ok)
        return r
      } catch (e: any) {
        toast(e?.message || '처리하지 못했습니다.', true)
        return undefined
      } finally {
        setBusy(false)
      }
    },
    [toast],
  )
  return { busy, run }
}

export function Bars({ data, label }: { data: { key: string; value: number }[]; label: (v: number) => string }) {
  const max = Math.max(...data.map((d) => d.value)) || 1
  if (!data.length) return <Empty>자료가 없습니다.</Empty>
  return (
    <div>
      <div className="bar-chart">
        {data.map((d) => (
          <div key={d.key} className="bar" style={{ height: `${(d.value / max) * 100}%` }} title={`${d.key}: ${label(d.value)}`} />
        ))}
      </div>
      <div className="row small muted" style={{ justifyContent: 'space-between', marginTop: 4 }}>
        <span>{data[0].key}</span>
        <span>{data[data.length - 1].key}</span>
      </div>
    </div>
  )
}
