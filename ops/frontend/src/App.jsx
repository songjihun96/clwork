import { useEffect, useState } from 'react'
import { api, Icon, navigate, Toaster, useRoute } from './lib.jsx'
import Login, { Join } from './pages/Login.jsx'
import Home from './pages/Home.jsx'
import Platform from './pages/Platform.jsx'
import Servers from './pages/Servers.jsx'
import Errors, { ErrorDetail } from './pages/Errors.jsx'
import Incidents, { IncidentDetail } from './pages/Incidents.jsx'
import Tasks from './pages/Tasks.jsx'
import Mail, { MailDetail } from './pages/Mail.jsx'
import Settings from './pages/Settings.jsx'
import Accounts, { AccountDetail } from './pages/Accounts.jsx'
import Sales, { SalesSchool, SalesSchools } from './pages/Sales.jsx'
import Inquiry from './pages/Inquiry.jsx'
import Billing, { BillingNew } from './pages/Billing.jsx'

const TABS = [
  { to: '/', label: '현황', icon: 'home', match: (p) => p === '/' || p.startsWith('/p/') || p.startsWith('/servers') || p.startsWith('/incidents') },
  { to: '/errors', label: '오류', icon: 'bug', match: (p) => p.startsWith('/errors') },
  { to: '/tasks', label: '할 일', icon: 'list', match: (p) => p.startsWith('/tasks') || p.startsWith('/inquiry') },
  { to: '/mail', label: '메일', icon: 'inbox', match: (p) => p.startsWith('/mail') },
  { to: '/accounts', label: '회원', icon: 'users', match: (p) => p.startsWith('/accounts') },
  { to: '/sales', label: '영업', icon: 'chart', match: (p) => p.startsWith('/sales') },
  { to: '/settings', label: '설정', icon: 'gear', match: (p) => p.startsWith('/settings') },
]

export default function App() {
  const route = useRoute()
  const path = route.split('?')[0]
  const [me, setMe] = useState(undefined)
  const [badges, setBadges] = useState({})

  const loadMe = () => api('/me').then(setMe).catch(() => setMe(null))
  useEffect(() => { loadMe() }, [])
  useEffect(() => {
    const out = () => setMe(null)
    window.addEventListener('ops-logout', out)
    return () => window.removeEventListener('ops-logout', out)
  }, [])

  // 아래 탭의 빨간 숫자
  useEffect(() => {
    if (!me) return
    const load = () => api('/overview').then((o) => {
      setBadges({ '/': o.incidents.length, '/errors': o.errors_open, '/tasks': o.tasks_open, '/mail': o.mails_unread })
      if (navigator.setAppBadge) {
        const total = o.incidents.length + o.tasks_open + o.mails_unread
        total ? navigator.setAppBadge(total).catch(() => {}) : navigator.clearAppBadge && navigator.clearAppBadge().catch(() => {})
      }
    }).catch(() => {})
    load()
    const t = setInterval(() => document.visibilityState === 'visible' && load(), 30000)
    window.addEventListener('ops-refresh-badges', load)
    return () => { clearInterval(t); window.removeEventListener('ops-refresh-badges', load) }
  }, [me, path])

  if (path.startsWith('/join/')) {
    return <><Join token={path.slice(6)} onDone={(m) => { setMe(m); navigate('/settings?welcome=1', { replace: true }) }} /><Toaster /></>
  }
  if (me === undefined) return <div className="login-wrap"><div className="muted">불러오는 중…</div></div>
  if (me === null) return <><Login onDone={(m) => { setMe(m); loadMe() }} /><Toaster /></>

  let page
  const seg = path.split('/').filter(Boolean)
  if (path === '/') page = <Home me={me} />
  else if (seg[0] === 'p' && seg[1]) page = <Platform id={seg[1]} />
  else if (seg[0] === 'servers') page = <Servers />
  else if (seg[0] === 'errors' && seg[1]) page = <ErrorDetail sig={seg[1]} />
  else if (seg[0] === 'errors') page = <Errors />
  else if (seg[0] === 'incidents' && seg[1]) page = <IncidentDetail id={seg[1]} />
  else if (seg[0] === 'incidents') page = <Incidents />
  else if (seg[0] === 'inquiry' && seg[1] && seg[2]) page = <Inquiry key={path} pid={seg[1]} id={seg[2]} />
  else if (seg[0] === 'tasks') page = <Tasks />
  else if (seg[0] === 'mail' && seg[1]) page = <MailDetail uid={seg[1]} />
  else if (seg[0] === 'mail') page = <Mail />
  else if (seg[0] === 'sales' && seg[1] === 's' && seg[2]) page = <SalesSchool id={decodeURIComponent(seg[2])} />
  else if (seg[0] === 'sales' && seg[1] === 'schools') page = <SalesSchools />
  else if (seg[0] === 'sales' && seg[1] === 'docs' && seg[2] === 'new') page = <BillingNew key={path} />
  else if (seg[0] === 'sales' && seg[1] === 'docs') page = <Billing />
  else if (seg[0] === 'sales') page = <Sales />
  else if (seg[0] === 'accounts' && seg[1]) page = <AccountDetail id={decodeURIComponent(seg[1])} />
  else if (seg[0] === 'accounts') page = <Accounts />
  else if (seg[0] === 'settings') page = <Settings me={me} reloadMe={loadMe} />
  else page = <Home me={me} />

  return (
    <div className="app">
      {page}
      <nav className="tabbar" aria-label="메뉴">
        <div className="tabbar-inner">
          {TABS.map((t) => (
            <button key={t.to} className={`tab ${t.match(path) ? 'on' : ''}`} onClick={() => navigate(t.to)}>
              <Icon name={t.icon} />
              {t.label}
              {badges[t.to] ? <span className="dot">{badges[t.to] > 99 ? '99+' : badges[t.to]}</span> : null}
            </button>
          ))}
        </div>
      </nav>
      <Toaster />
    </div>
  )
}
