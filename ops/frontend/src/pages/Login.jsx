import { useEffect, useState } from 'react'
import { api } from '../lib.jsx'

function fmtPhone(v) {
  const d = v.replace(/\D/g, '').slice(0, 11)
  if (d.length < 4) return d
  if (d.length < 8) return `${d.slice(0, 3)}-${d.slice(3)}`
  return `${d.slice(0, 3)}-${d.slice(3, d.length - 4)}-${d.slice(-4)}`
}

function Brand({ sub }) {
  return (
    <div className="brand">
      <img src="/icon-192.png" alt="" />
      <div>
        <b>운영실</b>
        <div className="muted small">{sub || '우리동네소프트 플랫폼 관제'}</div>
      </div>
    </div>
  )
}

function CodeStep({ phone, onSubmit, onResend, busy, err }) {
  const [code, setCode] = useState('')
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSubmit(code) }}>
      <p className="small muted">{phone} 로 보낸 인증번호 6자리를 넣어 주세요. (5분 안에)</p>
      <label className="field">
        <span>인증번호</span>
        <input className="input code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus
          value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
      </label>
      {err && <div className="err">{err}</div>}
      <button className="btn primary block" disabled={busy || code.length !== 6}>확인</button>
      <button type="button" className="btn block" style={{ marginTop: 8, border: 0, background: 'none' }} onClick={onResend} disabled={busy}>
        번호 다시 입력·다시 받기
      </button>
    </form>
  )
}

export default function Login({ onDone }) {
  const [phone, setPhone] = useState('')
  const [step, setStep] = useState('phone')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')

  const send = async (e) => {
    e && e.preventDefault()
    setBusy(true); setErr('')
    try {
      const r = await api('/auth/code', { method: 'POST', body: { phone } })
      setMsg(r.message); setStep('code')
    } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }
  const verify = async (code) => {
    setBusy(true); setErr('')
    try {
      const r = await api('/auth/verify', { method: 'POST', body: { phone, code } })
      onDone(r.me)
    } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }

  return (
    <div className="login-wrap">
      <Brand />
      {step === 'phone' ? (
        <form onSubmit={send}>
          <label className="field">
            <span>등록한 휴대폰 번호</span>
            <input className="input" type="tel" inputMode="numeric" autoComplete="tel" placeholder="010-0000-0000" autoFocus
              value={phone} onChange={(e) => setPhone(fmtPhone(e.target.value))} />
          </label>
          {err && <div className="err">{err}</div>}
          <button className="btn primary block" disabled={busy || phone.replace(/\D/g, '').length < 10}>인증번호 받기</button>
          <p className="tiny muted" style={{ marginTop: 16 }}>
            처음이면 대표 관리자에게 초대 링크를 받아 번호를 등록하세요. 한 번 로그인하면 90일 동안 유지됩니다.
          </p>
        </form>
      ) : (
        <>
          {msg && <div className="notice small" style={{ marginBottom: 8 }}>{msg}</div>}
          <CodeStep phone={phone} onSubmit={verify} onResend={() => { setStep('phone'); setErr('') }} busy={busy} err={err} />
        </>
      )}
    </div>
  )
}

export function Join({ token, onDone }) {
  const [info, setInfo] = useState(null)
  const [bad, setBad] = useState('')
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [step, setStep] = useState('phone')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    api(`/join/${token}`).then((d) => { setInfo(d); setName(d.name) }).catch((e) => setBad(e.message))
  }, [token])

  const send = async (e) => {
    e.preventDefault()
    setBusy(true); setErr('')
    try {
      await api(`/join/${token}/code`, { method: 'POST', body: { phone } })
      setStep('code')
    } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }
  const verify = async (code) => {
    setBusy(true); setErr('')
    try {
      const r = await api(`/join/${token}/verify`, { method: 'POST', body: { phone, code, name } })
      onDone(r.me)
    } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }

  if (bad) {
    return <div className="login-wrap"><Brand /><div className="notice bad">{bad}</div>
      <a className="btn block" style={{ marginTop: 16 }} href="/">로그인 화면으로</a></div>
  }
  if (!info) return <div className="login-wrap"><div className="muted">확인 중…</div></div>
  return (
    <div className="login-wrap">
      <Brand sub="번호 등록" />
      <div className="notice small" style={{ marginBottom: 6 }}>
        <b>{info.name}</b>님을 운영실{info.role === 'owner' ? ' 대표 관리자' : ''}로 초대했습니다.
        이 번호로 로그인 인증번호와 중요한 알림 문자가 갑니다.
      </div>
      {step === 'phone' ? (
        <form onSubmit={send}>
          <label className="field"><span>이름</span>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={40} />
          </label>
          <label className="field"><span>휴대폰 번호</span>
            <input className="input" type="tel" inputMode="numeric" autoComplete="tel" placeholder="010-0000-0000"
              value={phone} onChange={(e) => setPhone(fmtPhone(e.target.value))} />
          </label>
          {err && <div className="err">{err}</div>}
          <button className="btn primary block" disabled={busy || !name.trim() || phone.replace(/\D/g, '').length < 10}>인증번호 받기</button>
        </form>
      ) : (
        <CodeStep phone={phone} onSubmit={verify} onResend={() => { setStep('phone'); setErr('') }} busy={busy} err={err} />
      )}
    </div>
  )
}
