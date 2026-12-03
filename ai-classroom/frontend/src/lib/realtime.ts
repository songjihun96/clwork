// 수업 실시간 채널(WebSocket). 30초짜리 1회용 티켓을 REST 로 받아 연결하고, 끊기면 다시 붙는다.
import { ApiError, post } from './api'

export type RtStatus = 'connecting' | 'open' | 'reconnecting' | 'closed'
type Handler = (msg: any) => void

// 다시 붙지 않는 종료 코드
const FATAL: Record<number, string> = {
  4001: '수업이 종료되었습니다.',
  4003: '수업에서 나가게 되었습니다.',
  4000: '수업에서 나왔습니다.',
  4009: '다른 창(기기)에서 같은 계정으로 접속해 이 연결을 끊었습니다.',
}

export class RealtimeClient {
  private ws: WebSocket | null = null
  private handlers = new Map<string, Set<Handler>>()
  private pingTimer: number | undefined
  private retryTimer: number | undefined
  private attempt = 0
  private stopped = false
  private lastRtt: number | null = null
  private lastMsgAt = 0 // 서버에서 마지막으로 무언가 받은 시각(좀비 연결 감지용)
  status: RtStatus = 'connecting'
  connId: string | null = null
  iceServers: RTCIceServer[] = []
  closeReason = ''

  constructor(private sessionId: number, private role: 'teacher' | 'student') {}

  on(type: string, h: Handler): () => void {
    if (!this.handlers.has(type)) this.handlers.set(type, new Set())
    this.handlers.get(type)!.add(h)
    return () => this.handlers.get(type)?.delete(h)
  }

  private emit(type: string, msg: any) {
    this.handlers.get(type)?.forEach((h) => h(msg))
    this.handlers.get('*')?.forEach((h) => h(msg))
  }

  private setStatus(s: RtStatus) {
    this.status = s
    this.emit('status', { type: 'status', status: s, reason: this.closeReason, attempt: this.attempt })
  }

  async connect(): Promise<void> {
    this.stopped = false
    this.setStatus(this.attempt ? 'reconnecting' : 'connecting')
    let ticket: string
    try {
      const r = await post<{ ticket: string; ice_servers: RTCIceServer[] }>(`/api/${this.role}/sessions/${this.sessionId}/rtc`)
      ticket = r.ticket
      this.iceServers = r.ice_servers
    } catch (e) {
      if (e instanceof ApiError && [403, 404, 409].includes(e.status)) {
        this.closeReason = e.message
        this.stopped = true
        this.setStatus('closed')
        return
      }
      this.scheduleRetry()
      return
    }
    if (this.stopped) return
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}/ws/sessions/${this.sessionId}?ticket=${encodeURIComponent(ticket)}`)
    this.ws = ws
    ws.onmessage = (ev) => {
      let msg: any
      try {
        msg = JSON.parse(ev.data)
      } catch {
        return
      }
      this.lastMsgAt = performance.now()
      ;(window as any).__rtLog?.push(msg) // 종단 시험용 디버그 기록(기본은 꺼짐)
      if (msg.type === 'welcome') {
        this.connId = msg.conn_id
        this.attempt = 0
        this.setStatus('open')
      } else if (msg.type === 'pong' && typeof msg.t === 'number') {
        this.lastRtt = Math.round(performance.now() - msg.t)
        this.emit('rtt', { type: 'rtt', rtt: this.lastRtt })
      }
      this.emit(msg.type, msg)
    }
    ws.onclose = (ev) => {
      window.clearInterval(this.pingTimer)
      if (this.ws !== ws) return
      this.ws = null
      this.connId = null
      if (this.stopped) return
      if (FATAL[ev.code]) {
        this.closeReason = FATAL[ev.code]
        this.stopped = true
        this.setStatus('closed')
        this.emit('fatal', { type: 'fatal', code: ev.code, reason: this.closeReason })
        return
      }
      this.scheduleRetry()
    }
    ws.onopen = () => {
      this.lastMsgAt = performance.now()
      window.clearInterval(this.pingTimer)
      this.pingTimer = window.setInterval(() => {
        // 25초 동안 서버에서 아무것도 오지 않으면(pong 포함) 연결이 겉으로만 열린 상태로 보고 새로 붙는다
        if (performance.now() - this.lastMsgAt > 25000) {
          this.abandon(ws)
          return
        }
        this.send({ type: 'ping', t: performance.now(), rtt: this.lastRtt })
      }, 10000)
      this.send({ type: 'ping', t: performance.now() })
    }
  }

  private abandon(ws: WebSocket) {
    if (this.ws !== ws) return
    window.clearInterval(this.pingTimer)
    this.ws = null
    this.connId = null
    ws.onmessage = null
    ws.onclose = null
    try {
      ws.close()
    } catch {
      /* 이미 닫힘 */
    }
    this.scheduleRetry()
  }

  private scheduleRetry() {
    if (this.stopped) return
    this.attempt += 1
    this.setStatus('reconnecting')
    const delay = Math.min(15000, 1000 * 2 ** Math.min(this.attempt - 1, 4)) + Math.random() * 500
    window.clearTimeout(this.retryTimer)
    this.retryTimer = window.setTimeout(() => this.connect(), delay)
  }

  send(msg: any): boolean {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(msg))
      return true
    }
    return false
  }

  get rtt() {
    return this.lastRtt
  }

  close() {
    this.stopped = true
    window.clearInterval(this.pingTimer)
    window.clearTimeout(this.retryTimer)
    this.ws?.close(1000)
    this.ws = null
  }
}
