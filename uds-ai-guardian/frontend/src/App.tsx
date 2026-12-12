import { useEffect, useState } from 'react'
import { api, Icon, navigate, refreshSession, setAccess, Toaster, useRoute } from './lib'
import type { Me } from './types'
import Login, { ForcePassword } from './pages/Login'
import Dashboard from './pages/Dashboard'
import Services, { ServiceDetailPage } from './pages/Services'
import Errors, { ErrorDetailPage } from './pages/Errors'
import Admins from './pages/Admins'
import Settings from './pages/Settings'
import Ai, { JobPage } from './pages/Ai'

export type Ctx = { me: Me; can: (perm: string) => boolean; reloadMe: () => void }

export default function App() {
  const route = useRoute()
  const path = route.split('?')[0]
  const [me, setMe] = useState<Me | null | undefined>(undefined)

  useEffect(() => { refreshSession().then(setMe) }, [])
  useEffect(() => {
    const out = () => { setAccess(null); setMe(null) }
    window.addEventListener('g-logout', out)
    return () => window.removeEventListener('g-logout', out)
  }, [])

  if (me === undefined) return <div className="login-wrap"><div className="text-ink-3">불러오는 중…</div></div>
  if (me === null) return <><Login onDone={setMe} /><Toaster /></>
  if (me.must_change_password) return <><ForcePassword me={me} onDone={setMe} /><Toaster /></>

  const can = (p: string) => me.permissions.includes(p)
  const ctx: Ctx = { me, can, reloadMe: () => api<Me>('/auth/me').then(setMe).catch(() => setMe(null)) }
  const tabs = [
    { to: '/', label: '현황', icon: 'home', on: path === '/' },
    { to: '/services', label: '서비스', icon: 'server', on: path.startsWith('/services') },
    { to: '/errors', label: '오류', icon: 'bug', on: path.startsWith('/errors') },
    ...(can('ai:read') ? [{ to: '/ai', label: 'AI', icon: 'gear', on: path.startsWith('/ai') }] : []),
    ...(can('users:read') ? [{ to: '/admins', label: '관리자', icon: 'users', on: path.startsWith('/admins') }] : []),
    { to: '/settings', label: '설정', icon: 'gear', on: path.startsWith('/settings') },
  ]

  const seg = path.split('/').filter(Boolean)
  let page
  if (seg[0] === 'services' && seg[1]) page = <ServiceDetailPage key={seg[1]} id={seg[1]} ctx={ctx} />
  else if (seg[0] === 'services') page = <Services ctx={ctx} />
  else if (seg[0] === 'errors' && seg[1]) page = <ErrorDetailPage key={seg[1]} id={seg[1]} ctx={ctx} />
  else if (seg[0] === 'errors') page = <Errors />
  else if (seg[0] === 'ai' && seg[1] === 'jobs' && seg[2]) page = <JobPage key={seg[2]} id={seg[2]} ctx={ctx} />
  else if (seg[0] === 'ai' && can('ai:read')) page = <Ai ctx={ctx} />
  else if (seg[0] === 'admins' && can('users:read')) page = <Admins ctx={ctx} />
  else if (seg[0] === 'settings') page = <Settings ctx={ctx} onLogout={() => { setAccess(null); setMe(null) }} />
  else page = <Dashboard ctx={ctx} />

  return (
    <div className="app">
      {page}
      <nav className="tabbar" aria-label="메뉴">
        <div className="flex w-full max-w-[720px]">
          {tabs.map((t) => (
            <button key={t.to} className={`tab ${t.on ? 'on' : ''}`} aria-current={t.on ? 'page' : undefined} onClick={() => navigate(t.to)}>
              <Icon name={t.icon} />{t.label}
            </button>
          ))}
        </div>
      </nav>
      <Toaster />
    </div>
  )
}
