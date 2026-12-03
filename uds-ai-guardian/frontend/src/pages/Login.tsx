import { useState } from 'react'
import { api, ApiError, setAccess, toast } from '../lib'
import type { Me, TokenOut } from '../types'

function Brand({ sub }: { sub: string }) {
  return (
    <div className="brand">
      <img src="/icon.svg" alt="" />
      <div>
        <b>UDS AI Guardian</b>
        <div className="text-[13px] text-ink-3">{sub}</div>
      </div>
    </div>
  )
}

export default function Login({ onDone }: { onDone: (m: Me) => void }) {
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true); setErr('')
    try {
      const d = await api<TokenOut>('/auth/login', { method: 'POST', body: { email: email.trim(), password: pw } })
      setAccess(d.access_token)
      setPw('')
      onDone(d.user)
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 422 ? '이메일 형식을 확인하세요' : (e as Error).message)
    } finally { setBusy(false) }
  }
  return (
    <div className="login-wrap">
      <Brand sub="중앙 관리 · 우리동네소프트" />
      <form className="card card-pad" onSubmit={submit}>
        <label className="field"><span>이메일</span>
          <input className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="field"><span>비밀번호</span>
          <input className="input" type="password" autoComplete="current-password" required value={pw} onChange={(e) => setPw(e.target.value)} />
        </label>
        {err && <div className="my-2 text-sm text-bad" role="alert">{err}</div>}
        <button className="btn primary block mt-1" disabled={busy || !email || !pw}>{busy ? '확인 중…' : '로그인'}</button>
      </form>
      <p className="mt-4 text-xs text-ink-3">5번 틀리면 15분 동안 잠깁니다. 계정은 대표가 만들어 드립니다.</p>
    </div>
  )
}

export function PasswordForm({ onDone, submitLabel = '비밀번호 바꾸기' }: { onDone: (d: TokenOut) => void; submitLabel?: string }) {
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (next !== again) { setErr('새 비밀번호 두 칸이 다릅니다'); return }
    setBusy(true); setErr('')
    try {
      const d = await api<TokenOut>('/auth/password', { method: 'POST', body: { current_password: cur, new_password: next } })
      setAccess(d.access_token)
      setCur(''); setNext(''); setAgain('')
      toast('비밀번호를 바꿨습니다. 다른 기기는 로그아웃됩니다')
      onDone(d)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit}>
      <label className="field"><span>지금 비밀번호</span>
        <input className="input" type="password" autoComplete="current-password" required value={cur} onChange={(e) => setCur(e.target.value)} /></label>
      <label className="field"><span>새 비밀번호</span>
        <input className="input" type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} /></label>
      <label className="field"><span>새 비밀번호 한 번 더</span>
        <input className="input" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} /></label>
      <p className="text-xs text-ink-3">12자 이상, 영문 대·소문자·숫자·기호 중 3가지 이상</p>
      {err && <div className="my-2 text-sm text-bad" role="alert">{err}</div>}
      <button className="btn primary block mt-2" disabled={busy}>{busy ? '바꾸는 중…' : submitLabel}</button>
    </form>
  )
}

export function ForcePassword({ me, onDone }: { me: Me; onDone: (m: Me) => void }) {
  return (
    <div className="login-wrap">
      <Brand sub={`${me.name} · ${me.email}`} />
      <div className="notice warn mb-3">처음 로그인했습니다. 임시 비밀번호를 내 비밀번호로 바꿔야 계속할 수 있습니다.</div>
      <div className="card card-pad"><PasswordForm onDone={(d) => onDone(d.user)} submitLabel="바꾸고 시작하기" /></div>
    </div>
  )
}
