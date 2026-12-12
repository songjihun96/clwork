import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Bot, ClipboardList, Hand, Megaphone, MessageSquarePlus, MonitorUp, MonitorX, Paperclip, Send, ShieldCheck, Sparkles, Square, Trash2, Wifi, WifiOff, ExternalLink } from 'lucide-react'
import { StudentTop } from './StudentHome'
import StudentProjects from '../components/StudentProjects'
import SiteBuilder from '../components/SiteBuilder'
import { Alert, Badge, Empty, Modal, Tabs, useToast } from '../components/ui'
import { Markdown } from '../components/Markdown'
import { ApiError, del, get, post, streamPost } from '../lib/api'
import { RealtimeClient, type RtStatus } from '../lib/realtime'
import { screenShareSupport, StudentSharer } from '../lib/rtc'
import { ago, fmtTime, num, STATUS_LABEL } from '../lib/format'

interface Msg {
  id?: number
  role: 'user' | 'assistant' | 'notice'
  content: string
  flagged?: string | null
  pending?: boolean
  kind?: 'danger' | 'warning' | 'info'
  advisor?: string // 자문 모델 이름(어려운 질문에서 더 똑똑한 모델에게 확인함)
  advising?: boolean
}

export default function Workspace() {
  const { id } = useParams()
  const sid = Number(id)
  const nav = useNavigate()
  const toast = useToast()
  const [detail, setDetail] = useState<any>(null)
  const [loadErr, setLoadErr] = useState('')
  const [ai, setAi] = useState<any>(null)
  const [questions, setQuestions] = useState<any[]>([])
  const [convs, setConvs] = useState<any[]>([])
  const [conv, setConv] = useState<number | null>(null)
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [side, setSide] = useState<'tasks' | 'questions' | 'chats' | 'projects'>('tasks')
  const [projVersion, setProjVersion] = useState(0)
  const [builder, setBuilder] = useState<{ project: any; conv: number; files: Record<string, string> } | null>(null)
  const [bMsgs, setBMsgs] = useState<Msg[]>([])
  const [rtStatus, setRtStatus] = useState<RtStatus>('connecting')
  const [ended, setEnded] = useState('')
  const [sharing, setSharing] = useState(false)
  const [viewers, setViewers] = useState(0)
  const [shareErr, setShareErr] = useState('')
  const [shareAsk, setShareAsk] = useState('')
  const [unreadAnn, setUnreadAnn] = useState(0)
  const sharerRef = useRef<StudentSharer | null>(null)
  const rtRef = useRef<RealtimeClient | null>(null)

  const loadDetail = useCallback(async () => {
    try {
      setDetail(await get(`/api/student/sessions/${sid}`))
    } catch (e: any) {
      setLoadErr(e.message)
    }
  }, [sid])
  const loadAi = useCallback(() => get(`/api/student/sessions/${sid}/ai/status`).then(setAi).catch(() => {}), [sid])
  const loadQs = useCallback(() => get<any[]>(`/api/student/sessions/${sid}/questions`).then(setQuestions).catch(() => {}), [sid])
  const loadConvs = useCallback(() => get<any[]>(`/api/student/sessions/${sid}/conversations`).then((c) => (setConvs(c), c)).catch(() => [] as any[]), [sid])

  useEffect(() => {
    loadDetail()
  }, [loadDetail])

  const ready = detail && detail.status === 'live' && detail.my_status === 'approved' && detail.notice.acknowledged && !ended
  // 승인 대기 중이면 주기적으로 확인
  useEffect(() => {
    if (!detail || detail.my_status !== 'pending') return
    const t = window.setInterval(loadDetail, 3000)
    return () => window.clearInterval(t)
  }, [detail, loadDetail])

  useEffect(() => {
    if (!ready) return
    loadAi()
    loadQs()
    loadConvs().then((c) => c.length && setConv((x) => x ?? c[0].id))
  }, [ready, loadAi, loadQs, loadConvs])

  // 실시간 연결 + 화면 공유
  useEffect(() => {
    if (!ready) return
    const rt = new RealtimeClient(sid, 'student')
    const sharer = new StudentSharer(rt)
    rtRef.current = rt
    sharerRef.current = sharer
    sharer.onChange = (on, reason) => {
      setSharing(on)
      if (!on && reason === 'browser_stopped') toast('화면 공유가 중지되었습니다.')
    }
    sharer.onViewers = setViewers
    const offs = [
      rt.on('status', (m) => setRtStatus(m.status)),
      rt.on('announcement', (m) => {
        setDetail((d: any) => (d ? { ...d, announcements: [m.announcement, ...d.announcements.filter((a: any) => a.id !== m.announcement.id)] } : d))
        setUnreadAnn((n) => n + 1)
        toast(`선생님 공지: ${m.announcement.body.slice(0, 60)}`)
      }),
      rt.on('announcement_deleted', (m) => setDetail((d: any) => (d ? { ...d, announcements: d.announcements.filter((a: any) => a.id !== m.id) } : d))),
      rt.on('assignments_changed', () => loadDetail()),
      rt.on('question_update', (m) => {
        setQuestions((qs) => qs.map((q) => (q.id === m.question.id ? m.question : q)))
        if (m.question.status === 'answered') toast('선생님이 질문에 답했습니다.')
      }),
      rt.on('ai_status_changed', () => loadAi()),
      rt.on('project_update', (m) => {
        setProjVersion((v) => v + 1)
        setBuilder((b) => (b && b.project.id === m.project.id ? (m.project.status === 'deleted' ? null : { ...b, project: m.project }) : b))
        if (m.expiry_warning) toast(`'${m.project.title}' 사이트가 곧 만료돼요. 필요하면 선생님께 연장을 부탁하세요.`)
        if (m.deployed) toast(`'${m.project.title}' 배포가 끝났어요!`)
        if (m.deploy_failed) toast(`'${m.project.title}' 배포에 실패했어요. 프로젝트 탭에서 이유를 확인하세요.`, true)
      }),
      rt.on('submission_reviewed', (m) => {
        setProjVersion((v) => v + 1)
        toast(m.submission.status === 'revision_requested' ? '선생님이 결과물 수정을 요청했어요.' : '선생님이 결과물을 확인했어요.')
      }),
      rt.on('settings_changed', () => (loadAi(), loadDetail())),
      rt.on('share_requested', (m) => setShareAsk(`${m.by} 선생님이 화면 공유를 요청했습니다.`)),
      rt.on('participation', (m) => m.status !== 'approved' && setEnded(m.status === 'removed' ? '선생님이 수업에서 내보냈습니다.' : '수업 참여가 종료되었습니다.')),
      rt.on('session_ended', () => setEnded('수업이 종료되었습니다. 수고했어요!')),
      rt.on('kicked', (m) => setEnded(m.reason === 'removed' ? '선생님이 수업에서 내보냈습니다.' : '수업에서 나왔습니다.')),
      rt.on('fatal', (m) => m.code === 4009 && setEnded(m.reason)),
    ]
    const onVis = () => rt.send({ type: 'activity', visible: document.visibilityState === 'visible' })
    document.addEventListener('visibilitychange', onVis)
    rt.on('welcome', onVis)
    rt.connect()
    return () => {
      offs.forEach((f) => f())
      document.removeEventListener('visibilitychange', onVis)
      sharer.dispose()
      rt.close()
      sharerRef.current = null
      rtRef.current = null
      setSharing(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, sid])

  const startShare = async () => {
    setShareErr('')
    setShareAsk('')
    try {
      await sharerRef.current?.start()
    } catch (e: any) {
      const name = e?.name
      setShareErr(
        name === 'NotAllowedError'
          ? '화면 공유를 허용하지 않았습니다. 다시 시도하려면 "화면 공유 시작"을 누르고, 공유할 화면을 고른 뒤 "공유"를 누르세요. (주소창 옆 권한 설정에서 막혀 있으면 허용으로 바꿔 주세요.)'
          : name === 'NotFoundError' || name === 'AbortError'
            ? '공유할 화면을 고르지 않았습니다.'
            : e?.message || '화면 공유를 시작하지 못했습니다.',
      )
    }
  }

  if (loadErr)
    return (
      <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
        <StudentTop />
        <div className="page" style={{ maxWidth: 560 }}>
          <Alert kind="danger">{loadErr}</Alert>
          <button className="btn" onClick={() => nav('/student')}>
            처음으로
          </button>
        </div>
      </div>
    )
  if (!detail) return null

  // 수업 밖 상태(대기·종료·나옴)
  const gate = (() => {
    if (ended) return { title: ended, body: '', rejoin: false }
    if (detail.status === 'ended') return { title: '수업이 종료되었습니다.', body: '', rejoin: false }
    if (detail.my_status === 'pending') return { title: '입장 승인을 기다리는 중', body: '선생님이 승인하면 자동으로 수업 화면이 열립니다.', rejoin: false }
    if (detail.my_status === 'left') return { title: '수업에서 나왔습니다.', body: '', rejoin: detail.status === 'live' }
    if (detail.status === 'scheduled') return { title: '수업이 아직 시작되지 않았습니다.', body: '선생님이 수업을 시작하면 이 화면에서 바로 참여할 수 있습니다.', rejoin: false, poll: true }
    return null
  })()
  if (gate)
    return (
      <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
        <StudentTop />
        <div className="page" style={{ maxWidth: 560 }}>
          <div className="card card-pad col" style={{ alignItems: 'center', textAlign: 'center', padding: 32, gap: 12 }}>
            {detail.my_status === 'pending' && <span className="spinner" />}
            <h2>{gate.title}</h2>
            {gate.body && <p className="muted">{gate.body}</p>}
            <p className="small muted">{detail.title}</p>
            <div className="row">
              {gate.rejoin && (
                <button className="btn btn-primary" onClick={() => post(`/api/student/sessions/${sid}/rejoin`).then(() => (setEnded(''), loadDetail()))}>
                  다시 들어가기
                </button>
              )}
              {(gate as any).poll && (
                <button className="btn" onClick={loadDetail}>
                  새로고침
                </button>
              )}
              <button className="btn" onClick={() => nav('/student')}>
                처음으로
              </button>
            </div>
          </div>
        </div>
      </div>
    )

  if (!detail.notice.acknowledged) return <NoticeGate detail={detail} onAck={() => post(`/api/student/sessions/${sid}/ack-notice`).then(loadDetail)} />

  const policy = detail.screen_share_policy
  const support = screenShareSupport()
  const openQs = questions.filter((q) => q.student_unread).length

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <StudentTop />
      <div className="ws" style={{ flex: 1, minHeight: 0 }}>
        <aside className="ws-side">
          <div style={{ padding: '12px 14px 8px' }}>
            <div className="row">
              <Badge kind="danger">
                <span className="dot dot-live" /> 수업 중
              </Badge>
              {rtStatus === 'open' ? (
                <Badge kind="success">
                  <Wifi size={11} /> 연결됨
                </Badge>
              ) : (
                <Badge kind="warning">
                  <WifiOff size={11} /> {rtStatus === 'reconnecting' ? '다시 연결 중' : '연결 중'}
                </Badge>
              )}
            </div>
            <h3 style={{ marginTop: 6 }}>{detail.title}</h3>
            <div className="small muted">{detail.teacher} 선생님</div>
          </div>
          <Tabs
            tabs={[
              { id: 'tasks', label: <span className="row" style={{ gap: 4 }}><ClipboardList size={14} />과제{unreadAnn ? <Badge kind="accent">{unreadAnn}</Badge> : null}</span> },
              { id: 'questions', label: <span className="row" style={{ gap: 4 }}><Hand size={14} />질문{openQs ? <Badge kind="success">{openQs}</Badge> : null}</span> },
              { id: 'chats', label: '대화' },
              { id: 'projects', label: '프로젝트' },
            ]}
            value={side}
            onChange={(v) => {
              setSide(v)
              if (v === 'tasks') setUnreadAnn(0)
            }}
          />
          <div className="side-scroll">
            {side === 'tasks' && <TasksPanel detail={detail} />}
            {side === 'questions' && <StudentQuestions sid={sid} questions={questions} reload={loadQs} />}
            {side === 'projects' && (
              <StudentProjects
                sid={sid}
                version={projVersion}
                building={builder?.project.id}
                onBuild={async (p) => {
                  try {
                    const r = await post(`/api/student/projects/${p.id}/builder`)
                    setBMsgs([])
                    setBuilder({ project: r.project, conv: r.conversation_id, files: r.files })
                  } catch (e: any) {
                    toast(e.message, true)
                  }
                }}
              />
            )}
            {side === 'chats' && (
              <ChatList
                convs={convs}
                current={conv}
                onPick={setConv}
                onNew={async () => {
                  try {
                    const c = await post(`/api/student/sessions/${sid}/conversations`)
                    await loadConvs()
                    setConv(c.id)
                  } catch (e: any) {
                    toast(e.message, true)
                  }
                }}
                onDelete={async (cid) => {
                  if (!confirm('이 대화를 삭제할까요?')) return
                  await del(`/api/student/conversations/${cid}`)
                  const c = await loadConvs()
                  setConv(c[0]?.id ?? null)
                }}
              />
            )}
          </div>
          {ai && <UsageMeter ai={ai} />}
        </aside>
        <section className="ws-main">
          {policy !== 'off' && (
            <div className={`share-bar ${sharing ? 'on' : policy === 'required' ? 'off' : 'idle'}`}>
              {sharing ? (
                <>
                  <MonitorUp size={16} />
                  <span style={{ flex: 1 }}>
                    <b>화면 공유 중</b> — 선생님이 내가 고른 {sharerRef.current?.surface === 'monitor' ? '전체 화면' : sharerRef.current?.surface === 'window' ? '창' : sharerRef.current?.surface === 'browser' ? '탭' : '화면'}을 실시간으로 볼 수 있어요{viewers ? `(지금 ${viewers}명이 보는 중)` : ''}. 녹화·저장하지 않습니다.
                  </span>
                  <button className="btn btn-sm btn-danger" onClick={() => sharerRef.current?.stop('user_stopped')}>
                    <Square size={12} /> 공유 중지
                  </button>
                </>
              ) : !support.ok ? (
                <>
                  <MonitorX size={16} />
                  <span style={{ flex: 1 }}>{support.reason}</span>
                </>
              ) : (
                <>
                  <MonitorX size={16} />
                  <span style={{ flex: 1 }}>{shareAsk || (policy === 'required' ? '이 수업은 화면 공유를 요청합니다. 버튼을 누르고 공유할 화면을 직접 골라 주세요.' : '화면 공유가 꺼져 있습니다.')}</span>
                  <button className="btn btn-sm btn-primary" onClick={startShare} disabled={rtStatus !== 'open'}>
                    <MonitorUp size={13} /> 화면 공유 시작
                  </button>
                </>
              )}
            </div>
          )}
          {shareErr && (
            <div style={{ padding: '8px 16px 0' }}>
              <Alert kind="warning">{shareErr}</Alert>
            </div>
          )}
          {builder ? (
            <SiteBuilder project={builder.project} files={builder.files} setFiles={(files) => setBuilder((b) => (b ? { ...b, files } : b))} onClose={() => setBuilder(null)}>
              <Chat
                key={builder.conv}
                sid={sid}
                conv={builder.conv}
                setConv={() => {}}
                msgs={bMsgs}
                setMsgs={setBMsgs}
                ai={ai}
                reloadAi={loadAi}
                reloadConvs={async () => {}}
                onAsk={() => setSide('questions')}
                site={{
                  onUpdate: async (d) => {
                    if (!d.written?.length && !d.deleted?.length) return
                    try {
                      const r = await get<{ files: Record<string, string> }>(`/api/student/projects/${d.project_id}/site-files`)
                      setBuilder((b) => (b && b.project.id === d.project_id ? { ...b, files: r.files } : b))
                    } catch {
                      /* 다음에 다시 불러온다 */
                    }
                  },
                }}
              />
            </SiteBuilder>
          ) : (
            <Chat sid={sid} conv={conv} setConv={setConv} msgs={msgs} setMsgs={setMsgs} ai={ai} reloadAi={loadAi} reloadConvs={loadConvs} onAsk={() => setSide('questions')} />
          )}
        </section>
      </div>
    </div>
  )
}

function NoticeGate({ detail, onAck }: { detail: any; onAck: () => void }) {
  const [checked, setChecked] = useState(false)
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <StudentTop />
      <div className="page" style={{ maxWidth: 680 }}>
        <div className="card card-pad col" style={{ gap: 14, padding: 24 }}>
          <div className="row">
            <ShieldCheck size={22} color="var(--accent)" />
            <h2>수업 이용 안내</h2>
          </div>
          <p className="muted">{detail.title} · {detail.teacher} 선생님</p>
          <div className="notice-text">{detail.notice.text}</div>
          <label className="check">
            <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} /> 위 내용을 읽고 이해했습니다.
          </label>
          <button className="btn btn-primary btn-lg" disabled={!checked} onClick={onAck}>
            확인하고 수업 들어가기
          </button>
        </div>
      </div>
    </div>
  )
}

