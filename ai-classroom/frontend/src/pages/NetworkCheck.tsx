import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CheckCircle2, CircleDashed, XCircle, AlertTriangle, ArrowLeft } from 'lucide-react'
import { screenShareSupport } from '../lib/rtc'

type R = { status: 'ok' | 'warn' | 'fail' | 'run' | 'idle'; detail: string }
const ITEMS = [
  ['browser', '브라우저'],
  ['https', '보안 연결(HTTPS)'],
  ['api', '서버 연결(API)'],
  ['ws', '실시간 연결(WebSocket)'],
  ['stun', 'WebRTC 직접 연결 경로(STUN)'],
  ['turn', 'WebRTC 릴레이(TURN)'],
  ['share', '화면 공유 기능'],
] as const

function browserName() {
  const ua = navigator.userAgent
  if (/Edg\//.test(ua)) return 'Edge ' + (ua.match(/Edg\/(\d+)/)?.[1] || '')
  if (/Chrome\//.test(ua)) return 'Chrome ' + (ua.match(/Chrome\/(\d+)/)?.[1] || '')
  if (/Firefox\//.test(ua)) return 'Firefox ' + (ua.match(/Firefox\/(\d+)/)?.[1] || '')
  if (/Safari\//.test(ua)) return 'Safari'
  return '알 수 없음'
}

async function gatherIce(servers: RTCIceServer[], timeout = 6000): Promise<Set<string>> {
  const types = new Set<string>()
  const pc = new RTCPeerConnection({ iceServers: servers })
  pc.createDataChannel('probe')
  pc.onicecandidate = (e) => {
    if (e.candidate?.type) types.add(e.candidate.type)
  }
  await pc.setLocalDescription(await pc.createOffer())
  await new Promise<void>((res) => {
    const t = window.setTimeout(res, timeout)
    pc.onicegatheringstatechange = () => {
      if (pc.iceGatheringState === 'complete') {
        window.clearTimeout(t)
        res()
      }
    }
  })
  pc.close()
  return types
}

export default function NetworkCheck() {
  const [res, setRes] = useState<Record<string, R>>({})
  const [running, setRunning] = useState(false)
  const set = (k: string, r: R) => setRes((x) => ({ ...x, [k]: r }))

  const run = async () => {
    setRunning(true)
    setRes({})
    const b = browserName()
    set('browser', /Chrome|Edge/.test(b) ? { status: 'ok', detail: b } : { status: 'warn', detail: `${b} — Chrome 또는 Edge 를 권장합니다.` })
    set('https', window.isSecureContext ? { status: 'ok', detail: location.protocol === 'https:' ? 'HTTPS' : '개발용 localhost' } : { status: 'fail', detail: 'HTTPS 가 아니면 화면 공유를 쓸 수 없습니다.' })
    // API
    set('api', { status: 'run', detail: '' })
    const t0 = performance.now()
    try {
      const r = await fetch('/api/health', { cache: 'no-store' })
      const ms = Math.round(performance.now() - t0)
      set('api', r.ok ? { status: ms > 800 ? 'warn' : 'ok', detail: `응답 ${ms}ms` } : { status: 'fail', detail: `서버 오류 ${r.status}` })
    } catch {
      set('api', { status: 'fail', detail: '서버에 연결할 수 없습니다. 학교 방화벽에서 이 주소가 막혀 있는지 확인하세요.' })
    }
    // WebSocket (접속권 없이 연결해 서버 응답만 확인)
    set('ws', { status: 'run', detail: '' })
    await new Promise<void>((resolve) => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${location.host}/ws/sessions/0?ticket=probe`)
      const timer = window.setTimeout(() => {
        set('ws', { status: 'fail', detail: '5초 안에 연결되지 않았습니다. 프록시·방화벽이 WebSocket 을 막는지 확인하세요.' })
        ws.close()
        resolve()
      }, 5000)
      ws.onmessage = () => {
        window.clearTimeout(timer)
        set('ws', { status: 'ok', detail: '연결됨' })
        ws.close()
        resolve()
      }
      ws.onerror = () => {
        window.clearTimeout(timer)
        set('ws', { status: 'fail', detail: 'WebSocket 연결이 거부되었습니다.' })
        resolve()
      }
    })
    // ICE
    let servers: RTCIceServer[] = [{ urls: 'stun:stun.l.google.com:19302' }]
    let turnConfigured = false
    let loginForTurn = false
    try {
      const r = await fetch('/api/realtime/ice-probe')
      if (r.ok) {
        const j = await r.json()
        servers = j.ice_servers
        turnConfigured = j.turn_configured
        loginForTurn = !!j.login_required_for_turn
      }
    } catch {
      /* 기본값 사용 */
    }
    set('stun', { status: 'run', detail: '' })
    set('turn', { status: 'run', detail: '' })
    try {
      const types = await gatherIce(servers)
      set('stun', types.has('srflx') ? { status: 'ok', detail: '외부 주소 확인됨(직접 연결 가능성 높음)' } : { status: 'warn', detail: '외부 주소를 얻지 못했습니다. 같은 학교망 안에서는 동작할 수 있으나 TURN 이 필요할 수 있습니다.' })
      set('turn', !turnConfigured ? { status: 'warn', detail: '서버에 TURN 이 설정되지 않았습니다. 방화벽이 엄격한 학교에서는 화면이 안 보일 수 있습니다.' } : loginForTurn ? { status: 'warn', detail: 'TURN 이 설정되어 있습니다. 릴레이 점검은 로그인한 뒤 다시 실행하세요.' } : types.has('relay') ? { status: 'ok', detail: '릴레이 경로 확인됨' } : { status: 'fail', detail: 'TURN 서버에 연결하지 못했습니다(UDP/TCP 3478·5349 포트 확인).' })
    } catch {
      set('stun', { status: 'fail', detail: 'WebRTC 를 시작할 수 없습니다.' })
      set('turn', { status: 'fail', detail: '-' })
    }
    const s = screenShareSupport()
    set('share', s.ok ? { status: 'ok', detail: '지원함(실제 공유는 수업 화면에서 직접 시작)' } : { status: 'fail', detail: s.reason || '' })
    setRunning(false)
  }

  const icon = (s?: R['status']) =>
    s === 'ok' ? <CheckCircle2 size={18} color="var(--success)" /> : s === 'warn' ? <AlertTriangle size={18} color="var(--warning)" /> : s === 'fail' ? <XCircle size={18} color="var(--danger)" /> : s === 'run' ? <span className="spinner" /> : <CircleDashed size={18} color="var(--muted)" />

  return (
    <div className="auth-page">
      <div className="card auth-card" style={{ width: 'min(620px, 100%)' }}>
        <div className="row">
          <Link to="/" className="btn btn-ghost btn-sm">
            <ArrowLeft size={14} /> 처음으로
          </Link>
        </div>
        <h1>접속 환경 점검</h1>
        <p className="muted">수업 전에 컴퓨터실 PC 에서 한 번 실행해 보세요. 화면 공유·실시간 연결이 되는지 확인합니다.</p>
        <div className="col" style={{ gap: 0 }}>
          {ITEMS.map(([k, label]) => (
            <div key={k} className="row" style={{ padding: '10px 0', borderBottom: '1px solid var(--border)', alignItems: 'flex-start' }}>
              {icon(res[k]?.status)}
              <div style={{ flex: 1 }}>
                <b>{label}</b>
                <div className="small muted">{res[k]?.detail}</div>
              </div>
            </div>
          ))}
        </div>
        <button className="btn btn-primary btn-lg" onClick={run} disabled={running}>
          {running ? '점검 중…' : '점검 시작'}
        </button>
      </div>
    </div>
  )
}
