import { useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { post } from '../lib/api'
import { homePath, useAuth } from '../lib/auth'
import { Alert } from '../components/ui'

export default function Account() {
  const { me, refresh, loading } = useAuth()
  const [params] = useSearchParams()
  const nav = useNavigate()
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [next2, setNext2] = useState('')
  const [msg, setMsg] = useState<{ kind: 'danger' | 'success'; text: string } | null>(null)
  if (loading) return null
  if (!me) return <Navigate to="/login" replace />
  const first = params.get('first') === '1' || me.must_change_password

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (next !== next2) return setMsg({ kind: 'danger', text: '새 비밀번호가 서로 다릅니다.' })
    try {
      await post('/api/auth/change-password', { current_password: cur, new_password: next })
      await refresh()
      setMsg({ kind: 'success', text: '비밀번호를 바꿨습니다. 다른 기기의 로그인은 끊겼습니다.' })
      if (first) nav(homePath(me.role), { replace: true })
    } catch (err: any) {
      setMsg({ kind: 'danger', text: err.message })
    }
  }
  return (
    <div className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <h1>비밀번호 변경</h1>
        {first && <Alert kind="warning">처음 로그인했거나 비밀번호가 초기화되었습니다. 새 비밀번호를 정해 주세요.</Alert>}
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        <label className="field">
          <span>현재(임시) 비밀번호</span>
          <input className="input" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required />
        </label>
        <label className="field">
          <span>새 비밀번호</span>
          <input className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={8} />
          <small>8자 이상, 숫자와 문자를 섞어 주세요.</small>
        </label>
        <label className="field">
          <span>새 비밀번호 확인</span>
          <input className="input" type="password" autoComplete="new-password" value={next2} onChange={(e) => setNext2(e.target.value)} required />
        </label>
        <button className="btn btn-primary btn-lg">바꾸기</button>
        {!first && (
          <button type="button" className="btn btn-ghost" onClick={() => nav(homePath(me.role))}>
            돌아가기
          </button>
        )}
      </form>
    </div>
  )
}
