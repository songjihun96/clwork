import { useState } from 'react'
import { Route, Routes } from 'react-router-dom'
import { Rocket, Activity, BookOpen, FileClock, Gauge, GraduationCap, Plus, ShieldCheck, Upload, Users, UsersRound, KeyRound, Trash2 } from 'lucide-react'
import { Shell } from '../components/Shell'
import { Alert, Badge, Bars, Empty, Field, Modal, Stat, Tabs, useAction, useLoad } from '../components/ui'
import { del, get, patch, post, put } from '../lib/api'
import { fmtDateTime, num, SAFETY_LABEL, STATUS_LABEL, usd } from '../lib/format'
import { AuditTable } from './SuperAdmin'
import { SchoolDeployLicenses } from './AdminDeployLicenses'

const NAV = [
  { to: '/school', label: '개요·라이선스', icon: <Gauge size={16} />, end: true },
  { to: '/school/teachers', label: '교사', icon: <Users size={16} /> },
  { to: '/school/students', label: '학생', icon: <GraduationCap size={16} /> },
  { to: '/school/classes', label: '학급', icon: <UsersRound size={16} /> },
  { to: '/school/policy', label: 'AI·개인정보 정책', icon: <ShieldCheck size={16} /> },
  { to: '/school/usage', label: '사용량·비용', icon: <Activity size={16} /> },
  { to: '/school/deploy', label: '배포·AI 이용권', icon: <Rocket size={16} /> },
  { to: '/school/sessions', label: '수업 운영 현황', icon: <BookOpen size={16} /> },
  { to: '/school/records', label: '감사·안전 기록', icon: <FileClock size={16} /> },
]

export default function SchoolAdmin() {
  return (
    <Shell nav={NAV}>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="teachers" element={<People role="teacher" />} />
        <Route path="students" element={<People role="student" />} />
        <Route path="classes" element={<Classes />} />
        <Route path="policy" element={<Policy />} />
        <Route path="usage" element={<Usage />} />
        <Route path="deploy" element={<SchoolDeployLicenses />} />
        <Route path="sessions" element={<Sessions />} />
        <Route path="records" element={<Records />} />
      </Routes>
    </Shell>
  )
}

