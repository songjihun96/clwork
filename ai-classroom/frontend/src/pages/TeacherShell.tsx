import { useEffect, useState, type ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { BarChart3, LayoutList, LayoutTemplate, Plus } from 'lucide-react'
import { Shell } from '../components/Shell'
import { get } from '../lib/api'

export function TeacherShell({ children }: { children: ReactNode }) {
  const [sessions, setSessions] = useState<any[]>([])
  useEffect(() => {
    let alive = true
    const load = () =>
      get<any[]>('/api/teacher/sessions')
        .then((s) => alive && setSessions(s))
        .catch(() => {})
    load()
    const t = window.setInterval(load, 30000)
    window.addEventListener('sessions:changed', load)
    return () => {
      alive = false
      window.clearInterval(t)
      window.removeEventListener('sessions:changed', load)
    }
  }, [])
  const live = sessions.filter((s) => s.status === 'live')
  const scheduled = sessions.filter((s) => s.status === 'scheduled').slice(0, 6)
  const ended = sessions.filter((s) => s.status === 'ended').slice(0, 5)
  const link = (s: any) => (
    <NavLink key={s.id} to={s.status === 'ended' ? `/teacher/sessions/${s.id}/result` : `/teacher/sessions/${s.id}`} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
      <span className={`dot ${s.status === 'live' ? 'dot-live' : s.status === 'scheduled' ? 'dot-warn' : 'dot-off'}`} />
      <span className="ellipsis" style={{ flex: 1 }}>
        {s.title}
      </span>
    </NavLink>
  )
  return (
    <Shell
      nav={[
        { to: '/teacher', label: '수업 목록', icon: <LayoutList size={16} />, end: true },
        { to: '/teacher/templates', label: '수업 템플릿', icon: <LayoutTemplate size={16} /> },
        { to: '/teacher/usage', label: 'AI 사용량', icon: <BarChart3 size={16} /> },
      ]}
      extra={
        <>
          <NavLink to="/teacher/sessions/new" className="btn btn-primary" style={{ margin: '8px 4px' }}>
            <Plus size={15} /> 수업 만들기
          </NavLink>
          {live.length > 0 && <div className="nav-section">진행 중</div>}
          {live.map(link)}
          {scheduled.length > 0 && <div className="nav-section">예정</div>}
          {scheduled.map(link)}
          {ended.length > 0 && <div className="nav-section">최근 종료</div>}
          {ended.map(link)}
        </>
      }
    >
      {children}
    </Shell>
  )
}
