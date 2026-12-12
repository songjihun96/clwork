// WebRTC 화면 공유.
// 학생 브라우저 → 교사 브라우저로 직접(P2P, 필요하면 TURN 릴레이) 영상이 간다. 서버는 신호만 중계하고 영상은 저장하지 않는다.
// 교사가 보고 있는(화면에 보이는) 학생만 연결하고, 작게 볼 때는 낮은 해상도·프레임으로 보내 대역폭을 아낀다.
import type { RealtimeClient } from './realtime'

export type Quality = 'thumb' | 'focus'

const QUALITY: Record<Quality, { width: number; fps: number; bitrate: number }> = {
  thumb: { width: 640, fps: 4, bitrate: 250_000 },
  focus: { width: 1920, fps: 15, bitrate: 2_500_000 },
}

export function screenShareSupport(): { ok: boolean; reason?: string } {
  if (!window.isSecureContext) return { ok: false, reason: '보안 연결(HTTPS)이 아니어서 화면 공유를 쓸 수 없습니다.' }
  if (!navigator.mediaDevices?.getDisplayMedia) return { ok: false, reason: '이 브라우저는 화면 공유를 지원하지 않습니다. 최신 Chrome 또는 Edge 를 사용하세요.' }
  if (typeof RTCPeerConnection === 'undefined') return { ok: false, reason: '이 브라우저는 WebRTC 를 지원하지 않습니다.' }
  return { ok: true }
}

async function applyQuality(sender: RTCRtpSender, track: MediaStreamTrack, q: Quality) {
  const conf = QUALITY[q]
  const w = track.getSettings().width || conf.width
  const params = sender.getParameters()
  if (!params.encodings || !params.encodings.length) params.encodings = [{}]
  params.encodings[0].scaleResolutionDownBy = Math.max(1, w / conf.width)
  params.encodings[0].maxFramerate = conf.fps
  params.encodings[0].maxBitrate = conf.bitrate
  ;(params as any).degradationPreference = 'maintain-resolution'
  try {
    await sender.setParameters(params)
  } catch {
    /* 일부 브라우저는 일부 값을 지원하지 않음 */
  }
}

class PendingIce {
  private q: RTCIceCandidateInit[] = []
  constructor(private pc: RTCPeerConnection) {}
  async add(c: RTCIceCandidateInit) {
    if (this.pc.remoteDescription) await this.pc.addIceCandidate(c).catch(() => {})
    else this.q.push(c)
  }
  async flush() {
    for (const c of this.q.splice(0)) await this.pc.addIceCandidate(c).catch(() => {})
  }
}

// ── 학생 쪽 ──────────────────────────────────────────────

export type ShareEnd = 'user_stopped' | 'browser_stopped' | 'session_ended'

export class StudentSharer {
  stream: MediaStream | null = null
  surface: string | null = null
  private peers = new Map<string, { pc: RTCPeerConnection; sender: RTCRtpSender; ice: PendingIce }>()
  private offs: (() => void)[] = []
  onChange: (sharing: boolean, reason?: string) => void = () => {}
  onViewers: (n: number) => void = () => {}

  constructor(private rt: RealtimeClient) {
    this.offs.push(
      rt.on('watch_request', (m) => this.watch(m.viewer, m.quality)),
      rt.on('unwatch', (m) => this.drop(m.viewer)),
      rt.on('viewer_left', (m) => this.drop(m.viewer)),
      rt.on('quality', (m) => this.quality(m.viewer, m.quality)),
      rt.on('signal', (m) => this.signal(m.from, m.data)),
      rt.on('welcome', () => {
        // 다시 연결되면 교사 쪽 연결 번호가 바뀌었을 수 있으므로 기존 연결을 정리하고 상태를 다시 알린다
        this.dropAll()
        if (this.stream) this.announce(true)
      }),
    )
  }

  get sharing() {
    return !!this.stream
  }

  async start(): Promise<void> {
    const sup = screenShareSupport()
    if (!sup.ok) throw new Error(sup.reason)
    // 학생이 직접 공유할 화면을 고르고 승인해야만 시작된다(브라우저 기본 선택 창)
    const stream = await navigator.mediaDevices.getDisplayMedia({
      video: { frameRate: { ideal: 15, max: 15 }, width: { max: 1920 }, height: { max: 1080 } },
      audio: false,
    })
    const track = stream.getVideoTracks()[0]
    track.contentHint = 'detail'
    this.surface = (track.getSettings() as any).displaySurface || null
    track.addEventListener('ended', () => this.stop('browser_stopped'))
    this.stream = stream
    this.announce(true)
    this.onChange(true)
  }

