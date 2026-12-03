import { useState } from 'react'
import { Navigate, useNavigate, Link } from 'react-router-dom'
import { LogIn, Wifi } from 'lucide-react'
import { post } from '../lib/api'
import { homePath, useAuth, type Me } from '../lib/auth'
import { Alert } from '../components/ui'

export default function Login() {
  const { me, setMe } = useAuth()
  const nav = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (me) return <Navigate to={me.must_change_password ? '/account?first=1' : homePath(me.role)} replace />

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const m = await post<Me>('/api/auth/login', { username: username.trim(), password })
      setMe(m)
      nav(m.must_change_password ? '/account?first=1' : homePath(m.role), { replace: true })
    } catch (err: any) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <div className="row" style={{ gap: 10 }}>
          <div className="brand-mark" style={{ width: 34, height: 34, borderRadius: 9 }}>
            <svg width="18" height="18" viewBox="0 0 32 32" fill="none">
              <path d="M7 24l9-16 9 16" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          <div>
            <h1>AI 수업 관제</h1>
            <p className="muted small">학교에서 받은 아이디로 로그인하세요.</p>
          </div>
        </div>
        {error && <Alert kind="danger">{error}</Alert>}
        <label className="field">
          <span>아이디</span>
          <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus required />
        </label>
        <label className="field">
          <span>비밀번호</span>
          <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <button className="btn btn-primary btn-lg" disabled={busy}>
          <LogIn size={16} /> {busy ? '로그인 중…' : '로그인'}
        </button>
        <Link to="/network-check" className="small row" style={{ justifyContent: 'center' }}>
          <Wifi size={14} /> 컴퓨터실 접속 환경 점검
        </Link>
      </form>
    </div>
  )
}
