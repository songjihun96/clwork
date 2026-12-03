import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import {
  Bell, Bot, Copy, Eye, Hand, Megaphone, MessageCircleQuestion, MonitorOff, MonitorUp, Pause, Play, Plus, RefreshCw,
  Settings, ShieldAlert, Square, Upload, UserCheck, Users, Wifi, WifiOff, X, Paperclip, Trash2, Send, FolderKanban,
} from 'lucide-react'
import { TeacherShell } from './TeacherShell'
import { Alert, Badge, Empty, Field, Modal, Tabs, useAction, useLoad, useToast } from '../components/ui'
import { Markdown } from '../components/Markdown'
import { api, del, get, patch, post, put } from '../lib/api'
import { RealtimeClient, type RtStatus } from '../lib/realtime'
import { TeacherViewer, type StreamStats } from '../lib/rtc'
import { ago, duration, fmtTime, num, STATUS_LABEL, usd } from '../lib/format'

interface LiveState {
  student_id: number
  conn_id: string | null
  online: boolean
  sharing: boolean
  surface: string | null
  tab_visible: boolean
  ai_busy: boolean
  last_ai_at: number | null
  last_activity: number
  rtt_ms: number | null
}
interface FeedItem {
  id: number
  at: number
  kind: 'question' | 'safety' | 'join' | 'share' | 'info'
  text: string
  severity?: string
}

let feedSeq = 0