function UsageMeter({ ai }: { ai: any }) {
  const mPct = ai.messages_limit ? Math.min(100, (ai.messages_used / ai.messages_limit) * 100) : 0
  const tPct = ai.tokens_limit ? Math.min(100, (ai.tokens_used / ai.tokens_limit) * 100) : 0
  return (
    <div style={{ padding: 12, borderTop: '1px solid var(--border)' }} className="col">
      <div className="row small">
        <Bot size={14} />
        <b style={{ flex: 1 }}>내 AI 사용량</b>
        {ai.available ? <Badge kind="success">사용 가능</Badge> : <Badge kind="warning">사용 불가</Badge>}
      </div>
      <div className="small muted">
        질문 {ai.messages_used}
        {ai.messages_limit ? ` / ${ai.messages_limit}회` : '회'}
      </div>
      {ai.messages_limit > 0 && (
        <div className="progress">
          <i style={{ width: `${mPct}%` }} />
        </div>
      )}
      {ai.tokens_limit > 0 && (
        <>
          <div className="small muted">
            토큰 {num(ai.tokens_used)} / {num(ai.tokens_limit)}
          </div>
          <div className="progress">
            <i style={{ width: `${tPct}%` }} />
          </div>
        </>
      )}
    </div>
  )
}

function TasksPanel({ detail }: { detail: any }) {
  return (
    <>
      {detail.announcements.length > 0 && (
        <div className="col">
          <b className="row small">
            <Megaphone size={14} /> 선생님 공지
          </b>
          {detail.announcements.map((a: any) => (
            <div key={a.id} className="q-item" style={a.target_student_id ? { borderLeft: '3px solid var(--info)' } : undefined}>
              <div className="row tiny muted">
                {a.target_student_id ? '나에게만' : '전체'} · {fmtTime(a.created_at)}
              </div>
              <div style={{ whiteSpace: 'pre-wrap' }}>{a.body}</div>
              {a.links?.map((l: any, i: number) => (
                <a key={i} href={l.url} target="_blank" rel="noopener noreferrer" className="small row">
                  <ExternalLink size={12} /> {l.title}
                </a>
              ))}
            </div>
          ))}
        </div>
      )}
      <b className="row small">
        <ClipboardList size={14} /> 실습 과제
      </b>
      {detail.assignments.length ? (
        detail.assignments.map((a: any) => (
          <details key={a.id} className="q-item" open={detail.assignments.length <= 2}>
            <summary style={{ cursor: 'pointer', fontWeight: 650 }}>{a.title}</summary>
            {a.body && <Markdown text={a.body} />}
            {a.steps?.length > 0 && (
              <ol style={{ margin: 0, paddingLeft: 20 }} className="small">
                {a.steps.map((s: string, i: number) => (
                  <li key={i}>{s}</li>
                ))}
              </ol>
            )}
            {a.links?.map((l: any, i: number) => (
              <a key={i} href={l.url} target="_blank" rel="noopener noreferrer" className="small row">
                <ExternalLink size={12} /> {l.title}
              </a>
            ))}
            {a.attachments?.map((f: any) => (
              <a key={f.id} href={`/api/files/attachments/${f.id}`} className="small row">
                <Paperclip size={12} /> {f.filename}
              </a>
            ))}
          </details>
        ))
      ) : (
        <Empty>아직 과제가 없습니다.</Empty>
      )}
    </>
  )
}