function Overview() {
  const { data } = useLoad(() => get('/api/school/overview'))
  if (!data) return <div className="page">불러오는 중…</div>
  const l = data.license
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{data.school.name}</h1>
          <p>학교 코드 <span className="mono">{data.school.code}</span></p>
        </div>
      </div>
      {!l && <Alert kind="danger">유효한 이용권이 없습니다. 교사는 수업을 만들 수 없고 학생은 AI 실습을 할 수 없습니다. 서비스 운영자에게 문의하세요.</Alert>}
      <div className="grid grid-4">
        <Stat label="교사" value={num(data.teachers)} sub={l ? `한도 ${l.max_teachers}명` : ''} />
        <Stat label="학생" value={num(data.students)} sub={l ? `한도 ${l.max_students}명` : ''} />
        <Stat label="진행 중 수업" value={num(data.live_sessions)} sub={`종료된 수업 ${data.ended_sessions}회`} />
        <Stat label="이번 달 AI 비용(추정)" value={usd(data.month_cost_usd, 2)} sub={l?.monthly_ai_budget_usd ? `예산 ${usd(l.monthly_ai_budget_usd, 0)}` : '예산 제한 없음'} />
      </div>
      <div className="card table-wrap">
        <div className="card-head">
          <h3>이용권</h3>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>종류</th>
              <th>기간</th>
              <th>기능</th>
              <th className="num">교사/학생 한도</th>
              <th>상태</th>
            </tr>
          </thead>
          <tbody>
            {data.licenses.map((x: any) => (
              <tr key={x.id}>
                <td>{{ trial: '체험판', school: '학교 라이선스', term: '기간제' }[x.plan as string]}</td>
                <td>
                  {x.starts_on} ~ {x.ends_on}
                </td>
                <td className="small">
                  {x.features?.screen_monitoring !== false && <Badge kind="info">화면 관제</Badge>} {x.features?.ai_practice !== false && <Badge kind="accent">AI 실습</Badge>}
                </td>
                <td className="num">
                  {x.max_teachers} / {x.max_students}
                </td>
                <td>{l && l.id === x.id ? <Badge kind="success">사용 중</Badge> : x.status === 'terminated' ? <Badge>종료</Badge> : <Badge>대기·만료</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function People({ role }: { role: 'teacher' | 'student' }) {
  const label = role === 'teacher' ? '교사' : '학생'
  const [q, setQ] = useState('')
  const { data, reload } = useLoad(() => get<any[]>(`/api/school/users?role=${role}${q ? `&q=${encodeURIComponent(q)}` : ''}`), [role, q])
  const classes = useLoad(() => get<any[]>('/api/school/classes'))
  const [adding, setAdding] = useState(false)
  const [bulk, setBulk] = useState(false)
  const [secrets, setSecrets] = useState<any[] | null>(null)
  const { busy, run } = useAction()
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{label} 계정</h1>
          <p>계정은 학교 관리자만 만듭니다. 임시 비밀번호는 처음 로그인할 때 바꾸게 됩니다.</p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => setBulk(true)}>
            <Upload size={15} /> 여러 명 등록
          </button>
          <button className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus size={15} /> {label} 추가
          </button>
        </div>
      </div>
      {secrets && (
        <div className="card card-pad col">
          <Alert kind="success">계정을 만들었습니다. 아래 임시 비밀번호는 지금만 볼 수 있으니 출력하거나 안전하게 전달하세요.</Alert>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>이름</th>
                  <th>학번</th>
                  <th>아이디</th>
                  <th>임시 비밀번호</th>
                </tr>
              </thead>
              <tbody>
                {secrets.map((s, i) => (
                  <tr key={i}>
                    <td>{s.name}</td>
                    <td>{s.student_number}</td>
                    <td className="mono">{s.username}</td>
                    <td className="mono">{s.temp_password}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row">
            <button className="btn btn-sm" onClick={() => window.print()}>
              인쇄
            </button>
            <button className="btn btn-sm" onClick={() => setSecrets(null)}>
              닫기
            </button>
          </div>
        </div>
      )}
      <input className="input" style={{ maxWidth: 320 }} placeholder="이름·아이디·학번 검색" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>이름</th>
              {role === 'student' && <th>학번</th>}
              <th>아이디</th>
              <th>최근 로그인</th>
              <th>상태</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {data?.map((u) => (
              <tr key={u.id}>
                <td>
                  <b>{u.name}</b>
                </td>
                {role === 'student' && <td>{u.student_number}</td>}
                <td className="mono small">{u.username}</td>
                <td className="small muted">{fmtDateTime(u.last_login_at)}</td>
                <td>
                  {u.is_active ? <Badge kind="success">사용</Badge> : <Badge>중지</Badge>} {u.must_change_password && <Badge kind="warning">비번 변경 전</Badge>} {u.locked && <Badge kind="danger">잠김</Badge>}
                </td>
                <td className="num">
                  <div className="row" style={{ justifyContent: 'flex-end' }}>
                    <button className="btn btn-sm" title="비밀번호 초기화" disabled={busy} onClick={() => confirm(`${u.name}의 비밀번호를 초기화할까요?`) && run(() => post(`/api/school/users/${u.id}/reset-password`)).then((r: any) => r && setSecrets([{ name: u.name, student_number: u.student_number, username: u.username, temp_password: r.temp_password }]))}>
                      <KeyRound size={13} />
                    </button>
                    <button className="btn btn-sm" disabled={busy} onClick={() => run(() => patch(`/api/school/users/${u.id}`, { is_active: !u.is_active }), '바꿨습니다.').then(reload)}>
                      {u.is_active ? '중지' : '사용'}
                    </button>
                    <button className="btn btn-sm btn-danger" title="계정과 개인 데이터 삭제" disabled={busy} onClick={() => confirm(`${u.name} 계정과 AI 대화·질문 기록을 영구 삭제할까요? 되돌릴 수 없습니다.`) && run(() => del(`/api/school/users/${u.id}`), '삭제했습니다.').then(reload)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.length && <Empty>{label}이 없습니다.</Empty>}
      </div>
      {adding && <AddPerson role={role} onClose={() => setAdding(false)} onDone={(r) => (setSecrets([{ ...r.user, temp_password: r.temp_password }]), setAdding(false), reload())} />}
      {bulk && <BulkAdd role={role} classes={classes.data || []} onClose={() => setBulk(false)} onDone={(c) => (setSecrets(c), setBulk(false), reload())} />}
    </div>
  )
}

function AddPerson({ role, onClose, onDone }: { role: string; onClose: () => void; onDone: (r: any) => void }) {
  const [f, setF] = useState({ username: '', name: '', student_number: '', email: '' })
  const { busy, run } = useAction()
  return (
    <Modal
      title={role === 'teacher' ? '교사 추가' : '학생 추가'}
      onClose={onClose}
      footer={
        <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post(`/api/school/${role}s`, { ...f, student_number: f.student_number || null, email: f.email || null })).then((r) => r && onDone(r))}>
          만들기
        </button>
      }
    >
      <Field label="이름">
        <input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      </Field>
      <Field label="아이디" hint="영문 소문자·숫자·._- 3자 이상, 전체 서비스에서 유일">
        <input className="input mono" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value.toLowerCase() })} />
      </Field>
      {role === 'student' && (
        <Field label="학번(식별 번호)">
          <input className="input" value={f.student_number} onChange={(e) => setF({ ...f, student_number: e.target.value })} />
        </Field>
      )}
      {role === 'teacher' && (
        <Field label="이메일(선택)">
          <input className="input" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        </Field>
      )}
    </Modal>
  )
}

function BulkAdd({ role, classes, onClose, onDone }: { role: string; classes: any[]; onClose: () => void; onDone: (c: any[]) => void }) {
  const [lines, setLines] = useState('')
  const [classId, setClassId] = useState('')
  const { busy, run } = useAction()
  return (
    <Modal
      title="여러 명 등록"
      onClose={onClose}
      footer={
        <button className="btn btn-primary" disabled={busy || !lines.trim()} onClick={() => run(() => post('/api/school/users/bulk', { role, lines, class_id: classId ? +classId : null })).then((r: any) => r && onDone(r.created))}>
          등록
        </button>
      }
    >
      <Alert kind="info">{role === 'student' ? '한 줄에 한 명: 학번,이름[,아이디]. 아이디를 비우면 "학교코드-학번"으로 만듭니다. 엑셀에서 두 열을 복사해 붙여넣어도 됩니다.' : '한 줄에 한 명: 이름,아이디'}</Alert>
      <textarea className="textarea mono" rows={10} placeholder={role === 'student' ? '1101,김민준\n1102,이서연' : '김교사,kim-teacher'} value={lines} onChange={(e) => setLines(e.target.value)} />
      {role === 'student' && (
        <Field label="학급에 바로 넣기(선택)">
          <select className="select" value={classId} onChange={(e) => setClassId(e.target.value)}>
            <option value="">넣지 않음</option>
            {classes.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </Field>
      )}
    </Modal>
  )
}

function Classes() {
  const { data, reload } = useLoad(() => get<any[]>('/api/school/classes'))
  const [name, setName] = useState('')
  const [sel, setSel] = useState<any>(null)
  const { busy, run } = useAction()
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>학급</h1>
          <p>교사가 수업을 만들 때 학급을 고르면 명단이 자동으로 들어갑니다.</p>
        </div>
      </div>
      <div className="card card-pad row">
        <input className="input" style={{ maxWidth: 260 }} placeholder="예: 2학년 3반, AI 동아리" value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn btn-primary" disabled={busy || !name} onClick={() => run(() => post('/api/school/classes', { name, year: new Date().getFullYear() }), '만들었습니다.').then(() => (setName(''), reload()))}>
          <Plus size={15} /> 학급 만들기
        </button>
      </div>
      <div className="grid grid-3">
        {data?.map((c) => (
          <div key={c.id} className="card card-pad col">
            <div className="row">
              <b style={{ flex: 1 }}>{c.name}</b>
              <Badge>{c.students}명</Badge>
            </div>
            <div className="row">
              <button className="btn btn-sm" onClick={() => setSel(c)}>
                명단 관리
              </button>
              <button className="btn btn-sm btn-danger" onClick={() => confirm(`${c.name} 학급을 삭제할까요? (학생 계정은 남습니다)`) && run(() => del(`/api/school/classes/${c.id}`), '삭제했습니다.').then(reload)}>
                삭제
              </button>
            </div>
          </div>
        ))}
      </div>
      {sel && <ClassMembers cls={sel} onClose={() => (setSel(null), reload())} />}
    </div>
  )
}

function ClassMembers({ cls, onClose }: { cls: any; onClose: () => void }) {
  const members = useLoad(() => get<any[]>(`/api/school/classes/${cls.id}/members`))
  const [q, setQ] = useState('')
  const all = useLoad(() => get<any[]>(`/api/school/users?role=student${q ? `&q=${encodeURIComponent(q)}` : ''}`), [q])
  const { run } = useAction()
  const ids = new Set((members.data || []).map((m) => m.id))
  return (
    <Modal title={`${cls.name} 명단`} wide onClose={onClose}>
      <div className="grid grid-2">
        <div className="col">
          <b>학급 학생 {members.data?.length ?? 0}명</b>
          <div className="card" style={{ maxHeight: 360, overflowY: 'auto' }}>
            <table className="table">
              <tbody>
                {members.data?.map((m) => (
                  <tr key={m.id}>
                    <td>{m.student_number}</td>
                    <td>{m.name}</td>
                    <td className="num">
                      <button className="btn btn-sm btn-ghost" onClick={() => run(() => del(`/api/school/classes/${cls.id}/members/${m.id}`)).then(members.reload)}>
                        빼기
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="col">
          <input className="input" placeholder="학생 검색" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="card" style={{ maxHeight: 360, overflowY: 'auto' }}>
            <table className="table">
              <tbody>
                {all.data
                  ?.filter((s) => !ids.has(s.id))
                  .map((s) => (
                    <tr key={s.id}>
                      <td>{s.student_number}</td>
                      <td>{s.name}</td>
                      <td className="num">
                        <button className="btn btn-sm" onClick={() => run(() => post(`/api/school/classes/${cls.id}/members`, { user_ids: [s.id] })).then(members.reload)}>
                          넣기
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </Modal>
  )
}

function Policy() {
  const { data, setData } = useLoad(() => get('/api/school/policy'))
  const models = useLoad(() => get<any[]>('/api/school/ai-models'))
  const { busy, run } = useAction()
  const [kw, setKw] = useState<string | null>(null)
  if (!data) return <div className="page">불러오는 중…</div>
  const p = data.policy
  const set = (k: string, v: any) => setData({ ...data, policy: { ...p, [k]: v } })
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>AI·개인정보 정책</h1>
          <p>학교 전체에 적용됩니다. 학생에게 알리는 내용이 바뀌면 학생은 다음 수업에서 안내를 다시 확인합니다. 모든 변경은 기록됩니다.</p>
        </div>
        <button
          className="btn btn-primary"
          disabled={busy}
          onClick={() =>
            run(() => put('/api/school/policy', { ...p, extra_blocked_keywords: kw !== null ? kw.split(/[\n,]/).map((s) => s.trim()).filter(Boolean) : p.extra_blocked_keywords }), '저장했습니다.').then((r: any) => r && (setData({ ...data, ...r }), setKw(null)))
          }
        >
          저장
        </button>
      </div>
      <Alert kind="warning">안전 필터는 모든 부적절한 요청을 막는다고 보장하지 않습니다. 실제 학교 운영 전에 개인정보 처리·미성년자 동의 관련 법률 및 학교 정책 검토가 필요합니다.</Alert>
      <div className="grid grid-2">
        <div className="card card-pad col" style={{ gap: 14 }}>
          <h3>AI 사용</h3>
          <label className="check">
            <input type="checkbox" checked={p.ai_enabled} onChange={(e) => set('ai_enabled', e.target.checked)} /> 학교에서 AI 실습 사용
          </label>
          <label className="check">
            <input type="checkbox" checked={p.teacher_can_view_ai} onChange={(e) => set('teacher_can_view_ai', e.target.checked)} /> 담당 교사가 학생 AI 대화 내용을 볼 수 있음(열람 기록 남음, 학생에게 미리 알림)
          </label>
          <Field label="개인정보 입력 시">
            <select className="select" value={p.pii_mode} onChange={(e) => set('pii_mode', e.target.value)}>
              <option value="warn">경고하고, 학생이 고르면 가린 뒤 보내기</option>
              <option value="block">보내지 못하게 막기</option>
            </select>
          </Field>
          <Field label="학교 추가 금지어" hint="쉼표나 줄바꿈으로 구분. 포함되면 AI 요청을 막고 교사에게 알립니다.">
            <textarea className="textarea" rows={3} value={kw ?? (p.extra_blocked_keywords || []).join(', ')} onChange={(e) => setKw(e.target.value)} />
          </Field>
          <div className="field">
            <span>학교에서 쓸 AI 모델(하나도 고르지 않으면 모두 허용)</span>
            {models.data?.map((m) => (
              <label key={m.id} className="check small">
                <input
                  type="checkbox"
                  checked={(p.allowed_model_ids || []).includes(m.id)}
                  onChange={(e) => set('allowed_model_ids', e.target.checked ? [...(p.allowed_model_ids || []), m.id] : (p.allowed_model_ids || []).filter((x: number) => x !== m.id))}
                />
                {m.name} <span className="muted">({m.provider})</span>
              </label>
            ))}
            {models.data && !models.data.length && <small>사용할 수 있는 모델이 없습니다(서버에 API 키 미설정).</small>}
          </div>
        </div>
        <div className="card card-pad col" style={{ gap: 14 }}>
          <h3>보존 기간</h3>
          <Field label="AI 대화 보존 기간(일)" hint="지나면 대화 본문이 자동 삭제됩니다. 사용량 통계(본문 없음)는 남습니다.">
            <input className="input" type="number" min={1} max={365} value={p.ai_retention_days} onChange={(e) => set('ai_retention_days', +e.target.value)} />
          </Field>
          <Field label="질문·답변 보존 기간(일)">
            <input className="input" type="number" min={1} max={730} value={p.question_retention_days} onChange={(e) => set('question_retention_days', +e.target.value)} />
          </Field>
          <Field label="학생 안내문(비우면 기본 문구)" hint="화면 공유·AI 대화 기록 관리 방식을 학생에게 알리는 글입니다.">
            <textarea className="textarea" rows={5} value={p.notice_text} onChange={(e) => set('notice_text', e.target.value)} />
          </Field>
        </div>
      </div>
      <div className="card card-pad col" style={{ gap: 14 }}>
        <h3>학생 프로젝트 임시 배포</h3>
        <label className="check">
          <input type="checkbox" checked={p.deploy_enabled} onChange={(e) => set('deploy_enabled', e.target.checked)} /> 학생이 만든 웹사이트를 임시 배포할 수 있음
        </label>
        <div className="grid grid-4">
          <Field label="보관 기간">
            <select className="select" value={p.deploy_retention_days} onChange={(e) => set('deploy_retention_days', +e.target.value)}>
              {[1, 3, 7, 14, 30].map((d) => (
                <option key={d} value={d}>
                  {d}일
                </option>
              ))}
            </select>
          </Field>
          <Field label="프로젝트 1개 최대 용량(MB)">
            <input className="input" type="number" min={1} max={200} value={p.deploy_max_mb} onChange={(e) => set('deploy_max_mb', +e.target.value)} />
          </Field>
          <Field label="프로젝트 1개 최대 파일 수">
            <input className="input" type="number" min={10} value={p.deploy_max_files} onChange={(e) => set('deploy_max_files', +e.target.value)} />
          </Field>
          <Field label="학교 전체 저장 용량(MB)">
            <input className="input" type="number" min={10} value={p.school_storage_mb} onChange={(e) => set('school_storage_mb', +e.target.value)} />
          </Field>
          <Field label="학생 1명 하루 배포 횟수">
            <input className="input" type="number" min={1} value={p.deploys_per_student_per_day} onChange={(e) => set('deploys_per_student_per_day', +e.target.value)} />
          </Field>
          <Field label="수업당 학생 1명 프로젝트 수">
            <input className="input" type="number" min={1} value={p.projects_per_student} onChange={(e) => set('projects_per_student', +e.target.value)} />
          </Field>
        </div>
        <label className="check">
          <input type="checkbox" checked={p.deploy_block_secrets} onChange={(e) => set('deploy_block_secrets', e.target.checked)} /> API 키·비밀 키·주민등록번호가 보이면 배포를 막기(끄면 경고만)
        </label>
        <small className="muted">배포한 사이트는 주소를 아는 누구나 볼 수 있습니다. 교사만 보게 하려면 Cloudflare Access 같은 실제 인증이 필요하며 아직 제공하지 않습니다. 제출 기록은 배포가 지워져도 남습니다.</small>
      </div>
      <div className="card card-pad col">
        <b>학생에게 보이는 안내(현재 버전 {data.version})</b>
        <div className="notice-text">{data.notice_preview}</div>
      </div>
    </div>
  )
}

function Usage() {
  const { data } = useLoad(() => get('/api/school/usage'))
  if (!data) return <div className="page">불러오는 중…</div>
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>AI 사용량·비용</h1>
          <p>최근 30일. 비용은 모델 단가로 계산한 추정치입니다.</p>
        </div>
      </div>
      <div className="grid grid-2">
        <Stat label="이번 달 사용액" value={usd(data.month_cost_usd, 2)} sub={data.monthly_budget_usd ? `월 예산 ${usd(data.monthly_budget_usd, 0)}` : '월 예산 제한 없음'} />
        <div className="card card-pad">
          <Bars data={data.daily.map((d: any) => ({ key: d.date.slice(5), value: d.cost_usd }))} label={(v) => usd(v)} />
        </div>
      </div>
      <div className="grid grid-2">
        <div className="card table-wrap">
          <div className="card-head">
            <h3>교사별</h3>
          </div>
          <table className="table">
            <tbody>
              {data.by_teacher.map((r: any) => (
                <tr key={r.teacher_id}>
                  <td>{r.name}</td>
                  <td className="num">{num(r.requests)}회</td>
                  <td className="num">{num(r.tokens)} 토큰</td>
                  <td className="num">{usd(r.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.by_teacher.length && <Empty>기록 없음</Empty>}
        </div>
        <div className="card table-wrap">
          <div className="card-head">
            <h3>모델별</h3>
          </div>
          <table className="table">
            <tbody>
              {data.by_model.map((r: any, i: number) => (
                <tr key={i}>
                  <td className="mono small">{r.model}</td>
                  <td className="num">{num(r.requests)}회</td>
                  <td className="num">{num(r.tokens)} 토큰</td>
                  <td className="num">{usd(r.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.by_model.length && <Empty>기록 없음</Empty>}
        </div>
      </div>
    </div>
  )
}

function Sessions() {
  const { data } = useLoad(() => get<any[]>('/api/school/sessions'))
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>수업 운영 현황</h1>
          <p>교사별 수업과 종료 통계</p>
        </div>
      </div>
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>수업</th>
              <th>교사</th>
              <th>상태</th>
              <th>시작</th>
              <th className="num">참여</th>
              <th className="num">질문(미답변)</th>
              <th className="num">AI 요청</th>
              <th className="num">AI 비용</th>
            </tr>
          </thead>
          <tbody>
            {data?.map((s) => (
              <tr key={s.id}>
                <td>{s.title}</td>
                <td>{s.teacher}</td>
                <td>
                  <Badge kind={s.status === 'live' ? 'danger' : s.status === 'ended' ? undefined : 'info'}>{STATUS_LABEL[s.status]}</Badge>
                </td>
                <td className="small">{fmtDateTime(s.started_at)}</td>
                <td className="num">{s.summary?.joined ?? '-'}</td>
                <td className="num">{s.summary ? `${s.summary.questions_total}(${s.summary.questions_unanswered})` : '-'}</td>
                <td className="num">{s.summary?.ai_requests ?? '-'}</td>
                <td className="num">{s.summary ? usd(s.summary.ai_cost_usd) : '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.length && <Empty>수업이 없습니다.</Empty>}
      </div>
    </div>
  )
}

function Records() {
  const [tab, setTab] = useState<'audit' | 'safety'>('audit')
  const audit = useLoad(() => get<any[]>('/api/school/audit'))
  const safety = useLoad(() => get<any[]>('/api/school/safety'))
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>감사·안전 기록</h1>
          <p>정책 변경 이력, 교사의 학생 대화 열람, 안전 필터 기록</p>
        </div>
      </div>
      <Tabs
        tabs={[
          { id: 'audit', label: '감사 기록' },
          { id: 'safety', label: '안전 필터 기록' },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === 'audit' ? (
        <AuditTable rows={audit.data || []} />
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>시각</th>
                <th>학생</th>
                <th>방향</th>
                <th>범주</th>
                <th>조치</th>
                <th>발췌(가림 처리)</th>
              </tr>
            </thead>
            <tbody>
              {safety.data?.map((e) => (
                <tr key={e.id}>
                  <td className="small nowrap">{fmtDateTime(e.created_at)}</td>
                  <td>{e.student}</td>
                  <td>{e.direction === 'input' ? '입력' : 'AI 답변'}</td>
                  <td>
                    <Badge kind={e.severity === 'high' ? 'danger' : e.severity === 'medium' ? 'warning' : undefined}>{SAFETY_LABEL[e.category] || e.category}</Badge>
                  </td>
                  <td className="small">{{ blocked: '차단', warned: '경고', masked: '가림', stopped: '답변 중단' }[e.action as string]}</td>
                  <td className="small muted">{e.excerpt}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {safety.data && !safety.data.length && <Empty>기록이 없습니다.</Empty>}
        </div>
      )}
    </div>
  )
}