  stop(reason: ShareEnd = 'user_stopped') {
    if (!this.stream) return
    this.stream.getTracks().forEach((t) => t.stop())
    this.stream = null
    this.dropAll()
    this.rt.send({ type: 'share_state', sharing: false, reason })
    this.onChange(false, reason)
  }

  private announce(sharing: boolean) {
    this.rt.send({ type: 'share_state', sharing, surface: this.surface })
  }

  private async watch(viewer: string, quality: Quality) {
    if (!this.stream) {
      this.rt.send({ type: 'stream_error', to: viewer, message: 'not_sharing' })
      return
    }
    this.drop(viewer)
    const pc = new RTCPeerConnection({ iceServers: this.rt.iceServers })
    const track = this.stream.getVideoTracks()[0]
    const sender = pc.addTrack(track, this.stream)
    const ice = new PendingIce(pc)
    this.peers.set(viewer, { pc, sender, ice })
    this.onViewers(this.peers.size)
    pc.onicecandidate = (e) => {
      if (e.candidate) this.rt.send({ type: 'signal', to: viewer, data: { kind: 'ice', candidate: e.candidate.toJSON() } })
    }
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === 'failed' || pc.connectionState === 'closed') this.drop(viewer)
    }
    await applyQuality(sender, track, quality)
    const offer = await pc.createOffer()
    await pc.setLocalDescription(offer)
    this.rt.send({ type: 'signal', to: viewer, data: { kind: 'offer', sdp: offer.sdp } })
  }

  private async signal(from: string, data: any) {
    const p = this.peers.get(from)
    if (!p) return
    if (data.kind === 'answer') {
      await p.pc.setRemoteDescription({ type: 'answer', sdp: data.sdp })
      await p.ice.flush()
    } else if (data.kind === 'ice' && data.candidate) {
      await p.ice.add(data.candidate)
    }
  }

  private async quality(viewer: string, q: Quality) {
    const p = this.peers.get(viewer)
    const track = this.stream?.getVideoTracks()[0]
    if (p && track) await applyQuality(p.sender, track, q)
  }

  private drop(viewer: string) {
    const p = this.peers.get(viewer)
    if (p) {
      p.pc.close()
      this.peers.delete(viewer)
      this.onViewers(this.peers.size)
    }
  }

  private dropAll() {
    for (const v of [...this.peers.keys()]) this.drop(v)
  }

  dispose() {
    this.stop('session_ended')
    this.offs.forEach((f) => f())
  }
}

// ── 교사 쪽 ──────────────────────────────────────────────

export interface StreamStats {
  fps?: number
  width?: number
  height?: number
  rttMs?: number
  lossPct?: number
  relay?: boolean
  state: string
}

interface ViewPeer {
  pc: RTCPeerConnection
  studentConn: string
  stream: MediaStream | null
  ice: PendingIce
  quality: Quality
  lastLost: number
  lastRecv: number
}

export class TeacherViewer {
  private peers = new Map<number, ViewPeer>()
  private wanted = new Map<number, Quality>() // 보고 싶은 학생과 화질
  private streams = new Map<number, MediaStream>()
  private listeners = new Set<() => void>()
  stats = new Map<number, StreamStats>()
  private offs: (() => void)[] = []
  private statsTimer: number

  constructor(private rt: RealtimeClient) {
    this.offs.push(
      rt.on('signal', (m) => this.onSignal(m)),
      rt.on('watch_failed', (m) => this.closePeer(m.student_id)),
      rt.on('stream_error', (m) => this.closePeer(m.student_id)),
      rt.on('welcome', () => {
        // 교사 연결이 새로 붙으면 모든 학생에게 다시 요청
        for (const id of [...this.peers.keys()]) this.closePeer(id)
        for (const [id, q] of this.wanted) this.rt.send({ type: 'watch', student_id: id, quality: q })
      }),
    )
    this.statsTimer = window.setInterval(() => this.collectStats(), 3000)
  }

  subscribe(fn: () => void) {
    this.listeners.add(fn)
    return () => {
      this.listeners.delete(fn)
    }
  }
  private notify() {
    this.listeners.forEach((f) => f())
  }

  streamOf(studentId: number) {
    return this.streams.get(studentId) || null
  }

  isWanted(studentId: number) {
    return this.wanted.has(studentId)
  }

  watch(studentId: number, quality: Quality = 'thumb') {
    const prev = this.wanted.get(studentId)
    this.wanted.set(studentId, quality)
    const peer = this.peers.get(studentId)
    if (peer) {
      if (prev !== quality) {
        peer.quality = quality
        this.rt.send({ type: 'quality', student_id: studentId, quality })
      }
      return
    }
    this.rt.send({ type: 'watch', student_id: studentId, quality })
  }

