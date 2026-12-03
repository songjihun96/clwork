// 교사: 학생 프로젝트·임시 배포·결과물 갤러리·제출 검토·라이선스 현황
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, CalendarPlus, ExternalLink, Eye, LayoutGrid, List, KeyRound, MessageSquareText, Trash2 } from 'lucide-react'
import { TeacherShell } from './TeacherShell'
import { Alert, Badge, Empty, Field, Modal, Tabs, useAction, useLoad } from '../components/ui'
import { PreviewModal, STAGE_LABEL, SUB_LABEL, TOOL_LABEL, statusKind } from '../components/StudentProjects'
import { del, get, post } from '../lib/api'
import { fmtDateTime } from '../lib/format'

function Thumb({ url }: { url: string | null }) {
  const ref = useRef<HTMLDivElement>(null)
  const [show, setShow] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || !url) return
    // 화면에 보일 때만 사이트를 불러온다(학생이 많아도 가볍게)
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setShow(true), { rootMargin: '200px' })
    io.observe(el)
    return () => io.disconnect()
  }, [url])
  return (
    <div ref={ref} style={{ aspectRatio: '16 / 10', background: 'var(--surface-2)', overflow: 'hidden', position: 'relative', borderBottom: '1px solid var(--border)' }}>
      {url && show ? (
        <iframe
          title="미리보기"
          src={url}
          sandbox="allow-scripts allow-same-origin"
          loading="lazy"
          tabIndex={-1}
          style={{ width: 1280, height: 800, border: 0, transform: 'scale(0.25)', transformOrigin: '0 0', pointerEvents: 'none', background: 'white', position: 'absolute', top: 0, left: 0 }}
        />
      ) : (
        <div className="empty small" style={{ height: '100%', justifyContent: 'center' }}>
          {url ? '' : '배포 전'}
        </div>
      )}
    </div>
  )
}

