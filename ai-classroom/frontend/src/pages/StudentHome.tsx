import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { LogOut, Moon, Sun, Wifi, KeyRound, ArrowRight } from 'lucide-react'
import { Alert, Badge, Empty, useLoad } from '../components/ui'
import { useTheme } from '../components/Shell'
import { get, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDateTime, STATUS_LABEL } from '../lib/format'

export function StudentTop() {
  const { me, logout } = useAuth()
  const { toggle } = useTheme()
  const nav = useNavigate()
  const dark = document.documentElement.dataset.theme === 'dark'
  return (
    <div className="row" style={{ padding: '10px 16px', borderBottom: '1px solid var(--border)', background: 'var(--surface)' }}>
      <div className="brand-mark" style={{ width: 24, height: 24 }}>
        <svg width="13" height="13" viewBox="0 0 32 32" fill="none">
          <path d="M7 24l9-16 9 16" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
      <b className="nowrap" style={{ cursor: 'pointer' }} onClick={() => nav('/student')}>
        AI 실습실
      </b>
      <span className="small muted hide-narrow ellipsis">{me?.school?.name}</span>
      <span className="spacer" />
      <span className="small nowrap">
        {me?.name} <span className="muted">{me?.student_number}</span>
      </span>
      <button className="btn btn-ghost btn-icon btn-sm" title="접속 환경 점검" onClick={() => nav('/network-check')}>
        <Wifi size={15} />
      </button>
      <button className="btn btn-ghost btn-icon btn-sm" title="비밀번호 변경" onClick={() => nav('/account')}>
        <KeyRound size={15} />
      </button>
      <button className="btn btn-ghost btn-icon btn-sm" title="화면 모드" onClick={toggle}>
        {dark ? <Sun size={15} /> : <Moon size={15} />}
      </button>
      <button
        className="btn btn-ghost btn-icon btn-sm"
        title="로그아웃"
        onClick={async () => {
          await logout()
          nav('/login')
        }}
      >
        <LogOut size={15} />
      </button>
    </div>
  )
}

export default function StudentHome() {
  const nav = useNavigate()
  const [code, setCode] = useState('')
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)
  const { data } = useLoad(() => get<any[]>('/api/student/sessions'))
  const join = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setInfo('')
    try {
      const r = await post('/api/student/join', { code })
      if (r.status === 'pending') setInfo('선생님의 입장 승인을 기다리는 중입니다. 승인되면 수업 화면이 열립니다.')
      nav(`/student/sessions/${r.session_id}`)
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }
  const active = (data || []).filter((s) => s.status !== 'ended' && s.my_status !== 'invited')
  return (
    <div style={{ minHeight: '100%', display: 'flex', flexDirection: 'column' }}>
      <StudentTop />
      <div className="page" style={{ maxWidth: 640, width: '100%' }}>
        <form className="card card-pad col" style={{ gap: 14, padding: 24 }} onSubmit={join}>
          <h1>수업 참여</h1>
          <p className="muted">선생님이 알려 준 8자리 참여 코드를 입력하세요.</p>
          {err && <Alert kind="danger">{err}</Alert>}
          {info && <Alert kind="info">{info}</Alert>}
          <input
            className="input join-code"
            style={{ height: 56, textAlign: 'center', textTransform: 'uppercase' }}
            placeholder="ABCD2345"
            value={code}
            maxLength={12}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            autoFocus
            aria-label="참여 코드"
          />
          <button className="btn btn-primary btn-lg" disabled={busy || code.replace(/[\s-]/g, '').length < 6}>
            입장 <ArrowRight size={16} />
          </button>
        </form>
        <div className="card">
          <div className="card-head">
            <h3>내 수업</h3>
          </div>
          {active.length ? (
            <table className="table">
              <tbody>
                {active.map((s) => (
                  <tr key={s.id} style={{ cursor: 'pointer' }} onClick={() => nav(`/student/sessions/${s.id}`)}>
                    <td>
                      <b>{s.title}</b>
                      <div className="tiny muted">{s.teacher} 선생님</div>
                    </td>
                    <td>
                      <Badge kind={s.status === 'live' ? 'danger' : 'info'}>{STATUS_LABEL[s.status]}</Badge>
                    </td>
                    <td className="small muted">{s.my_status === 'pending' ? '승인 대기' : s.my_status === 'left' ? '나옴' : fmtDateTime(s.starts_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <Empty>참여 중인 수업이 없습니다.</Empty>
          )}
        </div>
      </div>
    </div>
  )
}
