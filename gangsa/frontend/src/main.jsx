import React from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './proto.css'
import './extra.css'

// 화면 오류를 서버에 알린다(같은 오류는 서버가 묶고, 관리자 메일은 하루 몇 통으로 제한)
const sent = new Set()
export function reportError(message, stack) {
  const key = String(message).slice(0, 200)
  if (!message || sent.has(key) || sent.size > 20) return
  sent.add(key)
  fetch('/api/client-error', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
    body: JSON.stringify({ message: key, stack: String(stack || '').slice(0, 3000), path: location.pathname }) }).catch(() => {})
}
window.addEventListener('error', (e) => { if (e.message && !/ResizeObserver|Script error/.test(e.message)) reportError(e.message, e.error?.stack) })
window.addEventListener('unhandledrejection', (e) => { const r = e.reason; if (r && r.name !== 'ApiError' && !r.status && r.status !== 0) reportError(r.message || String(r), r.stack) })

class Boundary extends React.Component {
  constructor(p) { super(p); this.state = { err: null } }
  static getDerivedStateFromError(err) { return { err } }
  componentDidCatch(err, info) { reportError(err.message, (err.stack || '') + (info?.componentStack || '')) }
  render() {
    if (this.state.err) return <div className="empty" style={{ margin: '80px auto', maxWidth: 480 }}><b>화면을 그리다 문제가 생겼어요.</b><p className="small">운영진에게 자동으로 알렸어요. 새로 고침하면 대부분 해결돼요.</p><button className="btn pri" onClick={() => location.reload()}>새로 고침</button></div>
    return this.props.children
  }
}

createRoot(document.getElementById('root')).render(<Boundary><BrowserRouter><App /></BrowserRouter></Boundary>)