export default function ProjectGallery() {
  const { id } = useParams()
  const sid = Number(id)
  const sess = useLoad(() => get(`/api/teacher/sessions/${sid}`), [sid])
  const data = useLoad(() => get(`/api/teacher/sessions/${sid}/projects`), [sid])
  const parts = useLoad(() => get<any[]>(`/api/teacher/sessions/${sid}/participants`), [sid])
  const lic = useLoad(() => get(`/api/teacher/sessions/${sid}/ai-licenses`), [sid])
  const [view, setView] = useState<'gallery' | 'table' | 'licenses'>('gallery')
  const [preview, setPreview] = useState<any>(null)
  const [review, setReview] = useState<any>(null)
  const { run, busy } = useAction()
  useEffect(() => {
    const t = window.setInterval(() => data.reload(), 10000) // 배포 진행 상황 갱신
    return () => window.clearInterval(t)
  }, [data.reload])
  const projects: any[] = data.data?.projects || []
  const partBy = Object.fromEntries((parts.data || []).map((p) => [p.student_id, p]))
  const count = (f: (p: any) => boolean) => projects.filter(f).length
  const extend = (p: any, days: number) => run(() => post(`/api/teacher/projects/${p.id}/extend`, { days }), `${days}일 연장했어요.`).then(data.reload)
  const remove = (p: any) => confirm(`${p.student_name} 학생의 '${p.title}' 배포를 지울까요? 제출 기록은 남습니다.`) && run(() => del(`/api/teacher/projects/${p.id}`), '삭제를 요청했어요.').then(data.reload)
  return (
    <TeacherShell>
      <div className="page" style={{ maxWidth: 1400 }}>
        <div className="page-head">
          <div>
            <Link to={`/teacher/sessions/${sid}`} className="small row">
              <ArrowLeft size={13} /> 관제실로
            </Link>
            <h1 style={{ marginTop: 4 }}>학생 프로젝트·결과물</h1>
            <p>{sess.data?.title} · 배포 {count((p) => p.status === 'live')} · 제출 {count((p) => !!p.submission)} · 실패 {count((p) => p.status === 'failed')}</p>
          </div>
          <Tabs
            tabs={[
              { id: 'gallery', label: <span className="row" style={{ gap: 4 }}><LayoutGrid size={14} />갤러리</span> },
              { id: 'table', label: <span className="row" style={{ gap: 4 }}><List size={14} />목록</span> },
              { id: 'licenses', label: <span className="row" style={{ gap: 4 }}><KeyRound size={14} />라이선스</span> },
            ]}
            value={view}
            onChange={setView}
          />
        </div>
        <Alert kind="info">배포한 사이트는 주소를 아는 누구나 볼 수 있는 공개 사이트입니다(주소가 무작위라 찾기 어려울 뿐, 접근 제어는 없습니다). 기본 보관 기간이 지나면 자동으로 지워지고, 제출 기록은 남습니다.</Alert>
        {view === 'gallery' &&
          (projects.length ? (
            <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))' }}>
              {projects.map((p) => (
                <div key={p.id} className="card" style={{ overflow: 'hidden' }}>
                  <Thumb url={p.url} />
                  <div className="card-pad col" style={{ gap: 6 }}>
                    <div className="row">
                      <b className="ellipsis" style={{ flex: 1 }}>
                        {p.title}
                      </b>
                      <Badge kind={statusKind(p)}>{p.status_label}</Badge>
                    </div>
                    <div className="small muted">
                      {p.student_name} {p.student_number} · {STAGE_LABEL[p.stage]} · {TOOL_LABEL[p.tool]}
                    </div>
                    <div className="row small">
                      {p.submission ? <Badge kind={p.submission.status === 'approved' ? 'success' : p.submission.status === 'revision_requested' ? 'warning' : 'info'}>{SUB_LABEL[p.submission.status]}</Badge> : <Badge>미제출</Badge>}
                      {p.submission?.score && <Badge kind="accent">{p.submission.score}</Badge>}
                      <span className="spacer" />
                      <span className="tiny muted">{fmtDateTime(p.updated_at)}</span>
                    </div>
                    <div className="row-wrap" style={{ gap: 4 }}>
                      {p.url && (
                        <>
                          <button className="btn btn-sm" onClick={() => setPreview(p)}>
                            <Eye size={13} /> 미리보기
                          </button>
                          <a className="btn btn-sm btn-ghost btn-icon" href={p.url} target="_blank" rel="noopener noreferrer" title="새 창">
                            <ExternalLink size={13} />
                          </a>
                        </>
                      )}
                      {p.submission && (
                        <button className="btn btn-sm" onClick={() => setReview(p)}>
                          <MessageSquareText size={13} /> 검토
                        </button>
                      )}
                      {p.status === 'live' && (
                        <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => extend(p, 7)} title="보관 7일 연장">
                          <CalendarPlus size={13} /> 7일
                        </button>
                      )}
                      <button className="btn btn-sm btn-ghost btn-icon" title="배포 삭제" onClick={() => remove(p)}>
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="card">
              <Empty>아직 학생 프로젝트가 없습니다. 학생은 실습 화면의 '프로젝트' 탭에서 프로젝트를 만들고 배포합니다.</Empty>
            </div>
          ))}
        {view === 'table' && (
          <div className="card table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>학생</th>
                  <th>프로젝트</th>
                  <th>단계</th>
                  <th>배포</th>
                  <th>주소</th>
                  <th>만료</th>
                  <th>제출</th>
                  <th>최종 수정</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => (
                  <tr key={p.id}>
                    <td className="nowrap">
                      {p.student_name} <span className="tiny muted">{p.student_number}</span>
                    </td>
                    <td>
                      <b>{p.title}</b>
                      {p.description && <div className="tiny muted ellipsis" style={{ maxWidth: 260 }}>{p.description}</div>}
                    </td>
                    <td>{STAGE_LABEL[p.stage]}</td>
                    <td>
                      <Badge kind={statusKind(p)}>{p.status_label}</Badge>
                      {p.status === 'failed' && <div className="tiny" style={{ color: 'var(--danger)', maxWidth: 220 }}>{p.error_message}</div>}
                    </td>
                    <td className="small">{p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer" className="mono">열기</a> : '-'}</td>
                    <td className="small nowrap">{p.status === 'live' ? fmtDateTime(p.expires_at) : '-'}</td>
                    <td>{p.submission ? SUB_LABEL[p.submission.status] : '미제출'}</td>
                    <td className="small nowrap">{fmtDateTime(p.updated_at)}</td>
                    <td className="num nowrap">
                      {partBy[p.student_id] && (
                        <button className="btn btn-sm btn-ghost" title="오늘 배포 3번 더 허용" onClick={() => run(() => post(`/api/teacher/participants/${partBy[p.student_id].participant_id}/deploy-extra`, { extra: 3 }), '이 학생의 배포 3번을 더 허용했어요.')}>
                          +3회
                        </button>
                      )}
                      {p.status === 'live' && (
                        <button className="btn btn-sm btn-ghost" onClick={() => extend(p, 7)}>
                          +7일
                        </button>
                      )}
                      {p.submission && (
                        <button className="btn btn-sm" onClick={() => setReview(p)}>
                          검토
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!projects.length && <Empty>프로젝트가 없습니다.</Empty>}
            {!!data.data?.archived_submissions?.length && (
              <div className="card-pad small">
                <b>배포가 지워진 제출 기록</b>
                {data.data.archived_submissions.map((s: any) => (
                  <div key={s.id} className="row">
                    <span>{s.student_name}</span> <span className="muted">{s.title}</span> <Badge>{SUB_LABEL[s.status]}</Badge> <span className="tiny muted">{fmtDateTime(s.submitted_at)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        {view === 'licenses' && (
          <div className="card table-wrap">
            <div className="card-pad small muted">Claude Code 는 학생 PC 에서 직접 실행하는 외부 도구입니다. 관제 툴은 학교 관리자가 배정한 이용권 상태만 보여 주며, 학생의 계정·비밀번호·키를 받지 않습니다.</div>
            <table className="table">
              <thead>
                <tr>
                  <th>학생</th>
                  <th>이용권</th>
                  <th>방식</th>
                  <th>기간</th>
                  <th>상태</th>
                </tr>
              </thead>
              <tbody>
                {lic.data?.students.map((s: any) => (
                  <tr key={s.student_id}>
                    <td>
                      {s.name} <span className="tiny muted">{s.student_number}</span>
                    </td>
                    <td>{s.license?.license_name || '-'}</td>
                    <td className="small">{s.license?.billing_mode_label || '-'}</td>
                    <td className="small">{s.license ? `${s.license.starts_on} ~ ${s.license.ends_on}` : '-'}</td>
                    <td>{s.license ? s.license.active ? <Badge kind="success">이용 가능</Badge> : <Badge kind="warning">기간 아님</Badge> : <Badge>미배정</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {preview && <PreviewModal url={preview.url} title={`${preview.student_name} — ${preview.title}`} onClose={() => setPreview(null)} />}
      {review && <ReviewModal p={review} onClose={() => setReview(null)} onSaved={() => (setReview(null), data.reload())} />}
    </TeacherShell>
  )
}

function ReviewModal({ p, onClose, onSaved }: { p: any; onClose: () => void; onSaved: () => void }) {
  const s = p.submission
  const [f, setF] = useState({ status: s.status === 'submitted' ? 'approved' : s.status, feedback: s.feedback || '', teacher_note: s.teacher_note || '', score: s.score || '' })
  const { run, busy } = useAction()
  return (
    <Modal
      title={`${p.student_name} — ${p.title} 검토`}
      onClose={onClose}
      footer={
        <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post(`/api/teacher/submissions/${s.id}/review`, f), '검토 결과를 저장했어요.').then((r) => r && onSaved())}>
          저장
        </button>
      }
    >
      <div className="small muted">제출 {fmtDateTime(s.submitted_at)}{s.url_at_submit ? ` · ${s.url_at_submit}` : ' · 주소 없이 제출'}</div>
      {s.message && <div className="bubble">{s.message}</div>}
      <Field label="결과">
        <select className="select" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          <option value="approved">확인 완료</option>
          <option value="revision_requested">수정 요청</option>
          <option value="submitted">보류(제출 상태 유지)</option>
        </select>
      </Field>
      <Field label="학생에게 보낼 의견" hint="수정 요청이면 무엇을 고칠지 적어 주세요. 학생 화면에 바로 표시됩니다.">
        <textarea className="textarea" rows={3} value={f.feedback} onChange={(e) => setF({ ...f, feedback: e.target.value })} />
      </Field>
      <div className="grid grid-2">
        <Field label="교사 메모(학생에게 안 보임)">
          <textarea className="textarea" rows={2} value={f.teacher_note} onChange={(e) => setF({ ...f, teacher_note: e.target.value })} />
        </Field>
        <Field label="평가(학생에게 안 보임)" hint="예: A, 상, 90">
          <input className="input" value={f.score} onChange={(e) => setF({ ...f, score: e.target.value })} />
        </Field>
      </div>
      <Alert kind="info">AI 가 아니라 선생님이 직접 확인·평가하는 기록입니다.</Alert>
    </Modal>
  )
}
