import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Plus, Radio, CalendarClock, Archive, Trash2, Copy } from 'lucide-react'
import { TeacherShell } from './TeacherShell'
import { Alert, Badge, Empty, Tabs, useAction, useLoad } from '../components/ui'
import { del, get } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDate, fmtDateTime, num, STATUS_LABEL, usd } from '../lib/format'

export default function TeacherHome({ tab: initial = 'sessions' }: { tab?: 'sessions' | 'usage' | 'templates' }) {
  return (
    <TeacherShell>
      {initial === 'usage' ? <UsageView /> : initial === 'templates' ? <Templates /> : <SessionsView />}
    </TeacherShell>
  )
}

function SessionsView() {
  const { me } = useAuth()
  const { data, reload } = useLoad(() => get<any[]>('/api/teacher/sessions'))
  const [tab, setTab] = useState<'live' | 'scheduled' | 'ended'>('live')
  const { run } = useAction()
  const nav = useNavigate()
  const list = (data || []).filter((s) => s.status === tab)
  const lic = me?.school?.license
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>수업</h1>
          <p>수업을 만들고 시작하면 학생에게 참여 코드를 알려 주세요.</p>
        </div>
        <Link to="/teacher/sessions/new" className="btn btn-primary">
          <Plus size={15} /> 수업 만들기
        </Link>
      </div>
      {lic && !lic.active && <Alert kind="danger">학교 이용권이 없거나 만료되어 수업을 만들 수 없습니다. 학교 관리자에게 문의하세요.</Alert>}
      <Tabs
        tabs={[
          { id: 'live', label: <span className="row"><Radio size={14} /> 진행 중 {count(data, 'live')}</span> },
          { id: 'scheduled', label: <span className="row"><CalendarClock size={14} /> 예정 {count(data, 'scheduled')}</span> },
          { id: 'ended', label: <span className="row"><Archive size={14} /> 종료 {count(data, 'ended')}</span> },
        ]}
        value={tab}
        onChange={setTab}
      />
      {list.length ? (
        <div className="grid grid-3">
          {list.map((s) => (
            <div key={s.id} className="card card-pad col" style={{ cursor: 'pointer' }} onClick={() => nav(s.status === 'ended' ? `/teacher/sessions/${s.id}/result` : `/teacher/sessions/${s.id}`)}>
              <div className="row">
                <Badge kind={s.status === 'live' ? 'danger' : s.status === 'scheduled' ? 'info' : undefined}>{STATUS_LABEL[s.status]}</Badge>
                {s.my_role === 'assistant' && <Badge kind="accent">보조 교사</Badge>}
                <span className="spacer" />
                {s.status !== 'live' && s.my_role === 'owner' && (
                  <button
                    className="btn btn-ghost btn-sm btn-icon"
                    title="삭제"
                    onClick={(e) => {
                      e.stopPropagation()
                      if (confirm(`'${s.title}' 수업과 기록을 삭제할까요?`)) run(() => del(`/api/teacher/sessions/${s.id}`), '삭제했습니다.').then(() => (reload(), window.dispatchEvent(new Event('sessions:changed'))))
                    }}
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
              <h3>{s.title}</h3>
              <div className="small muted">
                {s.subject && `${s.subject} · `}
                {s.status === 'ended' ? `종료 ${fmtDateTime(s.ended_at)}` : s.scheduled_date ? fmtDate(s.scheduled_date) : '일정 미정'}
              </div>
              <div className="row small">
                <span className="muted">학생 {s.participants}명</span>
                {s.status !== 'ended' && s.join_code && (
                  <span className="mono" style={{ marginLeft: 'auto', fontWeight: 700, letterSpacing: '.08em' }}>
                    {s.join_code}
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="card">
          <Empty>{tab === 'live' ? '진행 중인 수업이 없습니다.' : tab === 'scheduled' ? '예정된 수업이 없습니다.' : '종료된 수업이 없습니다.'}</Empty>
        </div>
      )}
    </div>
  )
}

const count = (d: any[] | null, s: string) => (d || []).filter((x) => x.status === s).length

function UsageView() {
  const { data } = useLoad(() => get<any[]>('/api/teacher/usage'))
  const total = (data || []).reduce((a, r) => a + r.cost_usd, 0)
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>AI 사용량</h1>
          <p>내가 만든 수업들의 AI 요청 수·토큰·추정 비용</p>
        </div>
        <Badge kind="accent">합계 {usd(total)}</Badge>
      </div>
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>수업</th>
              <th>상태</th>
              <th className="num">요청</th>
              <th className="num">토큰</th>
              <th className="num">비용</th>
            </tr>
          </thead>
          <tbody>
            {data?.map((r) => (
              <tr key={r.session_id}>
                <td>
                  <Link to={r.status === 'ended' ? `/teacher/sessions/${r.session_id}/result` : `/teacher/sessions/${r.session_id}`}>{r.title}</Link>
                </td>
                <td>{STATUS_LABEL[r.status]}</td>
                <td className="num">{num(r.requests)}</td>
                <td className="num">{num(r.tokens)}</td>
                <td className="num">{usd(r.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.length && <Empty>수업이 없습니다.</Empty>}
      </div>
    </div>
  )
}

function Templates() {
  const { data, reload } = useLoad(() => get<any[]>('/api/teacher/templates'))
  const { run } = useAction()
  const nav = useNavigate()
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>수업 템플릿</h1>
          <p>수업 설정과 실습 과제를 묶어 다시 씁니다. 수업 결과 화면에서 '템플릿으로 저장'을 누르면 만들어집니다.</p>
        </div>
      </div>
      {data?.length ? (
        <div className="grid grid-3">
          {data.map((t) => (
            <div key={t.id} className="card card-pad col">
              <div className="row">
                <b style={{ flex: 1 }}>{t.name}</b>
                {t.platform ? <Badge kind="accent">공용</Badge> : t.shared_in_school ? <Badge kind="info">학교 공유</Badge> : null}
              </div>
              <div className="small muted">{t.description || '설명 없음'}</div>
              <div className="small">실습 과제 {t.assignments}개</div>
              <div className="row">
                <button className="btn btn-sm btn-primary" onClick={() => nav(`/teacher/sessions/new?template=${t.id}`)}>
                  <Copy size={13} /> 이 템플릿으로 수업 만들기
                </button>
                {t.mine && (
                  <button className="btn btn-sm btn-ghost" onClick={() => confirm('템플릿을 삭제할까요?') && run(() => del(`/api/teacher/templates/${t.id}`), '삭제했습니다.').then(reload)}>
                    <Trash2 size={13} />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="card">
          <Empty>템플릿이 없습니다.</Empty>
        </div>
      )}
    </div>
  )
}