export default function ControlRoom() {
  const { id } = useParams()
  const sid = Number(id)
  const nav = useNavigate()
  const toast = useToast()
  const { run, busy } = useAction()
  const sess = useLoad(() => get(`/api/teacher/sessions/${sid}`), [sid])
  const parts = useLoad(() => get<any[]>(`/api/teacher/sessions/${sid}/participants`), [sid])
  const questions = useLoad(() => get<any[]>(`/api/teacher/sessions/${sid}/questions`), [sid])
  const [live, setLive] = useState<Record<number, LiveState>>({})
  const [rtStatus, setRtStatus] = useState<RtStatus>('connecting')
  const [rtNote, setRtNote] = useState('')
  const [feed, setFeed] = useState<FeedItem[]>([])
  const [focus, setFocus] = useState<number | null>(null)
  const [filter, setFilter] = useState<'all' | 'online' | 'sharing' | 'question' | 'offline'>('all')
  const [tileSize, setTileSize] = useState(240)
  const [panel, setPanel] = useState<'questions' | 'notice' | 'assign' | 'ai' | 'alerts'>('questions')
  const [showApprovals, setShowApprovals] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [now, setNow] = useState(Date.now())
  const rtRef = useRef<RealtimeClient | null>(null)
  const viewerRef = useRef<TeacherViewer | null>(null)
  const [viewer, setViewer] = useState<TeacherViewer | null>(null)

  const addFeed = useCallback((kind: FeedItem['kind'], text: string, severity?: string) => {
    setFeed((f) => [{ id: ++feedSeq, at: Date.now(), kind, text, severity }, ...f].slice(0, 200))
  }, [])

  // 참여자·질문 다시 불러오기(잦은 이벤트는 묶어서)
  const reloadTimer = useRef<number | undefined>(undefined)
  const softReload = useCallback(() => {
    window.clearTimeout(reloadTimer.current)
    reloadTimer.current = window.setTimeout(() => parts.reload(), 400)
  }, [parts.reload])

  const status = sess.data?.status
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [])

  // 실시간 연결: 수업이 진행 중일 때만
  useEffect(() => {
    if (status !== 'live') return
    const rt = new RealtimeClient(sid, 'teacher')
    const v = new TeacherViewer(rt)
    rtRef.current = rt
    viewerRef.current = v
    setViewer(v)
    const offs = [
      rt.on('status', (m) => {
        setRtStatus(m.status)
        setRtNote(m.reason || '')
      }),
      rt.on('snapshot', (m) => {
        const map: Record<number, LiveState> = {}
        for (const s of m.students) map[s.student_id] = s
        setLive(map)
        for (const s of m.students) v.refresh(s.student_id, s.conn_id, s.online && s.sharing)
      }),
      rt.on('student_state', (m) => {
        const s: LiveState = m.state
        setLive((prev) => {
          const old = prev[s.student_id]
          if (old && old.online !== s.online) addFeed('join', `${nameOf(s.student_id)} ${s.online ? '접속' : '접속 끊김'}`)
          if (old && old.sharing && !s.sharing && s.online) addFeed('share', `${nameOf(s.student_id)} 화면 공유 중지`)
          return { ...prev, [s.student_id]: s }
        })
        v.refresh(s.student_id, s.conn_id, s.online && s.sharing)
      }),
      rt.on('participants_changed', (m) => {
        softReload()
        if (m.pending) {
          addFeed('join', `${m.name} 입장 승인 요청`)
          toast(`${m.name} 학생이 입장 승인을 기다립니다.`)
        }
      }),
      rt.on('question_new', (m) => {
        questions.setData((q) => [m.question, ...(q || []).filter((x) => x.id !== m.question.id)])
        addFeed('question', `${m.question.student_name}: ${m.question.messages[0]?.body.slice(0, 60)}`)
        softReload()
      }),
      rt.on('question_update', (m) => {
        questions.setData((q) => (q || []).map((x) => (x.id === m.question.id ? m.question : x)))
        if (m.new_message) addFeed('question', `${m.question.student_name} 추가 질문`)
        softReload()
      }),
      rt.on('safety_alert', (m) => {
        addFeed('safety', `${m.name}: ${m.label} 요청 차단`, m.severity)
        toast(`안전 알림 — ${m.name}: ${m.label}`, m.severity === 'high')
      }),
      rt.on('ai_usage', () => softReload()),
      rt.on('submission', (m) => {
        addFeed('info', `${m.name}: '${m.title}' 결과물 제출`)
        toast(`${m.name} 학생이 '${m.title}'을(를) 제출했습니다.`)
      }),
      rt.on('project_update', (m) => {
        if (m.deployed) addFeed('info', `'${m.project.title}' 배포 완료`)
        if (m.deploy_failed) addFeed('info', `'${m.project.title}' 배포 실패`)
      }),
      rt.on('fatal', (m) => toast(m.reason, true)),
      rt.on('session_ended', () => {
        sess.reload()
      }),
    ]
    rt.connect()
    return () => {
      offs.forEach((f) => f())
      v.dispose()
      rt.close()
      rtRef.current = null
      viewerRef.current = null
      setViewer(null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sid, status])

  const partMap = useMemo(() => Object.fromEntries((parts.data || []).map((p) => [p.student_id, p])), [parts.data])
  const nameRef = useRef(partMap)
  nameRef.current = partMap
  const nameOf = (id: number) => nameRef.current[id]?.name || `학생#${id}`

  const s = sess.data
  if (sess.error) return <TeacherShell><div className="page"><Alert kind="danger">{sess.error}</Alert></div></TeacherShell>
  if (!s) return <TeacherShell><div className="page">불러오는 중…</div></TeacherShell>
  if (s.status === 'ended') return <Navigate to={`/teacher/sessions/${sid}/result`} replace />

  const roster = (parts.data || []).filter((p) => ['approved', 'invited', 'left'].includes(p.status))
  const pending = (parts.data || []).filter((p) => p.status === 'pending')
  const onlineCount = roster.filter((p) => live[p.student_id]?.online).length
  const sharingCount = roster.filter((p) => live[p.student_id]?.online && live[p.student_id]?.sharing).length
  const openQ = (questions.data || []).filter((q) => q.status !== 'answered').length
  const shown = roster.filter((p) => {
    const l = live[p.student_id]
    if (filter === 'online') return l?.online
    if (filter === 'sharing') return l?.online && l?.sharing
    if (filter === 'offline') return !l?.online
    if (filter === 'question') return p.open_questions > 0
    return true
  })
  const elapsed = s.started_at ? Math.floor((now - new Date(s.started_at).getTime()) / 1000) : null
  const isOwner = s.my_role === 'owner'

  const startSession = () => run(() => post(`/api/teacher/sessions/${sid}/start`), '수업을 시작했습니다.').then(() => (sess.reload(), window.dispatchEvent(new Event('sessions:changed'))))
  const endSession = () => {
    if (!confirm('수업을 종료할까요? 모든 학생이 퇴장 처리되고 화면 공유·실시간 연결·참여 코드가 폐기됩니다.')) return
    run(() => post(`/api/teacher/sessions/${sid}/end`), '수업을 종료했습니다.').then(() => {
      window.dispatchEvent(new Event('sessions:changed'))
      nav(`/teacher/sessions/${sid}/result`)
    })
  }
  const toggleAI = () => run(() => post(`/api/teacher/sessions/${sid}/ai`, { enabled: !s.settings.ai_enabled }), s.settings.ai_enabled ? '모든 학생의 AI 사용을 멈췄습니다.' : 'AI 사용을 다시 허용했습니다.').then(() => sess.reload())

  return (
    <TeacherShell>
      <div className="control">
        <div className="control-main">
          <div className="control-head">
            <div className="row-wrap" style={{ gap: 12 }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="row" style={{ gap: 8 }}>
                  <Badge kind={s.status === 'live' ? 'danger' : 'info'}>
                    {s.status === 'live' && <span className="dot dot-live" />} {STATUS_LABEL[s.status]}
                  </Badge>
                  {s.status === 'live' && <span className="mono muted">{duration(elapsed)}</span>}
                  <RtBadge status={rtStatus} note={rtNote} live={s.status === 'live'} />
                  {!s.settings.ai_enabled && <Badge kind="warning">AI 전체 중지됨</Badge>}
                </div>
                <h1 className="ellipsis" style={{ marginTop: 4 }}>
                  {s.title}
                </h1>
                <div className="small muted">
                  {s.school_name} · {s.staff.map((x: any) => `${x.name}${x.role === 'assistant' ? '(보조)' : ''}`).join(', ')}
                </div>
              </div>
              {s.join_code && (
                <div className="card" style={{ padding: '6px 14px', textAlign: 'center' }}>
                  <div className="tiny muted">참여 코드</div>
                  <div className="row" style={{ gap: 6 }}>
                    <span className="join-code">{s.join_code}</span>
                    <button className="btn btn-ghost btn-icon btn-sm" title="복사" onClick={() => navigator.clipboard?.writeText(s.join_code).then(() => toast('복사했습니다.'))}>
                      <Copy size={14} />
                    </button>
                    {isOwner && (
                      <button className="btn btn-ghost btn-icon btn-sm" title="코드 새로 만들기(이전 코드 무효)" onClick={() => confirm('새 코드를 만들까요? 이전 코드는 더 이상 쓸 수 없습니다.') && run(() => post(`/api/teacher/sessions/${sid}/regenerate-code`), '새 코드를 만들었습니다.').then(sess.reload)}>
                        <RefreshCw size={14} />
                      </button>
                    )}
                  </div>
                </div>
              )}
              <div className="row-wrap">
                {s.status === 'scheduled' && isOwner && (
                  <button className="btn btn-primary" onClick={startSession} disabled={busy}>
                    <Play size={15} /> 수업 시작
                  </button>
                )}
                {s.status === 'live' && (
                  <button className={`btn ${s.settings.ai_enabled ? '' : 'btn-primary'}`} onClick={toggleAI} disabled={busy}>
                    {s.settings.ai_enabled ? <Pause size={15} /> : <Play size={15} />} {s.settings.ai_enabled ? 'AI 전체 멈춤' : 'AI 다시 허용'}
                  </button>
                )}
                <button className="btn" onClick={() => nav(`/teacher/sessions/${sid}/projects`)}>
                  <FolderKanban size={15} /> 프로젝트·결과물
                </button>
                {isOwner && (
                  <button className="btn btn-icon" title="수업 설정" onClick={() => setShowSettings(true)}>
                    <Settings size={16} />
                  </button>
                )}
                {s.status === 'live' && isOwner && (
                  <button className="btn btn-danger" onClick={endSession} disabled={busy}>
                    <Square size={14} /> 수업 종료
                  </button>
                )}
              </div>
            </div>
            <div className="control-stats">
              <MiniStat label="참여 학생" value={roster.length} />
              <MiniStat label="접속 중" value={onlineCount} />
              <MiniStat label="미접속" value={roster.length - onlineCount} />
              <MiniStat label="화면 공유 중" value={sharingCount} />
              <MiniStat label="미답변 질문" value={openQ} warn={openQ > 0} />
            </div>
          </div>
          {s.status === 'scheduled' && (
            <div style={{ padding: '12px 20px 0' }}>
              <Alert kind="info">아직 시작 전입니다. '수업 시작'을 누르면 학생이 참여 코드로 들어와 화면 공유와 AI 실습을 할 수 있습니다.</Alert>
            </div>
          )}
          <div className="control-toolbar">
            <div className="row-wrap" style={{ gap: 4 }}>
              {(
                [
                  ['all', `전체 ${roster.length}`],
                  ['online', `접속 ${onlineCount}`],
                  ['sharing', `공유 ${sharingCount}`],
                  ['question', '질문'],
                  ['offline', `미접속 ${roster.length - onlineCount}`],
                ] as const
              ).map(([k, l]) => (
                <button key={k} className={`btn btn-sm ${filter === k ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setFilter(k)}>
                  {l}
                </button>
              ))}
            </div>
            <span className="spacer" />
            {pending.length > 0 && (
              <button className="btn btn-sm" style={{ borderColor: 'var(--warning)', color: 'var(--warning)' }} onClick={() => setShowApprovals(true)}>
                <UserCheck size={14} /> 입장 승인 {pending.length}
              </button>
            )}
            <label className="row small muted" title="화면 크기">
              <Eye size={14} />
              <input type="range" min={180} max={420} step={20} value={tileSize} onChange={(e) => setTileSize(+e.target.value)} />
            </label>
          </div>
          <div className="control-grid-wrap">
            {s.settings.screen_share_policy === 'off' && <Alert kind="info">이 수업은 화면 공유를 쓰지 않습니다. 접속·AI·질문 상태만 표시됩니다.</Alert>}
            {shown.length ? (
              <div className="screen-grid" style={{ ['--tile-min' as any]: `${tileSize}px`, marginTop: s.settings.screen_share_policy === 'off' ? 12 : 0 }}>
                {shown.map((p) => (
                  <StudentTile key={p.student_id} p={p} live={live[p.student_id]} viewer={viewer} selected={focus === p.student_id} focused={focus === p.student_id} onOpen={() => setFocus(p.student_id)} />
                ))}
              </div>
            ) : (
              <Empty icon={<Users size={22} />}>{roster.length ? '조건에 맞는 학생이 없습니다.' : '아직 참여 학생이 없습니다. 학생에게 참여 코드를 알려 주세요.'}</Empty>
            )}
          </div>
        </div>
        <aside className="side-panel">
          <Tabs
            tabs={[
              { id: 'questions', label: <span className="row" style={{ gap: 4 }}><MessageCircleQuestion size={14} />질문{openQ ? <Badge kind="warning">{openQ}</Badge> : null}</span> },
              { id: 'notice', label: <span className="row" style={{ gap: 4 }}><Megaphone size={14} />공지</span> },
              { id: 'assign', label: '과제' },
              { id: 'ai', label: <span className="row" style={{ gap: 4 }}><Bot size={14} />AI</span> },
              { id: 'alerts', label: <span className="row" style={{ gap: 4 }}><Bell size={14} />{feed.some((f) => f.kind === 'safety') ? <span className="dot dot-live" /> : null}</span> },
            ]}
            value={panel}
            onChange={setPanel}
          />
          <div className="side-scroll">
            {panel === 'questions' && <QuestionsPanel questions={questions.data || []} reload={questions.reload} />}
            {panel === 'notice' && <NoticePanel sid={sid} roster={roster} />}
            {panel === 'assign' && <AssignPanel sid={sid} roster={roster} />}
            {panel === 'ai' && <AIPanel s={s} roster={roster} live={live} onOpen={setFocus} />}
            {panel === 'alerts' && <FeedPanel feed={feed} />}
          </div>
        </aside>
      </div>
      {focus != null && partMap[focus] && (
        <FocusModal
          sid={sid}
          p={partMap[focus]}
          live={live[focus]}
          viewer={viewer}
          rt={rtRef.current}
          teacherCanView={s.teacher_can_view_ai}
          questions={(questions.data || []).filter((q) => q.student_id === focus)}
          onChanged={() => (parts.reload(), questions.reload())}
          onClose={() => setFocus(null)}
        />
      )}
      {showApprovals && <Approvals pending={pending} onClose={() => setShowApprovals(false)} onChanged={parts.reload} />}
      {showSettings && <SettingsModal s={s} onClose={() => setShowSettings(false)} onSaved={() => (sess.reload(), setShowSettings(false))} />}
    </TeacherShell>
  )
}

function MiniStat({ label, value, warn }: { label: string; value: number; warn?: boolean }) {
  return (
    <div className="mini-stat" style={warn ? { borderColor: 'var(--warning)' } : undefined}>
      <b style={warn ? { color: 'var(--warning)' } : undefined}>{num(value)}</b>
      <span>{label}</span>
    </div>
  )
}

function RtBadge({ status, note, live }: { status: RtStatus; note: string; live: boolean }) {
  if (!live) return null
  if (status === 'open') return <Badge kind="success"><Wifi size={12} /> 실시간 연결됨</Badge>
  if (status === 'closed') return <Badge kind="danger" ><WifiOff size={12} /> {note || '연결 끊김'}</Badge>
  return <Badge kind="warning"><WifiOff size={12} /> {status === 'reconnecting' ? '다시 연결 중…' : '연결 중…'}</Badge>
}

// ── 학생 카드(보이는 카드만 화면 스트림을 구독) ──

function useStream(viewer: TeacherViewer | null, studentId: number) {
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [stats, setStats] = useState<StreamStats | undefined>()
  useEffect(() => {
    if (!viewer) return
    const upd = () => {
      setStream(viewer.streamOf(studentId))
      setStats(viewer.stats.get(studentId))
    }
    upd()
    return viewer.subscribe(upd)
  }, [viewer, studentId])
  return { stream, stats }
}

function Video({ stream }: { stream: MediaStream | null }) {
  const ref = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    if (ref.current && ref.current.srcObject !== stream) ref.current.srcObject = stream
  }, [stream])
  return <video ref={ref} autoPlay muted playsInline />
}

const StudentTile = memo(function StudentTile({ p, live, viewer, selected, focused, onOpen }: { p: any; live?: LiveState; viewer: TeacherViewer | null; selected: boolean; focused: boolean; onOpen: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const [visible, setVisible] = useState(false)
  const { stream, stats } = useStream(viewer, p.student_id)
  const canWatch = !!(live?.online && live?.sharing)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting), { rootMargin: '120px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  // 화면에 보이는 카드만 구독, 안 보이게 되면 2초 뒤 구독 해제(스크롤 중 깜빡임 방지)
  useEffect(() => {
    if (!viewer || focused) return
    if (visible && canWatch) {
      viewer.watch(p.student_id, 'thumb')
      return
    }
    const t = window.setTimeout(() => viewer.unwatch(p.student_id), visible ? 0 : 2000)
    return () => window.clearTimeout(t)
  }, [viewer, visible, canWatch, focused, p.student_id])

  const online = live?.online
  let screen: React.ReactNode
  // 이번 수업에서 한 번이라도 실시간 연결된 학생이면 실시간 상태를 우선한다
  if (!online) screen = <span>{p.status === 'left' ? '퇴장함' : live ? '접속 끊김' : p.status === 'invited' ? '아직 입장하지 않음' : '접속 끊김'}</span>
  else if (!live?.sharing) screen = <span className="col" style={{ alignItems: 'center', gap: 4 }}><MonitorOff size={20} />화면 공유 안 함</span>
  else if (!stream) screen = <span className="col" style={{ alignItems: 'center', gap: 6 }}><span className="spinner" />{visible ? '화면 연결 중…' : ''}</span>
  else screen = <Video stream={stream} />

  return (
    <div ref={ref} className={`tile ${selected ? 'selected' : ''} ${p.open_questions ? 'has-question' : ''}`} onClick={onOpen}>
      <div className="tile-screen">
        {screen}
        <div className="overlay">
          <span>{live?.sharing && online ? <span className="badge"><MonitorUp size={11} /> {live.surface === 'monitor' ? '전체 화면' : live.surface === 'window' ? '창' : live.surface === 'browser' ? '탭' : '공유 중'}</span> : null}</span>
          <span className="row" style={{ gap: 4 }}>
            {stats?.state === 'disconnected' && <span className="badge" style={{ background: 'var(--danger)' }}>연결 불안정</span>}
            {stats?.fps != null && stream && stats.state !== 'disconnected' && <span className="badge">{Math.round(stats.fps)}fps{stats.relay ? ' · 릴레이' : ''}</span>}
            {p.open_questions > 0 && <span className="badge" style={{ background: 'var(--warning)' }}><Hand size={11} /> {p.open_questions}</span>}
          </span>
        </div>
      </div>
      <div className="tile-body">
        <div className="tile-name">
          <span className={`dot ${online ? 'dot-on' : 'dot-off'}`} />
          <span className="ellipsis">{p.name}</span>
          <span className="tiny muted">{p.student_number}</span>
        </div>
        <div className="tile-meta">
          {live?.ai_busy ? <Badge kind="accent"><Bot size={11} /> AI 답변 중</Badge> : p.ai_messages ? <span><Bot size={11} /> AI {p.ai_messages}회</span> : <span>AI 미사용</span>}
          {p.ai_paused && <Badge kind="warning">AI 중지</Badge>}
          {online && live && !live.tab_visible && <Badge>다른 탭</Badge>}
          {online && <span style={{ marginLeft: 'auto' }}>{ago(live?.last_activity)}</span>}
          {!p.notice_ack && p.status === 'approved' && <Badge kind="warning">안내 미확인</Badge>}
        </div>
      </div>
    </div>
  )
})

// ── 학생 확대 보기 ──

function FocusModal({ sid, p, live, viewer, rt, teacherCanView, questions, onChanged, onClose }: { sid: number; p: any; live?: LiveState; viewer: TeacherViewer | null; rt: RealtimeClient | null; teacherCanView: boolean; questions: any[]; onChanged: () => void; onClose: () => void }) {
  const { stream, stats } = useStream(viewer, p.student_id)
  const { run, busy } = useAction()
  const [msg, setMsg] = useState('')
  const [convs, setConvs] = useState<any[] | null>(null)
  const canWatch = !!(live?.online && live?.sharing)
  useEffect(() => {
    if (!viewer || !canWatch) return
    viewer.watch(p.student_id, 'focus')
    return () => {
      if (viewer.isWanted(p.student_id)) viewer.watch(p.student_id, 'thumb')
    }
  }, [viewer, canWatch, p.student_id])
  const loadConvs = () => run(() => get<any[]>(`/api/teacher/sessions/${sid}/students/${p.student_id}/conversations`)).then((r) => r && setConvs(r))
  return (
    <Modal title={<span className="row">{p.name} <span className="small muted">{p.student_number}</span> <Badge kind={live?.online ? 'success' : undefined}>{live?.online ? '접속 중' : '미접속'}</Badge></span>} wide onClose={onClose}>
      <div className="focus-view" style={{ margin: '0 -18px -16px' }}>
        <div className="focus-screen">
          {canWatch && stream ? <Video stream={stream} /> : <span className="muted">{!live?.online ? '학생이 접속하지 않았습니다.' : !live?.sharing ? '학생이 화면을 공유하지 않고 있습니다.' : '화면 연결 중…'}</span>}
          {stats && stream && (
            <div style={{ position: 'absolute', bottom: 8, left: 8 }} className="badge">
              {stats.width}×{stats.height} · {Math.round(stats.fps || 0)}fps · 지연 {stats.rttMs ?? '-'}ms · 손실 {stats.lossPct ?? 0}%{stats.relay ? ' · TURN 릴레이' : ''}
            </div>
          )}
        </div>
        <div className="focus-side">
          <div className="col small">
            <div className="row"><span className="muted" style={{ flex: 1 }}>참여 상태</span>{STATUS_LABEL[p.status]}</div>
            <div className="row"><span className="muted" style={{ flex: 1 }}>입장</span>{fmtTime(p.joined_at)}</div>
            <div className="row"><span className="muted" style={{ flex: 1 }}>최근 활동</span>{ago(live?.last_activity)}</div>
            <div className="row"><span className="muted" style={{ flex: 1 }}>네트워크 지연(서버)</span>{live?.rtt_ms != null ? `${live.rtt_ms}ms` : '-'}</div>
          </div>
          {live?.online && !live.sharing && (
            <button className="btn btn-sm" onClick={() => rt?.send({ type: 'request_share', student_id: p.student_id })}>
              <MonitorUp size={14} /> 화면 공유 요청 보내기
            </button>
          )}
          <div className="divider" />
          <b className="row"><Bot size={15} /> AI 사용</b>
          <div className="small">질문 {p.ai_messages}회 · 토큰 {num(p.ai_tokens)} · {usd(p.ai_cost_usd)}</div>
          <div className="row-wrap">
            <button className="btn btn-sm" disabled={busy} onClick={() => run(() => post(`/api/teacher/participants/${p.participant_id}/ai`, { ai_paused: !p.ai_paused }), p.ai_paused ? 'AI 사용을 다시 허용했습니다.' : '이 학생의 AI 사용을 멈췄습니다.').then(onChanged)}>
              {p.ai_paused ? <Play size={13} /> : <Pause size={13} />} {p.ai_paused ? 'AI 재개' : 'AI 중지'}
            </button>
            <button className="btn btn-sm" disabled={busy} onClick={() => run(() => post(`/api/teacher/participants/${p.participant_id}/ai`, { ai_extra_messages: p.ai_extra_messages + 10 }), '질문 10회를 더 주었습니다.').then(onChanged)}>
              <Plus size={13} /> 질문 10회 추가
            </button>
            {teacherCanView && (
              <button className="btn btn-sm" onClick={loadConvs}>
                대화 보기
              </button>
            )}
          </div>
          {convs && (
            <div className="col" style={{ gap: 8 }}>
              <Alert kind="info">대화 열람은 학교 정책에 따라 학생에게 미리 안내되었고, 열람 기록이 남습니다.</Alert>
              {!convs.length && <span className="muted small">대화가 없습니다.</span>}
              {convs.map((c) => (
                <details key={c.id} className="card card-pad">
                  <summary className="small" style={{ cursor: 'pointer' }}>{c.title} ({c.messages.length})</summary>
                  <div className="col" style={{ marginTop: 8 }}>
                    {c.messages.map((m: any, i: number) => (
                      <div key={i} className={`bubble ${m.role === 'user' ? '' : 'me'}`}>
                        {m.role === 'assistant' ? <Markdown text={m.content} /> : m.content}
                      </div>
                    ))}
                  </div>
                </details>
              ))}
            </div>
          )}
          <div className="divider" />
          <b className="row"><MessageCircleQuestion size={15} /> 질문</b>
          {!questions.length && <span className="muted small">질문이 없습니다.</span>}
          {questions.map((q) => (
            <QuestionItem key={q.id} q={q} onChanged={onChanged} compact />
          ))}
          <div className="divider" />
          <b className="row"><Megaphone size={15} /> 개별 안내</b>
          <textarea className="textarea" rows={2} placeholder="이 학생에게만 보이는 안내" value={msg} onChange={(e) => setMsg(e.target.value)} />
          <button className="btn btn-sm" disabled={!msg.trim() || busy} onClick={() => run(() => post(`/api/teacher/sessions/${sid}/announcements`, { body: msg, target_student_id: p.student_id }), '보냈습니다.').then(() => setMsg(''))}>
            <Send size={13} /> 보내기
          </button>
          <div className="divider" />
          <button className="btn btn-sm btn-danger" onClick={() => confirm(`${p.name} 학생을 수업에서 내보낼까요? 화면 공유와 연결이 끊깁니다.`) && run(() => post(`/api/teacher/participants/${p.participant_id}/status`, { action: 'remove' }), '내보냈습니다.').then(() => (onChanged(), onClose()))}>
            수업에서 내보내기
          </button>
        </div>
      </div>
    </Modal>
  )
}

// ── 질문 ──

function QuestionItem({ q, onChanged, compact }: { q: any; onChanged: () => void; compact?: boolean }) {
  const [reply, setReply] = useState('')
  const { run, busy } = useAction()
  const send = () => reply.trim() && run(() => post(`/api/teacher/questions/${q.id}/messages`, { body: reply })).then((r) => r && (setReply(''), onChanged()))
  return (
    <div className={`q-item ${q.status}`}>
      <div className="row">
        {!compact && <b>{q.student_name}</b>}
        {!compact && <span className="tiny muted">{q.student_number}</span>}
        <span className="spacer" />
        <Badge kind={q.status === 'open' ? 'warning' : q.status === 'in_progress' ? 'info' : 'success'}>{STATUS_LABEL[q.status]}</Badge>
        <span className="tiny muted">{ago(q.updated_at)}</span>
      </div>
      {q.messages.map((m: any) => (
        <div key={m.id} className={`bubble ${m.author_role === 'teacher' ? 'me' : ''}`}>
          {m.author_role === 'teacher' && <div className="tiny" style={{ fontWeight: 600 }}>{m.author_name}</div>}
          {m.body}
        </div>
      ))}
      <div className="row">
        <input className="input" style={{ height: 32 }} placeholder="답변 입력 후 Enter" value={reply} onChange={(e) => setReply(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && send()} />
        <button className="btn btn-sm btn-primary btn-icon" disabled={busy || !reply.trim()} onClick={send} title="답변">
          <Send size={13} />
        </button>
      </div>
      <div className="row" style={{ gap: 4 }}>
        {q.status !== 'in_progress' && q.status !== 'answered' && (
          <button className="btn btn-sm btn-ghost" onClick={() => run(() => patch(`/api/teacher/questions/${q.id}`, { status: 'in_progress' })).then(onChanged)}>
            확인 중으로
          </button>
        )}
        {q.status !== 'answered' && (
          <button className="btn btn-sm btn-ghost" onClick={() => run(() => patch(`/api/teacher/questions/${q.id}`, { status: 'answered' })).then(onChanged)}>
            답변 완료로
          </button>
        )}
        {q.status === 'answered' && (
          <button className="btn btn-sm btn-ghost" onClick={() => run(() => patch(`/api/teacher/questions/${q.id}`, { status: 'open' })).then(onChanged)}>
            다시 열기
          </button>
        )}
      </div>
    </div>
  )
}

function QuestionsPanel({ questions, reload }: { questions: any[]; reload: () => void }) {
  const [only, setOnly] = useState(true)
  const list = questions.filter((q) => !only || q.status !== 'answered')
  return (
    <>
      <div className="row">
        <label className="check small">
          <input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> 미답변만
        </label>
        <span className="spacer" />
        <span className="small muted">전체 {questions.length}</span>
      </div>
      {list.length ? list.map((q) => <QuestionItem key={q.id} q={q} onChanged={reload} />) : <Empty icon={<MessageCircleQuestion size={20} />}>{only ? '미답변 질문이 없습니다.' : '질문이 없습니다.'}</Empty>}
    </>
  )
}

// ── 공지 ──

function NoticePanel({ sid, roster }: { sid: number; roster: any[] }) {
  const list = useLoad(() => get<any[]>(`/api/teacher/sessions/${sid}/announcements`), [sid])
  const [body, setBody] = useState('')
  const [link, setLink] = useState('')
  const [target, setTarget] = useState('')
  const { run, busy } = useAction()
  const send = () =>
    run(() => post(`/api/teacher/sessions/${sid}/announcements`, { body, links: link.trim() ? [{ title: link.trim(), url: link.trim() }] : [], target_student_id: target ? +target : null }), '공지를 보냈습니다.').then((r) => r && (setBody(''), setLink(''), list.reload()))
  return (
    <>
      <div className="card card-pad col">
        <textarea className="textarea" rows={3} placeholder="학생 화면에 바로 보이는 공지" value={body} onChange={(e) => setBody(e.target.value)} />
        <input className="input" placeholder="링크(선택, https://…)" value={link} onChange={(e) => setLink(e.target.value)} />
        <div className="row">
          <select className="select" value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">전체 학생</option>
            {roster.map((p) => (
              <option key={p.student_id} value={p.student_id}>
                {p.name}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" disabled={busy || !body.trim()} onClick={send}>
            보내기
          </button>
        </div>
      </div>
      {list.data?.map((a) => (
        <div key={a.id} className="q-item">
          <div className="row">
            <Badge kind={a.target_student_id ? 'info' : 'accent'}>{a.target_student_id ? `개별: ${a.target_name || ''}` : '전체'}</Badge>
            <span className="spacer" />
            <span className="tiny muted">{fmtTime(a.created_at)}</span>
            <button className="btn btn-ghost btn-sm btn-icon" onClick={() => run(() => del(`/api/teacher/announcements/${a.id}`)).then(list.reload)}>
              <X size={13} />
            </button>
          </div>
          <div style={{ whiteSpace: 'pre-wrap' }}>{a.body}</div>
          {a.links?.map((l: any, i: number) => (
            <a key={i} href={l.url} target="_blank" rel="noopener noreferrer" className="small">
              {l.title}
            </a>
          ))}
        </div>
      ))}
    </>
  )
}

// ── 과제·자료 ──

function AssignPanel({ sid, roster }: { sid: number; roster: any[] }) {
  const list = useLoad(() => get<any[]>(`/api/teacher/sessions/${sid}/assignments`), [sid])
  const [edit, setEdit] = useState<any>(null)
  const { run } = useAction()
  const upload = async (aid: number, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('assignment_id', String(aid))
    await run(() => api(`/api/files/sessions/${sid}/attachments`, { form: fd }), '파일을 올렸습니다.')
    list.reload()
  }
  return (
    <>
      <button className="btn" onClick={() => setEdit({ title: '', body: '', steps: [], links: [], target_student_id: null, published: true })}>
        <Plus size={14} /> 과제·실습 안내 추가
      </button>
      {list.data?.map((a) => (
        <div key={a.id} className="q-item">
          <div className="row">
            <b style={{ flex: 1 }}>{a.title}</b>
            {!a.published && <Badge>숨김</Badge>}
            {a.target_student_id && <Badge kind="info">개별</Badge>}
            <button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...a })}>
              수정
            </button>
          </div>
          {a.steps?.length > 0 && <div className="small muted">{a.steps.length}단계</div>}
          {a.attachments.map((f: any) => (
            <div key={f.id} className="row small">
              <Paperclip size={12} />
              <a href={`/api/files/attachments/${f.id}`}>{f.filename}</a>
              <span className="spacer" />
              <button className="btn btn-ghost btn-sm btn-icon" onClick={() => run(() => del(`/api/teacher/attachments/${f.id}`)).then(list.reload)}>
                <Trash2 size={12} />
              </button>
            </div>
          ))}
          <label className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }}>
            <Upload size={13} /> 자료 첨부
            <input type="file" hidden onChange={(e) => e.target.files?.[0] && upload(a.id, e.target.files[0])} />
          </label>
        </div>
      ))}
      {list.data && !list.data.length && <Empty>과제가 없습니다.</Empty>}
      {edit && (
        <Modal
          title={edit.id ? '과제 수정' : '과제 추가'}
          onClose={() => setEdit(null)}
          footer={
            <>
              {edit.id && (
                <button className="btn btn-danger" onClick={() => confirm('과제를 삭제할까요?') && run(() => del(`/api/teacher/assignments/${edit.id}`)).then(() => (setEdit(null), list.reload()))}>
                  삭제
                </button>
              )}
              <span className="spacer" />
              <button
                className="btn btn-primary"
                onClick={() => {
                  const body = {
                    title: edit.title,
                    body: edit.body,
                    steps: (typeof edit.steps === 'string' ? edit.steps.split('\n') : edit.steps).map((x: string) => x.trim()).filter(Boolean),
                    links: (typeof edit.linksText === 'string' ? edit.linksText.split('\n').map((x: string) => x.trim()).filter(Boolean).map((u: string) => ({ title: u, url: u })) : edit.links) || [],
                    target_student_id: edit.target_student_id ? +edit.target_student_id : null,
                    published: edit.published,
                  }
                  run(() => (edit.id ? put(`/api/teacher/assignments/${edit.id}`, body) : post(`/api/teacher/sessions/${sid}/assignments`, body)), '저장했습니다. 학생 화면에 바로 반영됩니다.').then((r) => r && (setEdit(null), list.reload()))
                }}
              >
                저장
              </button>
            </>
          }
        >
          <Field label="제목">
            <input className="input" value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} />
          </Field>
          <Field label="설명(마크다운)">
            <textarea className="textarea" rows={4} value={edit.body || ''} onChange={(e) => setEdit({ ...edit, body: e.target.value })} />
          </Field>
          <Field label="실습 단계(한 줄에 하나)">
            <textarea className="textarea" rows={4} value={typeof edit.steps === 'string' ? edit.steps : edit.steps.join('\n')} onChange={(e) => setEdit({ ...edit, steps: e.target.value })} />
          </Field>
          <Field label="참고 링크(한 줄에 하나)">
            <textarea className="textarea" rows={2} value={edit.linksText ?? (edit.links || []).map((l: any) => l.url).join('\n')} onChange={(e) => setEdit({ ...edit, linksText: e.target.value })} />
          </Field>
          <div className="row">
            <select className="select" value={edit.target_student_id || ''} onChange={(e) => setEdit({ ...edit, target_student_id: e.target.value })}>
              <option value="">전체 학생</option>
              {roster.map((p) => (
                <option key={p.student_id} value={p.student_id}>
                  {p.name}에게만
                </option>
              ))}
            </select>
            <label className="check small nowrap">
              <input type="checkbox" checked={edit.published} onChange={(e) => setEdit({ ...edit, published: e.target.checked })} /> 학생에게 보이기
            </label>
          </div>
        </Modal>
      )}
    </>
  )
}

// ── AI 현황 ──

function AIPanel({ s, roster, live, onOpen }: { s: any; roster: any[]; live: Record<number, LiveState>; onOpen: (id: number) => void }) {
  const budget = s.settings.ai_session_budget_usd
  const spent = roster.reduce((a, p) => a + (p.ai_cost_usd || 0), 0)
  const sorted = [...roster].sort((a, b) => b.ai_messages - a.ai_messages)
  const busy = roster.filter((p) => live[p.student_id]?.ai_busy).length
  return (
    <>
      <div className="card card-pad col">
        <div className="row">
          <b style={{ flex: 1 }}>수업 AI 예산</b>
          <span className="small">
            {usd(spent)} / {budget ? usd(budget, 2) : '무제한'}
          </span>
        </div>
        {budget > 0 && (
          <div className="progress">
            <i style={{ width: `${Math.min(100, (spent / budget) * 100)}%`, background: spent / budget > 0.9 ? 'var(--danger)' : undefined }} />
          </div>
        )}
        <div className="small muted">
          지금 답변 받는 학생 {busy}명 · 학생별 한도 {s.settings.ai_max_messages_per_student || '∞'}회 / {s.settings.ai_max_tokens_per_student ? num(s.settings.ai_max_tokens_per_student) : '∞'} 토큰
        </div>
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>학생</th>
            <th className="num">질문</th>
            <th className="num">토큰</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {sorted.map((p) => (
            <tr key={p.student_id} style={{ cursor: 'pointer' }} onClick={() => onOpen(p.student_id)}>
              <td>
                {p.name} {live[p.student_id]?.ai_busy && <span className="dot dot-on" />}
              </td>
              <td className="num">{p.ai_messages}</td>
              <td className="num">{num(p.ai_tokens)}</td>
              <td>{p.ai_paused && <Badge kind="warning">중지</Badge>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

function FeedPanel({ feed }: { feed: FeedItem[] }) {
  if (!feed.length) return <Empty icon={<Bell size={20} />}>수업 중 알림이 여기에 쌓입니다.</Empty>
  return (
    <div>
      {feed.map((f) => (
        <div key={f.id} className="alert-feed-item">
          {f.kind === 'safety' ? <ShieldAlert size={14} color="var(--danger)" /> : f.kind === 'question' ? <MessageCircleQuestion size={14} color="var(--warning)" /> : f.kind === 'share' ? <MonitorOff size={14} /> : <Users size={14} />}
          <span style={{ flex: 1 }}>{f.text}</span>
          <span className="tiny muted nowrap">{fmtTime(new Date(f.at).toISOString())}</span>
        </div>
      ))}
    </div>
  )
}

function Approvals({ pending, onClose, onChanged }: { pending: any[]; onClose: () => void; onChanged: () => void }) {
  const { run, busy } = useAction()
  const act = (pid: number, action: string) => run(() => post(`/api/teacher/participants/${pid}/status`, { action })).then(onChanged)
  return (
    <Modal title="입장 승인 대기" onClose={onClose}>
      {pending.map((p) => (
        <div key={p.participant_id} className="row">
          <b>{p.name}</b>
          <span className="small muted">{p.student_number}</span>
          <span className="spacer" />
          <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => act(p.participant_id, 'approve')}>
            승인
          </button>
          <button className="btn btn-sm" disabled={busy} onClick={() => act(p.participant_id, 'reject')}>
            거절
          </button>
        </div>
      ))}
      {!pending.length && <Empty>대기 중인 학생이 없습니다.</Empty>}
    </Modal>
  )
}

function SettingsModal({ s, onClose, onSaved }: { s: any; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState<any>({ title: s.title, ...s.settings })
  const { run, busy } = useAction()
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v }))
  return (
    <Modal
      title="수업 설정"
      wide
      onClose={onClose}
      footer={
        <button className="btn btn-primary" disabled={busy} onClick={() => run(() => patch(`/api/teacher/sessions/${s.id}`, { ...f, ai_default_model_id: f.ai_default_model_id ? +f.ai_default_model_id : null, ai_advisor_model_id: f.ai_advisor_model_id ? +f.ai_advisor_model_id : null }), '저장했습니다. 학생에게 바로 적용됩니다.').then((r) => r && onSaved())}>
          저장
        </button>
      }
    >
      <div className="grid grid-2">
        <Field label="수업명">
          <input className="input" value={f.title} onChange={(e) => set('title', e.target.value)} />
        </Field>
        <Field label="명단에 없는 학생 입장">
          <select className="select" value={f.join_policy} onChange={(e) => set('join_policy', e.target.value)}>
            <option value="approval">교사 승인</option>
            <option value="open">바로 입장</option>
            <option value="roster_only">입장 불가</option>
          </select>
        </Field>
        <Field label="화면 공유">
          <select className="select" value={f.screen_share_policy} onChange={(e) => set('screen_share_policy', e.target.value)}>
            <option value="required">입장하면 공유 요청</option>
            <option value="optional">학생이 원할 때만</option>
            <option value="off">사용 안 함</option>
          </select>
        </Field>
        <Field label="기본 모델">
          <select className="select" value={f.ai_default_model_id || ''} onChange={(e) => set('ai_default_model_id', e.target.value)}>
            <option value="">자동(가장 저렴한 모델)</option>
            {s.available_models.map((m: any) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <div className="field">
        <span>허용 모델(비우면 모두)</span>
        <div className="row-wrap">
          {s.available_models.map((m: any) => (
            <label key={m.id} className="check small">
              <input type="checkbox" checked={f.ai_allowed_models.includes(m.id)} onChange={(e) => set('ai_allowed_models', e.target.checked ? [...f.ai_allowed_models, m.id] : f.ai_allowed_models.filter((x: number) => x !== m.id))} />
              {m.name}
            </label>
          ))}
        </div>
      </div>
      <div className="grid grid-3">
        <Field label="학생별 최대 질문 수">
          <input className="input" type="number" min={0} value={f.ai_max_messages_per_student} onChange={(e) => set('ai_max_messages_per_student', +e.target.value)} />
        </Field>
        <Field label="학생별 최대 토큰">
          <input className="input" type="number" min={0} value={f.ai_max_tokens_per_student} onChange={(e) => set('ai_max_tokens_per_student', +e.target.value)} />
        </Field>
        <Field label="수업 예산(USD)">
          <input className="input" type="number" min={0} step="0.5" value={f.ai_session_budget_usd} onChange={(e) => set('ai_session_budget_usd', +e.target.value)} />
        </Field>
        <Field label="답변 최대 출력 토큰">
          <input className="input" type="number" min={64} value={f.ai_max_output_tokens} onChange={(e) => set('ai_max_output_tokens', +e.target.value)} />
        </Field>
        <Field label="질문 최대 글자 수">
          <input className="input" type="number" min={50} value={f.ai_max_input_chars} onChange={(e) => set('ai_max_input_chars', +e.target.value)} />
        </Field>
      </div>
      <Field label="AI 수업 지침">
        <textarea className="textarea" rows={3} value={f.ai_instructions || ''} onChange={(e) => set('ai_instructions', e.target.value)} />
      </Field>
      {!!s.available_advisors?.length && (
        <Field label="어려운 질문은 더 똑똑한 모델에게 자문 (실험 기능)" hint="Haiku·Sonnet 이 어렵다고 판단한 질문에서만 자문합니다. 자문 비용은 수업 예산에 포함됩니다.">
          <select className="select" value={f.ai_advisor_model_id || ''} onChange={(e) => set('ai_advisor_model_id', e.target.value)}>
            <option value="">사용 안 함</option>
            {s.available_advisors.map((m: any) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </Field>
      )}
    </Modal>
  )
}
