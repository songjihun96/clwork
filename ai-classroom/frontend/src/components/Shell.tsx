import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { LogOut, Menu, Moon, Sun, Wifi, KeyRound } from 'lucide-react'
import { useAuth } from '../lib/auth'
import { ROLE_LABEL } from '../lib/format'

export function useTheme() {
  const [theme, setTheme] = useState<string>(() => {
    try {
      return localStorage.getItem('theme') || 'system'
    } catch {
      return 'system'
    }
  })
  useEffect(() => {
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
      document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    }
    apply()
    try {
      localStorage.setItem('theme', theme)
    } catch {
      /* 저장 불가 */
    }
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [theme])
  const isDark = document.documentElement.dataset.theme === 'dark'
  return { theme, toggle: () => setTheme(isDark ? 'light' : 'dark') }
}

export interface NavItem {
  to: string
  label: string
  icon: ReactNode
  end?: boolean
  badge?: ReactNode
}

export function Shell({ nav, extra, children }: { nav: NavItem[]; extra?: ReactNode; children: ReactNode }) {
  const { me, logout } = useAuth()
  const { toggle } = useTheme()
  const nav_ = useNavigate()
  const loc = useLocation()
  const [open, setOpen] = useState(false)
  useEffect(() => setOpen(false), [loc.pathname])
  const isDark = document.documentElement.dataset.theme === 'dark'
  return (
    <div className="app">
      <div className="mobile-top">
        <button className="btn btn-ghost btn-icon" onClick={() => setOpen(true)} aria-label="메뉴">
          <Menu size={18} />
        </button>
        <b>AI 수업 관제</b>
      </div>
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">
            <svg width="15" height="15" viewBox="0 0 32 32" fill="none">
              <path d="M7 24l9-16 9 16" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          AI 수업 관제
        </div>
        {me?.school && (
          <div className="side-school">
            <b>{me.school.name}</b>
            {me.school.license.active ? `이용권 ~ ${me.school.license.ends_on}` : '이용권 없음·만료'}
          </div>
        )}
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
            {n.icon}
            <span style={{ flex: 1 }}>{n.label}</span>
            {n.badge}
          </NavLink>
        ))}
        {extra}
        <div className="side-footer">
          <NavLink to="/network-check" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
            <Wifi size={16} /> 접속 환경 점검
          </NavLink>
          <NavLink to="/account" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
            <KeyRound size={16} /> 비밀번호 변경
          </NavLink>
          <button className="nav-item" onClick={toggle}>
            {isDark ? <Sun size={16} /> : <Moon size={16} />} {isDark ? '라이트 모드' : '다크 모드'}
          </button>
          <div className="profile">
            <div className="avatar">{me?.name?.slice(0, 1)}</div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div className="ellipsis" style={{ fontWeight: 600, fontSize: 13 }}>
                {me?.name}
              </div>
              <div className="tiny muted">{ROLE_LABEL[me?.role || ''] || ''}</div>
            </div>
            <button
              className="btn btn-ghost btn-icon btn-sm"
              title="로그아웃"
              aria-label="로그아웃"
              onClick={async () => {
                await logout()
                nav_('/login')
              }}
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  )
}