function StudentQuestions({ sid, questions, reload }: { sid: number; questions: any[]; reload: () => void }) {
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const ask = async () => {
    setBusy(true)
    try {
      await post(`/api/student/sessions/${sid}/questions`, { body })
      setBody('')
      reload()
      toast('선생님께 질문을 보냈습니다.')
    } catch (e: any) {
      toast(e.message, true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <div className="col">
        <textarea className="textarea" rows={3} placeholder="모르는 부분을 선생님께 질문하세요. (다른 학생에게는 보이지 않아요)" value={body} onChange={(e) => setBody(e.target.value)} />
        <button className="btn btn-primary" disabled={busy || !body.trim()} onClick={ask}>
          <Hand size={14} /> 선생님께 질문하기
        </button>
      </div>
      {questions.map((q) => (
        <QuestionThread key={q.id} q={q} reload={reload} />
      ))}
      {!questions.length && <Empty>보낸 질문이 없습니다.</Empty>}
    </>
  )
}

function QuestionThread({ q, reload }: { q: any; reload: () => void }) {
  const [more, setMore] = useState('')
  useEffect(() => {
    if (q.student_unread) post(`/api/student/questions/${q.id}/read`).catch(() => {})
  }, [q.id, q.student_unread])
  return (
    <div className={`q-item ${q.status}`}>
      <div className="row">
        <Badge kind={q.status === 'answered' ? 'success' : q.status === 'in_progress' ? 'info' : 'warning'}>{STATUS_LABEL[q.status]}</Badge>
        {q.student_unread && <Badge kind="accent">새 답변</Badge>}
        <span className="spacer" />
        <span className="tiny muted">{ago(q.updated_at)}</span>
      </div>
      {q.messages.map((m: any) => (
        <div key={m.id} className={`bubble ${m.author_role === 'teacher' ? 'me' : ''}`}>
          {m.author_role === 'teacher' && <div className="tiny" style={{ fontWeight: 600 }}>{m.author_name} 선생님</div>}
          {m.body}
        </div>
      ))}
      <div className="row">
        <input className="input" style={{ height: 32 }} placeholder="추가 질문" value={more} onChange={(e) => setMore(e.target.value)} />
        <button className="btn btn-sm btn-icon" disabled={!more.trim()} onClick={() => post(`/api/student/questions/${q.id}/messages`, { body: more }).then(() => (setMore(''), reload()))}>
          <Send size={13} />
        </button>
      </div>
    </div>
  )
}

function ChatList({ convs, current, onPick, onNew, onDelete }: { convs: any[]; current: number | null; onPick: (id: number) => void; onNew: () => void; onDelete: (id: number) => void }) {
  return (
    <>
      <button className="btn" onClick={onNew}>
        <MessageSquarePlus size={14} /> 새 대화
      </button>
      {convs.map((c) => (
        <div key={c.id} className={`conv-item ${current === c.id ? 'active' : ''}`} onClick={() => onPick(c.id)}>
          <span className="ellipsis" style={{ flex: 1 }}>
            {c.title}
          </span>
          <button
            className="btn btn-ghost btn-icon btn-sm"
            onClick={(e) => {
              e.stopPropagation()
              onDelete(c.id)
            }}
            aria-label="대화 삭제"
          >
            <Trash2 size={12} />
          </button>
        </div>
      ))}
      {!convs.length && <Empty>대화가 없습니다.</Empty>}
    </>
  )
}

// 사이트 만들기 답: 파일 본문은 채팅에 늘어놓지 않고 '파일 저장' 표시로 보여 준다(쓰는 중이면 줄 수만)
function siteDisplay(content: string, pending?: boolean): string {
  let out = content.replace(/<file\s+path="([^"\n]{1,120})"\s*>\n?[\s\S]*?<\/file>/g, (_m, p) => `\n\n> 파일 저장: \`${p}\`\n\n`)
  out = out.replace(/<delete\s+path="([^"\n]{1,120})"\s*\/?>/g, (_m, p) => `\n\n> 파일 삭제: \`${p}\`\n\n`)
  const open = /<file\s+path="([^"\n]{1,120})"\s*>/.exec(out)
  if (open) {
    const lines = out.slice(open.index).split('\n').length - 1
    out = out.slice(0, open.index) + `\n\n> \`${open[1]}\` ${pending ? `쓰는 중… (${lines}줄)` : '끝까지 쓰지 못했어요'}\n`
  }
  return out.replace(/\n{3,}/g, '\n\n').trim()
}