  unwatch(studentId: number) {
    this.wanted.delete(studentId)
    if (this.peers.has(studentId)) this.rt.send({ type: 'unwatch', student_id: studentId })
    this.closePeer(studentId)
  }

  /** 학생 연결이 바뀌었거나 공유가 다시 시작되면 다시 요청한다. */
  refresh(studentId: number, conn: string | null, sharing: boolean) {
    const peer = this.peers.get(studentId)
    if (peer && (!sharing || peer.studentConn !== conn)) this.closePeer(studentId)
    if (sharing && this.wanted.has(studentId) && !this.peers.has(studentId)) {
      this.rt.send({ type: 'watch', student_id: studentId, quality: this.wanted.get(studentId) })
    }
  }

  private async onSignal(m: any) {
    const sid: number = m.student_id
    const data = m.data
    if (data.kind === 'offer') {
      if (!this.wanted.has(sid)) return
      this.closePeer(sid, false)
      const pc = new RTCPeerConnection({ iceServers: this.rt.iceServers })
      const peer: ViewPeer = { pc, studentConn: m.from, stream: null, ice: new PendingIce(pc), quality: this.wanted.get(sid) || 'thumb', lastLost: 0, lastRecv: 0 }
      this.peers.set(sid, peer)
      pc.ontrack = (e) => {
        peer.stream = e.streams[0] || new MediaStream([e.track])
        this.streams.set(sid, peer.stream)
        this.notify()
      }
      pc.onicecandidate = (e) => {
        if (e.candidate) this.rt.send({ type: 'signal', to: m.from, data: { kind: 'ice', candidate: e.candidate.toJSON() } })
      }
      pc.onconnectionstatechange = () => {
        const st = this.stats.get(sid) || { state: '' }
        this.stats.set(sid, { ...st, state: pc.connectionState })
        if (pc.connectionState === 'failed') {
          // 연결 실패: 잠시 뒤 다시 요청(재연결)
          this.closePeer(sid)
          window.setTimeout(() => {
            if (this.wanted.has(sid)) this.rt.send({ type: 'watch', student_id: sid, quality: this.wanted.get(sid) })
          }, 2000)
        }
        this.notify()
      }
      await pc.setRemoteDescription({ type: 'offer', sdp: data.sdp })
      await peer.ice.flush()
      const answer = await pc.createAnswer()
      await pc.setLocalDescription(answer)
      this.rt.send({ type: 'signal', to: m.from, data: { kind: 'answer', sdp: answer.sdp } })
    } else if (data.kind === 'ice' && data.candidate) {
      const peer = this.peers.get(sid)
      if (peer && peer.studentConn === m.from) await peer.ice.add(data.candidate)
    }
  }

  private closePeer(studentId: number, notify = true) {
    const p = this.peers.get(studentId)
    if (p) {
      p.pc.close()
      this.peers.delete(studentId)
    }
    this.streams.delete(studentId)
    this.stats.delete(studentId)
    if (notify) this.notify()
  }

  private async collectStats() {
    let changed = false
    for (const [sid, p] of this.peers) {
      try {
        const report = await p.pc.getStats()
        const s: StreamStats = { state: p.pc.connectionState }
        let pairLocal: string | undefined
        report.forEach((r: any) => {
          if (r.type === 'inbound-rtp' && r.kind === 'video') {
            s.fps = r.framesPerSecond
            s.width = r.frameWidth
            s.height = r.frameHeight
            const lost = (r.packetsLost || 0) - p.lastLost
            const recv = (r.packetsReceived || 0) - p.lastRecv
            p.lastLost = r.packetsLost || 0
            p.lastRecv = r.packetsReceived || 0
            s.lossPct = recv + lost > 0 ? Math.round((lost / (recv + lost)) * 1000) / 10 : 0
          } else if (r.type === 'candidate-pair' && r.nominated && r.state === 'succeeded') {
            if (r.currentRoundTripTime != null) s.rttMs = Math.round(r.currentRoundTripTime * 1000)
            pairLocal = r.localCandidateId
          }
        })
        if (pairLocal) {
          const lc: any = report.get(pairLocal)
          s.relay = lc?.candidateType === 'relay'
        }
        this.stats.set(sid, s)
        changed = true
      } catch {
        /* 닫힌 연결 */
      }
    }
    if (changed) this.notify()
  }

  dispose() {
    window.clearInterval(this.statsTimer)
    for (const id of [...this.peers.keys()]) this.closePeer(id, false)
    this.offs.forEach((f) => f())
    this.listeners.clear()
  }
}
