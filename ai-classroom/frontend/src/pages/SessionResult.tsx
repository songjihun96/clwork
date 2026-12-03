import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { LayoutTemplate } from 'lucide-react'
import { TeacherShell } from './TeacherShell'
import { Alert, Badge, Empty, Stat, useAction, useLoad } from '../components/ui'
import { get, post } from '../lib/api'
import { duration, fmtDateTime, fmtTime, num, STATUS_LABEL, usd } from '../lib/format'

export default function SessionResult() {
  const { id } = useParams()
  const sid = Number(id)
  const sess = useLoad(() => get(`/api/teacher/sessions/${sid}`), [sid])
  const res = useLoad(() => get(`/api/teacher/sessions/${sid}/summary`), [sid])
  const qs = useLoad(() => get<any[]>(`/api/teacher/sessions/${sid}/questions`), [sid])
  const { run, busy } = useAction()
  const [tplName, setTplName] = useState('')
  const s = sess.data
  const sum = res.data?.summary
  if (!s || !sum) return <TeacherShell><div className="page">불러오는 중…</div></TeacherShell>
  return (
    <TeacherShell>
      <div className="page">
        <div className="page-head">
          <div>
            <div className="row">
              <Badge>{STATUS_LABEL[s.status]}</Badge>
              {sum.end_reason === 'auto' && <Badge kind="warning">예정 시각이 지나 자동 종료</Badge>}
            </div>
            <h1 style={{ marginTop: 6 }}>{s.title}</h1>
            <p>
              {fmtDateTime(s.started_at)} ~ {fmtTime(s.ended_at)} · 진행 {duration(sum.duration_seconds)}
            </p>
          </div>
          <Link to={`/teacher/sessions/${sid}/projects`} className="btn">
            학생 결과물 갤러리
          </Link>
          {s.my_role === 'owner' && (
            <div className="row">
              <input className="input" style={{ width: 220 }} placeholder="템플릿 이름" value={tplName} onChange={(e) => setTplName(e.target.value)} />
              <button className="btn" disabled={busy || !tplName.trim()} onClick={() => run(() => post('/api/teacher/templates', { name: tplName, from_session_id: sid }), '템플릿으로 저장했습니다.').then(() => setTplName(''))}>
                <LayoutTemplate size={15} /> 템플릿으로 저장
              </button>
            </div>
          )}
        </div>
        {s.status !== 'ended' && <Alert kind="info">아직 진행 중인 수업입니다. 현재까지의 통계입니다.</Alert>}
        <div className="grid grid-4">
          <Stat label="참여 학생" value={num(sum.joined)} sub={`명단 ${sum.roster}명 · 결석 ${sum.absent}명`} />
          <Stat label="질문" value={num(sum.questions_total)} sub={`답변 ${sum.questions_answered} · 미답변 ${sum.questions_unanswered}`} />
          <Stat label="AI 요청" value={num(sum.ai_requests)} sub={`실패 ${sum.ai_failures} · 사용 학생 ${sum.ai_students}명`} />
          <Stat label="AI 비용(추정)" value={usd(sum.ai_cost_usd)} sub={`토큰 ${num(sum.ai_input_tokens + sum.ai_output_tokens)}`} />
          <Stat label="화면 공유" value={`${sum.screen_share_students}명`} sub={`누적 ${sum.screen_share_minutes}분`} />
          <Stat label="안전 필터" value={num(sum.safety_events)} sub="차단·가림·중단 건수" />
        </div>
        <div className="card table-wrap">
          <div className="card-head">
            <h3>학생별 참여 현황</h3>
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>학번</th>
                <th>이름</th>
                <th>상태</th>
                <th>입장</th>
                <th>퇴장</th>
                <th className="num">AI 질문</th>
                <th className="num">토큰</th>
                <th className="num">비용</th>
                <th className="num">미답변 질문</th>
              </tr>
            </thead>
            <tbody>
              {res.data.participants.map((p: any) => (
                <tr key={p.participant_id}>
                  <td>{p.student_number}</td>
                  <td>{p.name}</td>
                  <td>{p.joined_at ? STATUS_LABEL[p.status] : <Badge kind="warning">결석</Badge>}</td>
                  <td className="small">{fmtTime(p.joined_at)}</td>
                  <td className="small">{fmtTime(p.left_at)}</td>
                  <td className="num">{p.ai_messages}</td>
                  <td className="num">{num(p.ai_tokens)}</td>
                  <td className="num">{usd(p.ai_cost_usd)}</td>
                  <td className="num">{p.open_questions || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <div className="card-head">
            <h3>질문 처리 현황</h3>
          </div>
          <div className="card-pad col">
            {qs.data?.length ? (
              qs.data.map((q) => (
                <div key={q.id} className={`q-item ${q.status}`}>
                  <div className="row">
                    <b>{q.student_name}</b>
                    <span className="spacer" />
                    <Badge kind={q.status === 'answered' ? 'success' : 'warning'}>{STATUS_LABEL[q.status]}</Badge>
                  </div>
                  {q.messages.map((m: any) => (
                    <div key={m.id} className={`bubble ${m.author_role === 'teacher' ? 'me' : ''}`}>
                      {m.body}
                    </div>
                  ))}
                </div>
              ))
            ) : (
              <Empty>질문이 없었습니다.</Empty>
            )}
          </div>
        </div>
      </div>
    </TeacherShell>
  )
}