function Chat({ sid, conv, setConv, msgs, setMsgs, ai, reloadAi, reloadConvs, onAsk, site }: { sid: number; conv: number | null; setConv: (n: number) => void; msgs: Msg[]; setMsgs: React.Dispatch<React.SetStateAction<Msg[]>>; ai: any; reloadAi: () => void; reloadConvs: () => Promise<any>; onAsk: () => void; site?: { onUpdate: (d: any) => void } }) {
  const [text, setText] = useState('')
  const [model, setModel] = useState<number | ''>('')
  const [streaming, setStreaming] = useState(false)
  const [pii, setPii] = useState<{ found: any[]; text: string } | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const createdHere = useRef<number | null>(null) // 보내면서 만든 대화는 다시 불러오지 않는다(보낸 메시지가 지워지지 않게)
  useEffect(() => {
    if (ai && !model && ai.default_model_id) setModel(ai.default_model_id)
  }, [ai, model])
  useEffect(() => {
    if (!conv) return setMsgs([])
    if (createdHere.current === conv) {
      createdHere.current = null
      return
    }
    get<any[]>(`/api/student/conversations/${conv}/messages`)
      .then((r) => setMsgs(r.map((m) => ({ id: m.id, role: m.role, content: m.content, flagged: m.flagged }))))
      .catch(() => setMsgs([]))
  }, [conv, setMsgs])
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [msgs])

  const send = async (raw: string, piiAction?: 'mask') => {
    const t = raw.trim()
    if (!t || streaming) return
    let cid = conv
    if (!cid) {
      try {
        const c = await post(`/api/student/sessions/${sid}/conversations`)
        cid = c.id
        createdHere.current = c.id
        setConv(c.id)
        await reloadConvs()
      } catch (e: any) {
        setMsgs((m) => [...m, { role: 'notice', content: e.message, kind: 'danger' }])
        return
      }
    }
    setText('')
    setStreaming(true)
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setMsgs((m) => [...m, { role: 'user', content: t }, { role: 'assistant', content: '', pending: true }])
    const patchLast = (fn: (m: Msg) => Msg) => setMsgs((ms) => ms.map((m, i) => (i === ms.length - 1 ? fn(m) : m)))
    const siteNotes: string[] = []
    try {
      await streamPost(
        `/api/student/conversations/${cid}/chat`,
        { text: t, model_id: model || null, pii_action: piiAction },
        (ev, data) => {
          if (ev === 'delta') patchLast((m) => ({ ...m, content: m.content + data.text }))
          else if (ev === 'safety_stop') patchLast((m) => ({ ...m, content: data.message, flagged: data.category, pending: false }))
          else if (ev === 'notice') setMsgs((ms) => [...ms, { role: 'notice', content: data.message, kind: 'warning' }])
          else if (ev === 'advisor') patchLast((m) => ({ ...m, advisor: data.model, advising: true }))
          else if (ev === 'error') patchLast((m) => ({ ...m, role: 'notice', content: data.message + (data.retryable ? ' 잠시 후 다시 보내 보세요.' : ''), kind: 'danger', pending: false }))
          else if (ev === 'site_update') {
            patchLast((m) => ({ ...m, content: data.content }))
            siteNotes.push(...(data.errors || []))
            site?.onUpdate(data)
          } else if (ev === 'done') patchLast((m) => ({ ...m, pending: false }))
        },
        ctrl.signal,
      )
      patchLast((m) => ({ ...m, pending: false }))
      if (siteNotes.length) setMsgs((ms) => [...ms, ...siteNotes.map((n) => ({ role: 'notice' as const, content: n, kind: 'warning' as const }))])
    } catch (e: any) {
      // 보내기 전에 서버가 막은 경우: 방금 넣은 두 줄을 걷어내고 안내
      setMsgs((ms) => ms.slice(0, -2))
      if (e?.name === 'AbortError') {
        setMsgs((ms) => [...ms, { role: 'user', content: t }, { role: 'notice', content: '답변을 멈췄습니다.', kind: 'info' }])
      } else if (e instanceof ApiError && e.code === 'pii_warning') {
        setText(t)
        setPii({ found: e.data.found, text: t })
      } else {
        setText(t)
        setMsgs((ms) => [...ms, { role: 'notice', content: e.message, kind: e.code === 'safety_blocked' ? 'danger' : 'warning' }])
      }
    } finally {
      setStreaming(false)
      abortRef.current = null
      reloadAi()
      reloadConvs()
    }
  }

  const blocked = ai && !ai.available
  return (
    <>
      <div className="chat">
        <div className="chat-inner">
          {!msgs.length && (
            <div className="empty" style={{ paddingTop: 60 }}>
              <div className="msg-icon" style={{ width: 44, height: 44 }}>
                <Bot size={22} />
              </div>
              <h2 style={{ color: 'var(--text)' }}>{site ? 'AI 에게 만들고 싶은 사이트를 말해 보세요' : 'AI 와 함께 실습해 보세요'}</h2>
              {site ? (
                <p>
                  예) "우리 반을 소개하는 사이트 만들어 줘. 위에 반 이름, 아래에 친구들 소개 카드" · "배경을 하늘색으로 바꿔 줘" · "버튼을 누르면 오늘의 명언이 나오게 해 줘"
                  <br />
                  AI 가 만든 화면은 오른쪽에 바로 보이고, 다 되면 '배포하기'로 주소를 받을 수 있어요.
                </p>
              ) : (
                <p>궁금한 것을 물어보거나, 과제에 나온 실습을 시작해 보세요. 모르는 부분은 언제든 선생님께 질문할 수 있어요.</p>
              )}
            </div>
          )}
          {msgs.map((m, i) =>
            m.role === 'user' ? (
              <div key={i} className="msg msg-user">
                <div className="msg-body">{m.content}</div>
              </div>
            ) : m.role === 'notice' ? (
              <Alert key={i} kind={m.kind || 'info'}>
                {m.content}
              </Alert>
            ) : (
              <div key={i} className="msg msg-ai">
                <div className="msg-icon">
                  <Bot size={16} />
                </div>
                <div className="msg-body">
                  {m.advisor && (
                    <div className="row small muted" style={{ marginBottom: 6 }}>
                      {m.pending && !m.content ? <span className="spinner" /> : <Sparkles size={13} />}
                      {m.pending && !m.content ? `어려운 질문이라 ${m.advisor}에게 확인하고 있어요…` : `${m.advisor}의 조언을 받아 답했어요`}
                    </div>
                  )}
                  {m.flagged ? <Alert kind="warning">{m.content || '안전 정책에 따라 가려진 답변입니다.'}</Alert> : m.content ? <Markdown text={site ? siteDisplay(m.content, m.pending) : m.content} /> : m.advisor ? null : <span className="spinner" />}
                </div>
              </div>
            ),
          )}
          <div ref={endRef} />
        </div>
      </div>
      <div className="composer-wrap">
        {blocked && (
          <div style={{ maxWidth: 780, margin: '0 auto 8px' }}>
            <Alert kind="warning">{ai.blocked_reason}</Alert>
          </div>
        )}
        <div className="composer">
          <textarea
            rows={2}
            placeholder={blocked ? '지금은 AI 를 사용할 수 없습니다.' : site ? '만들거나 바꾸고 싶은 것을 적어 주세요 (Enter 보내기, Shift+Enter 줄바꿈)' : 'AI 에게 메시지 보내기 (Enter 보내기, Shift+Enter 줄바꿈)'}
            value={text}
            disabled={blocked}
            maxLength={ai?.max_input_chars || 4000}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                send(text)
              }
            }}
          />
          <div className="composer-foot">
            {ai?.models?.length > 0 && (
              <select className="select" value={model} onChange={(e) => setModel(e.target.value ? +e.target.value : '')} aria-label="AI 모델">
                {ai.models.map((m: any) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            )}
            <button className="btn btn-ghost btn-sm" onClick={onAsk}>
              <Hand size={13} /> 선생님께 질문
            </button>
            <span className="spacer" />
            <span className="tiny muted">
              {text.length}/{ai?.max_input_chars || 4000}
            </span>
            {streaming ? (
              <button className="btn btn-sm" onClick={() => abortRef.current?.abort()}>
                <Square size={12} /> 멈춤
              </button>
            ) : (
              <button className="btn btn-sm btn-primary" disabled={!text.trim() || blocked} onClick={() => send(text)}>
                <Send size={13} /> 보내기
              </button>
            )}
          </div>
        </div>
        <p className="tiny muted" style={{ textAlign: 'center', marginTop: 6 }}>
          AI 는 틀릴 수 있어요. 개인정보(이름·전화번호·비밀번호 등)는 입력하지 마세요.
        </p>
      </div>
      {pii && (
        <Modal
          title="개인정보가 들어 있어요"
          onClose={() => setPii(null)}
          footer={
            <>
              <button className="btn" onClick={() => setPii(null)}>
                고쳐서 다시 쓰기
              </button>
              <button
                className="btn btn-primary"
                onClick={() => {
                  const t = pii.text
                  setPii(null)
                  send(t, 'mask')
                }}
              >
                가리고 보내기
              </button>
            </>
          }
        >
          <p>다음 정보로 보이는 내용이 있습니다: {pii.found.map((f) => f.label).join(', ')}</p>
          <p className="muted small">'가리고 보내기'를 누르면 해당 부분을 [가림]으로 바꿔서 AI 에게 보냅니다. 원래 내용은 저장되지 않습니다.</p>
        </Modal>
      )}
    </>
  )
}
