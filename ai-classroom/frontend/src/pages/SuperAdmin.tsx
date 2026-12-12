import { useState } from 'react'
import { Route, Routes } from 'react-router-dom'
import { Activity, Bot, Building2, FileClock, Gauge, ShieldAlert, Users, Plus, KeyRound, Radio, Rocket } from 'lucide-react'
import { Shell } from '../components/Shell'
import { Alert, Badge, Bars, Empty, Field, Modal, Stat, useAction, useLoad } from '../components/ui'
import { del, get, patch, post } from '../lib/api'
import { fmtDate, fmtDateTime, num, usd } from '../lib/format'
import { SuperDeploy, SuperLicenses } from './AdminDeployLicenses'

const NAV = [
  { to: '/super', label: '개요', icon: <Gauge size={16} />, end: true },
  { to: '/super/schools', label: '학교·라이선스', icon: <Building2 size={16} /> },
  { to: '/super/ai', label: 'AI 제공자·모델', icon: <Bot size={16} /> },
  { to: '/super/usage', label: '사용량·비용', icon: <Activity size={16} /> },
  { to: '/super/deploy', label: '배포 서비스', icon: <Rocket size={16} /> },
  { to: '/super/licenses', label: 'Claude Code 이용권', icon: <KeyRound size={16} /> },
  { to: '/super/errors', label: '오류·장애', icon: <ShieldAlert size={16} /> },
  { to: '/super/admins', label: '관리자 권한', icon: <Users size={16} /> },
  { to: '/super/audit', label: '감사 기록', icon: <FileClock size={16} /> },
]

export default function SuperAdmin() {
  return (
    <Shell nav={NAV}>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="schools" element={<Schools />} />
        <Route path="ai" element={<AIModels />} />
        <Route path="usage" element={<Usage />} />
        <Route path="deploy" element={<SuperDeploy />} />
        <Route path="licenses" element={<SuperLicenses />} />
        <Route path="errors" element={<Errors />} />
        <Route path="admins" element={<Admins />} />
        <Route path="audit" element={<Audit />} />
      </Routes>
    </Shell>
  )
}

function Overview() {
  const { data } = useLoad(() => get('/api/super/overview'))
  const live = useLoad(() => get<any[]>('/api/super/live-sessions'))
  if (!data) return <div className="page">불러오는 중…</div>
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>서비스 개요</h1>
          <p>전체 학교·사용자·수업·AI 비용 현황</p>
        </div>
      </div>
      <div className="grid grid-4">
        <Stat label="등록 학교" value={num(data.schools)} />
        <Stat label="교사" value={num(data.teachers)} sub={`학교 관리자 ${data.school_admins}명`} />
        <Stat label="학생" value={num(data.students)} />
        <Stat label="진행 중인 수업" value={num(data.live_sessions)} sub={`누적 ${num(data.total_sessions)}회`} />
        <Stat label="이번 달 AI 비용(추정)" value={usd(data.month_cost_usd, 2)} sub={`요청 ${num(data.month_ai_requests)}건`} />
        <Stat label="24시간 서버 오류" value={num(data.errors_24h)} />
        <Stat label="24시간 AI 실패" value={num(data.ai_failures_24h)} />
      </div>
      <div className="grid grid-2">
        <div className="card">
          <div className="card-head">
            <h3>일별 이용자(로그인한 사람 수, 14일)</h3>
          </div>
          <div className="card-pad">
            <Bars data={data.daily_active_users.map((d: any) => ({ key: d.date.slice(5), value: d.users }))} label={(v) => `${v}명`} />
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <h3>
              <Radio size={14} /> 지금 진행 중인 수업
            </h3>
          </div>
          {live.data?.length ? (
            <table className="table">
              <tbody>
                {live.data.map((s) => (
                  <tr key={s.id}>
                    <td>{s.title}</td>
                    <td className="muted">{s.school}</td>
                    <td className="muted">{s.teacher}</td>
                    <td className="num">{s.participants}명</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <Empty>진행 중인 수업이 없습니다.</Empty>
          )}
        </div>
      </div>
    </div>
  )
}

function Schools() {
  const { data, reload } = useLoad(() => get<any[]>('/api/super/schools'))
  const [creating, setCreating] = useState(false)
  const [sel, setSel] = useState<any>(null)
  const [created, setCreated] = useState<any>(null)
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>학교·라이선스</h1>
          <p>학교 계정 발급, 이용권 기간·인원·기능 관리</p>
        </div>
        <button className="btn btn-primary" onClick={() => setCreating(true)}>
          <Plus size={15} /> 학교 등록
        </button>
      </div>
      {created?.admin && (
        <Alert kind="success">
          학교 관리자 계정을 만들었습니다. 아이디 <b className="mono">{created.admin.username}</b> / 임시 비밀번호 <b className="mono">{created.admin.temp_password}</b> — 이 화면을 닫으면 다시 볼 수 없습니다.
        </Alert>
      )}
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>학교</th>
              <th>코드</th>
              <th className="num">교사</th>
              <th className="num">학생</th>
              <th>이용권</th>
              <th>상태</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {data?.map((s) => (
              <tr key={s.id}>
                <td>
                  <b>{s.name}</b>
                  <div className="tiny muted">{s.region}</div>
                </td>
                <td className="mono">{s.code}</td>
                <td className="num">{s.teachers}</td>
                <td className="num">{s.students}</td>
                <td>
                  {s.license ? (
                    <>
                      <Badge kind={s.license.plan === 'trial' ? 'warning' : 'success'}>{{ trial: '체험판', school: '학교', term: '기간제' }[s.license.plan as string]}</Badge>{' '}
                      <span className="small muted">~{s.license.ends_on}</span>
                    </>
                  ) : (
                    <Badge kind="danger">없음·만료</Badge>
                  )}
                </td>
                <td>{s.is_active ? <Badge kind="success">사용</Badge> : <Badge>중지</Badge>}</td>
                <td className="num">
                  <button className="btn btn-sm" onClick={() => setSel(s)}>
                    관리
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {creating && (
        <CreateSchool
          onClose={() => setCreating(false)}
          onDone={(r) => {
            setCreated(r)
            setCreating(false)
            reload()
          }}
        />
      )}
      {sel && <SchoolDetail school={sel} onClose={() => setSel(null)} onChange={reload} />}
    </div>
  )
}

function CreateSchool({ onClose, onDone }: { onClose: () => void; onDone: (r: any) => void }) {
  const [f, setF] = useState({ name: '', code: '', region: '', contact_name: '', contact_email: '', admin_username: '', admin_name: '', trial_days: 30 })
  const { busy, run } = useAction()
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }))
  return (
    <Modal
      title="학교 등록"
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>
            취소
          </button>
          <button className="btn btn-primary" disabled={busy || !f.name || !f.code} onClick={() => run(() => post('/api/super/schools', { ...f, admin_username: f.admin_username || null }), '학교를 등록했습니다.').then((r) => r && onDone(r))}>
            등록
          </button>
        </>
      }
    >
      <div className="grid grid-2">
        <Field label="학교 이름">
          <input className="input" value={f.name} onChange={(e) => set('name', e.target.value)} />
        </Field>
        <Field label="학교 코드" hint="영문 소문자·숫자·- (아이디 접두어로 씀)">
          <input className="input mono" value={f.code} onChange={(e) => set('code', e.target.value.toLowerCase())} />
        </Field>
        <Field label="지역">
          <input className="input" value={f.region} onChange={(e) => set('region', e.target.value)} />
        </Field>
        <Field label="체험 기간(일)" hint="0 이면 이용권 없이 등록">
          <input className="input" type="number" min={0} value={f.trial_days} onChange={(e) => set('trial_days', +e.target.value)} />
        </Field>
        <Field label="담당자">
          <input className="input" value={f.contact_name} onChange={(e) => set('contact_name', e.target.value)} />
        </Field>
        <Field label="담당자 이메일">
          <input className="input" value={f.contact_email} onChange={(e) => set('contact_email', e.target.value)} />
        </Field>
        <Field label="학교 관리자 아이디(선택)">
          <input className="input mono" value={f.admin_username} onChange={(e) => set('admin_username', e.target.value.toLowerCase())} />
        </Field>
        <Field label="학교 관리자 이름">
          <input className="input" value={f.admin_name} onChange={(e) => set('admin_name', e.target.value)} />
        </Field>
      </div>
    </Modal>
  )
}

function SchoolDetail({ school, onClose, onChange }: { school: any; onClose: () => void; onChange: () => void }) {
  const lic = useLoad(() => get<any[]>(`/api/super/schools/${school.id}/licenses`))
  const admins = useLoad(() => get<any[]>(`/api/super/schools/${school.id}/admins`))
  const { busy, run } = useAction()
  const today = new Date().toISOString().slice(0, 10)
  const nextYear = new Date(Date.now() + 365 * 864e5).toISOString().slice(0, 10)
  const [nl, setNl] = useState({ plan: 'school', starts_on: today, ends_on: nextYear, max_teachers: 10, max_students: 300, monthly_ai_budget_usd: 50, screen: true, ai: true })
  const [na, setNa] = useState({ username: '', name: '' })
  const [secret, setSecret] = useState<string | null>(null)
  const [purge, setPurge] = useState('')
  return (
    <Modal title={`${school.name} 관리`} wide onClose={onClose}>
      {secret && <Alert kind="success">{secret}</Alert>}
      <h3>이용권</h3>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>종류</th>
              <th>기간</th>
              <th className="num">교사/학생</th>
              <th>기능</th>
              <th className="num">월 AI 예산</th>
              <th>상태</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {lic.data?.map((l) => (
              <tr key={l.id}>
                <td>{{ trial: '체험판', school: '학교', term: '기간제' }[l.plan as string]}</td>
                <td className="small">
                  {l.starts_on} ~ {l.ends_on}
                </td>
                <td className="num">
                  {l.max_teachers}/{l.max_students}
                </td>
                <td className="small">
                  {l.features?.screen_monitoring !== false && '화면관제 '}
                  {l.features?.ai_practice !== false && 'AI실습'}
                </td>
                <td className="num">{l.monthly_ai_budget_usd ? usd(l.monthly_ai_budget_usd, 0) : '제한 없음'}</td>
                <td>{l.status === 'active' ? <Badge kind="success">유효</Badge> : <Badge>종료</Badge>}</td>
                <td className="num row" style={{ justifyContent: 'flex-end' }}>
                  <button className="btn btn-sm" disabled={busy} onClick={() => run(() => patch(`/api/super/licenses/${l.id}`, { ends_on: new Date(new Date(l.ends_on).getTime() + 365 * 864e5).toISOString().slice(0, 10), status: 'active' }), '1년 갱신했습니다.').then(() => (lic.reload(), onChange()))}>
                    1년 갱신
                  </button>
                  {l.status === 'active' && (
                    <button className="btn btn-sm btn-danger" disabled={busy} onClick={() => confirm('이용권을 종료할까요? 교사·학생이 수업·AI 를 쓸 수 없게 됩니다.') && run(() => patch(`/api/super/licenses/${l.id}`, { status: 'terminated' }), '종료했습니다.').then(() => (lic.reload(), onChange()))}>
                      종료
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card card-pad col">
        <b>새 이용권</b>
        <div className="grid grid-4">
          <Field label="종류">
            <select className="select" value={nl.plan} onChange={(e) => setNl({ ...nl, plan: e.target.value })}>
              <option value="trial">체험판</option>
              <option value="school">학교 라이선스</option>
              <option value="term">기간제</option>
            </select>
          </Field>
          <Field label="시작일">
            <input className="input" type="date" value={nl.starts_on} onChange={(e) => setNl({ ...nl, starts_on: e.target.value })} />
          </Field>
          <Field label="종료일">
            <input className="input" type="date" value={nl.ends_on} onChange={(e) => setNl({ ...nl, ends_on: e.target.value })} />
          </Field>
          <Field label="월 AI 예산(USD, 0=무제한)">
            <input className="input" type="number" min={0} value={nl.monthly_ai_budget_usd} onChange={(e) => setNl({ ...nl, monthly_ai_budget_usd: +e.target.value })} />
          </Field>
          <Field label="최대 교사 수">
            <input className="input" type="number" min={0} value={nl.max_teachers} onChange={(e) => setNl({ ...nl, max_teachers: +e.target.value })} />
          </Field>
          <Field label="최대 학생 수">
            <input className="input" type="number" min={0} value={nl.max_students} onChange={(e) => setNl({ ...nl, max_students: +e.target.value })} />
          </Field>
          <label className="check">
            <input type="checkbox" checked={nl.screen} onChange={(e) => setNl({ ...nl, screen: e.target.checked })} /> 화면 관제
          </label>
          <label className="check">
            <input type="checkbox" checked={nl.ai} onChange={(e) => setNl({ ...nl, ai: e.target.checked })} /> AI 실습
          </label>
        </div>
        <div className="row">
          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={() =>
              run(
                () => post(`/api/super/schools/${school.id}/licenses`, { plan: nl.plan, starts_on: nl.starts_on, ends_on: nl.ends_on, max_teachers: nl.max_teachers, max_students: nl.max_students, monthly_ai_budget_usd: nl.monthly_ai_budget_usd, features: { screen_monitoring: nl.screen, ai_practice: nl.ai } }),
                '이용권을 추가했습니다.',
              ).then(() => (lic.reload(), onChange()))
            }
          >
            이용권 추가
          </button>
        </div>
      </div>
      <h3>학교 관리자</h3>
      <table className="table">
        <tbody>
          {admins.data?.map((a) => (
            <tr key={a.id}>
              <td>{a.name}</td>
              <td className="mono">{a.username}</td>
              <td className="small muted">최근 로그인 {fmtDateTime(a.last_login_at)}</td>
              <td className="num">
                <button className="btn btn-sm" onClick={() => run(() => post(`/api/super/users/${a.id}/reset-password`)).then((r: any) => r && setSecret(`${a.username} 임시 비밀번호: ${r.temp_password}`))}>
                  <KeyRound size={13} /> 비밀번호 초기화
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row">
        <input className="input" placeholder="아이디" value={na.username} onChange={(e) => setNa({ ...na, username: e.target.value.toLowerCase() })} />
        <input className="input" placeholder="이름" value={na.name} onChange={(e) => setNa({ ...na, name: e.target.value })} />
        <button className="btn" disabled={busy || !na.username || !na.name} onClick={() => run(() => post(`/api/super/schools/${school.id}/admins`, na)).then((r: any) => r && (setSecret(`${r.user.username} 임시 비밀번호: ${r.temp_password}`), admins.reload(), setNa({ username: '', name: '' })))}>
          추가
        </button>
      </div>
      <h3>학교 계정</h3>
      <div className="row-wrap">
        {school.is_active ? (
          <button className="btn btn-danger" onClick={() => confirm('학교 계정을 비활성화할까요? 소속 모든 계정의 로그인이 막힙니다.') && run(() => del(`/api/super/schools/${school.id}`), '비활성화했습니다.').then(() => (onChange(), onClose()))}>
            비활성화
          </button>
        ) : (
          <button className="btn" onClick={() => run(() => patch(`/api/super/schools/${school.id}`, { is_active: true }), '다시 사용합니다.').then(() => (onChange(), onClose()))}>
            다시 사용
          </button>
        )}
        <input className="input" style={{ width: 200 }} placeholder={`영구 삭제: ${school.code} 입력`} value={purge} onChange={(e) => setPurge(e.target.value)} />
        <button className="btn btn-danger" disabled={purge !== school.code} onClick={() => run(() => del(`/api/super/schools/${school.id}?purge=true&confirm_code=${encodeURIComponent(purge)}`), '학교와 모든 데이터를 삭제했습니다.').then(() => (onChange(), onClose()))}>
          모든 데이터 영구 삭제
        </button>
      </div>
    </Modal>
  )
}

function AIModels() {
  const prov = useLoad(() => get('/api/super/ai/providers'))
  const models = useLoad(() => get<any[]>('/api/super/ai/models'))
  const { busy, run } = useAction()
  const [edit, setEdit] = useState<any>(null)
  const [adding, setAdding] = useState(false)
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>AI 제공자·모델</h1>
          <p>API 키는 서버 환경변수에만 있고 화면에는 설정 여부만 보입니다. 가격은 제공자 공지가 바뀌면 여기서 고칩니다.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setAdding(true)}>
          <Plus size={15} /> 모델 추가
        </button>
      </div>
      <div className="grid grid-3">
        {prov.data?.providers.map((p: any) => (
          <div className="card card-pad col" key={p.id}>
            <div className="row">
              <b style={{ flex: 1 }}>{p.display_name}</b>
              {p.key_configured ? <Badge kind="success">키 설정됨</Badge> : p.key_status === 'invalid' ? <Badge kind="danger">키 형식 오류</Badge> : <Badge kind="warning">{p.id === 'mock' ? '운영에서 꺼짐' : '키 없음'}</Badge>}
            </div>
            <label className="check small">
              <input type="checkbox" checked={p.enabled} disabled={busy} onChange={(e) => run(() => patch(`/api/super/ai/providers/${p.id}`, { enabled: e.target.checked }), '바꿨습니다.').then(prov.reload)} />
              이 제공자 사용
            </label>
          </div>
        ))}
      </div>
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>모델</th>
              <th>제공자</th>
              <th className="num">입력 $/1M</th>
              <th className="num">출력 $/1M</th>
              <th className="num">캐시 쓰기/읽기</th>
              <th>가격 확인일</th>
              <th className="num">최대 출력</th>
              <th>사용</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {models.data?.map((m) => (
              <tr key={m.id}>
                <td>
                  <b>{m.display_name}</b>
                  <div className="tiny mono muted">{m.model_id}</div>
                </td>
                <td>{m.provider_id}</td>
                <td className="num">{m.input_price_per_mtok}</td>
                <td className="num">{m.output_price_per_mtok}</td>
                <td className="num small" title="비어 있으면 입력가 × 1.25 / × 0.1">
                  {m.cache_write_price_per_mtok ?? <span className="muted">×1.25</span>} / {m.cache_read_price_per_mtok ?? <span className="muted">×0.1</span>}
                </td>
                <td>{m.price_checked_on ? fmtDate(m.price_checked_on) : m.provider_id === 'mock' ? '-' : <Badge kind="warning">가격 확인 필요</Badge>}</td>
                <td className="num">{num(m.max_output_tokens)}</td>
                <td>{m.enabled ? <Badge kind="success">켬</Badge> : <Badge>끔</Badge>}</td>
                <td className="num">
                  <button className="btn btn-sm" onClick={() => setEdit({ ...m })}>
                    수정
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(edit || adding) && (
        <ModelForm
          model={edit}
          onClose={() => (setEdit(null), setAdding(false))}
          onSave={async (body) => {
            const r = await run(() => (edit ? patch(`/api/super/ai/models/${edit.id}`, body) : post('/api/super/ai/models', body)), '저장했습니다.')
            if (r) {
              setEdit(null)
              setAdding(false)
              models.reload()
            }
          }}
        />
      )}
    </div>
  )
}

function ModelForm({ model, onClose, onSave }: { model: any; onClose: () => void; onSave: (b: any) => void }) {
  const [f, setF] = useState<any>(
    model || { provider_id: 'anthropic', model_id: '', display_name: '', enabled: true, input_price_per_mtok: 0, output_price_per_mtok: 0, price_checked_on: new Date().toISOString().slice(0, 10), max_output_tokens: 4096, options: {}, sort_order: 100 },
  )
  const [opts, setOpts] = useState(JSON.stringify(f.options || {}, null, 0))
  const [err, setErr] = useState('')
  return (
    <Modal
      title={model ? `${model.display_name} 수정` : '모델 추가'}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>
            취소
          </button>
          <button
            className="btn btn-primary"
            onClick={() => {
              try {
                const o = JSON.parse(opts || '{}')
                const body: any = { ...f, options: o, price_checked_on: f.price_checked_on || null }
                if (model) {
                  delete body.id
                  delete body.provider_id
                  delete body.model_id
                }
                onSave(body)
              } catch {
                setErr('옵션은 JSON 형식이어야 합니다.')
              }
            }}
          >
            저장
          </button>
        </>
      }
    >
      {err && <Alert kind="danger">{err}</Alert>}
      <div className="grid grid-2">
        {!model && (
          <>
            <Field label="제공자">
              <select className="select" value={f.provider_id} onChange={(e) => setF({ ...f, provider_id: e.target.value })}>
                <option value="anthropic">anthropic</option>
                <option value="openai">openai</option>
                <option value="mock">mock</option>
              </select>
            </Field>
            <Field label="모델 ID(API 문자열)">
              <input className="input mono" value={f.model_id} onChange={(e) => setF({ ...f, model_id: e.target.value })} />
            </Field>
          </>
        )}
        <Field label="표시 이름">
          <input className="input" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} />
        </Field>
        <Field label="최대 출력 토큰">
          <input className="input" type="number" value={f.max_output_tokens} onChange={(e) => setF({ ...f, max_output_tokens: +e.target.value })} />
        </Field>
        <Field label="입력 가격($/100만 토큰)">
          <input className="input" type="number" step="0.01" value={f.input_price_per_mtok} onChange={(e) => setF({ ...f, input_price_per_mtok: +e.target.value })} />
        </Field>
        <Field label="출력 가격($/100만 토큰)">
          <input className="input" type="number" step="0.01" value={f.output_price_per_mtok} onChange={(e) => setF({ ...f, output_price_per_mtok: +e.target.value })} />
        </Field>
        <Field label="캐시 쓰기 가격($/100만, 비우면 입력×1.25)">
          <input className="input" type="number" step="0.01" value={f.cache_write_price_per_mtok ?? ''} onChange={(e) => setF({ ...f, cache_write_price_per_mtok: e.target.value === '' ? null : +e.target.value })} />
        </Field>
        <Field label="캐시 읽기 가격($/100만, 비우면 입력×0.1)">
          <input className="input" type="number" step="0.01" value={f.cache_read_price_per_mtok ?? ''} onChange={(e) => setF({ ...f, cache_read_price_per_mtok: e.target.value === '' ? null : +e.target.value })} />
        </Field>
        <Field label="가격 확인일">
          <input className="input" type="date" value={f.price_checked_on || ''} onChange={(e) => setF({ ...f, price_checked_on: e.target.value })} />
        </Field>
        <Field label="정렬 순서">
          <input className="input" type="number" value={f.sort_order} onChange={(e) => setF({ ...f, sort_order: +e.target.value })} />
        </Field>
      </div>
      <Field label="요청 옵션(JSON)" hint='예: {"effort":"low","fallbacks":"default"} (Claude), {"reasoning_effort":"low"} (OpenAI)'>
        <input className="input mono" value={opts} onChange={(e) => setOpts(e.target.value)} />
      </Field>
      <label className="check">
        <input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} /> 사용
      </label>
    </Modal>
  )
}

function Usage() {
  const [days, setDays] = useState(30)
  const { data } = useLoad(() => get(`/api/super/usage?days=${days}`), [days])
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>AI 사용량·비용</h1>
          <p>비용은 모델 가격표(100만 토큰당 단가) × 실제 토큰 수로 계산한 추정치입니다. 실제 청구액은 제공자 콘솔에서 확인하세요.</p>
        </div>
        <select className="select" style={{ width: 140 }} value={days} onChange={(e) => setDays(+e.target.value)}>
          <option value={7}>최근 7일</option>
          <option value={30}>최근 30일</option>
          <option value={90}>최근 90일</option>
        </select>
      </div>
      {data && (
        <>
          <div className="grid grid-3">
            <Stat label="기간 비용(추정)" value={usd(data.daily.reduce((a: number, d: any) => a + d.cost_usd, 0), 4)} />
            <Stat label="프롬프트 캐시로 아낀 금액" value={usd(data.cache_saved_usd, 4)} sub={`캐시에서 읽은 토큰 ${num(data.cache_read_tokens)}`} />
            <Stat label="요청 수" value={num(data.by_provider.reduce((a: number, r: any) => a + r.requests, 0))} />
          </div>
          <div className="card">
            <div className="card-head">
              <h3>일별 비용</h3>
            </div>
            <div className="card-pad">
              <Bars data={data.daily.map((d: any) => ({ key: d.date.slice(5), value: d.cost_usd }))} label={(v) => usd(v)} />
            </div>
          </div>
          <div className="grid grid-2">
            <UsageTable title="제공자별" rows={data.by_provider} cols={[['provider', '제공자']]} />
            <UsageTable title="모델별" rows={data.by_model} cols={[['model', '모델']]} />
          </div>
          <div className="card table-wrap">
            <div className="card-head">
              <h3>학교별</h3>
            </div>
            <table className="table">
              <thead>
                <tr>
                  <th>학교</th>
                  <th className="num">요청</th>
                  <th className="num">입력 토큰</th>
                  <th className="num">출력 토큰</th>
                  <th className="num">기간 비용</th>
                  <th className="num">이번 달</th>
                  <th className="num">이번 달 예상</th>
                </tr>
              </thead>
              <tbody>
                {data.by_school.map((r: any) => (
                  <tr key={r.school_id}>
                    <td>{r.school_name}</td>
                    <td className="num">{num(r.requests)}</td>
                    <td className="num">{num(r.input_tokens)}</td>
                    <td className="num">{num(r.output_tokens)}</td>
                    <td className="num">{usd(r.cost_usd)}</td>
                    <td className="num">{usd(r.month_cost_usd)}</td>
                    <td className="num">{usd(r.month_projected_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!data.by_school.length && <Empty>사용 기록이 없습니다.</Empty>}
          </div>
        </>
      )}
    </div>
  )
}

function UsageTable({ title, rows, cols }: { title: string; rows: any[]; cols: [string, string][] }) {
  return (
    <div className="card table-wrap">
      <div className="card-head">
        <h3>{title}</h3>
      </div>
      <table className="table">
        <thead>
          <tr>
            {cols.map(([, l]) => (
              <th key={l}>{l}</th>
            ))}
            <th className="num">요청</th>
            <th className="num">토큰(입/출)</th>
            <th className="num">비용</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map(([k]) => (
                <td key={k} className="mono small">
                  {r[k]}
                </td>
              ))}
              <td className="num">{num(r.requests)}</td>
              <td className="num">
                {num(r.input_tokens)} / {num(r.output_tokens)}
              </td>
              <td className="num">{usd(r.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <Empty>기록 없음</Empty>}
    </div>
  )
}

function Errors() {
  const { data } = useLoad(() => get('/api/super/errors'))
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>오류·장애</h1>
          <p>서버 오류(500), AI 제공자 실패, 실시간 연결 오류</p>
        </div>
      </div>
      {data && (
        <>
          <div className="grid grid-2">
            <div className="card card-pad col">
              <b>7일 오류 종류</b>
              {data.by_kind_7d.length ? data.by_kind_7d.map((k: any) => <div key={k.kind} className="row"><span style={{ flex: 1 }} className="mono">{k.kind}</span><b>{k.count}</b></div>) : <span className="muted">없음</span>}
            </div>
            <div className="card card-pad col">
              <b>7일 AI 실패 원인</b>
              {data.ai_failures_7d.length ? data.ai_failures_7d.map((k: any) => <div key={k.code} className="row"><span style={{ flex: 1 }} className="mono">{k.code}</span><b>{k.count}</b></div>) : <span className="muted">없음</span>}
            </div>
          </div>
          <div className="card table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>시각</th>
                  <th>종류</th>
                  <th>경로</th>
                  <th>내용</th>
                </tr>
              </thead>
              <tbody>
                {data.recent.map((e: any) => (
                  <tr key={e.id}>
                    <td className="nowrap small">{fmtDateTime(e.created_at)}</td>
                    <td className="mono small">{e.kind}</td>
                    <td className="mono small">{e.path}</td>
                    <td className="small">{e.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!data.recent.length && <Empty>오류 기록이 없습니다.</Empty>}
          </div>
        </>
      )}
    </div>
  )
}

function Admins() {
  const { data, reload } = useLoad(() => get<any[]>('/api/super/admins'))
  const [f, setF] = useState({ username: '', name: '', password: '' })
  const { busy, run } = useAction()
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>최고 관리자 권한</h1>
          <p>최고 관리자는 모든 학교의 통계·라이선스·AI 설정을 바꿀 수 있습니다. 꼭 필요한 사람만 추가하세요.</p>
        </div>
      </div>
      <div className="card table-wrap">
        <table className="table">
          <tbody>
            {data?.map((a) => (
              <tr key={a.id}>
                <td>{a.name}</td>
                <td className="mono">{a.username}</td>
                <td className="small muted">최근 로그인 {fmtDateTime(a.last_login_at)}</td>
                <td>{a.is_active ? <Badge kind="success">사용</Badge> : <Badge>중지</Badge>}</td>
                <td className="num">
                  <button className="btn btn-sm" onClick={() => run(() => patch(`/api/super/admins/${a.id}`, { is_active: !a.is_active }), '바꿨습니다.').then(reload)}>
                    {a.is_active ? '사용 중지' : '다시 사용'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card card-pad row-wrap">
        <input className="input" style={{ width: 160 }} placeholder="아이디" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value.toLowerCase() })} />
        <input className="input" style={{ width: 160 }} placeholder="이름" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input className="input" style={{ width: 200 }} type="password" placeholder="비밀번호(8자 이상)" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post('/api/super/admins', f), '추가했습니다.').then((r) => r && (reload(), setF({ username: '', name: '', password: '' })))}>
          최고 관리자 추가
        </button>
      </div>
    </div>
  )
}

export function AuditTable({ rows }: { rows: any[] }) {
  return (
    <div className="card table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>시각</th>
            <th>사용자</th>
            <th>동작</th>
            <th>대상</th>
            <th>내용</th>
            <th>IP</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id}>
              <td className="nowrap small">{fmtDateTime(a.created_at)}</td>
              <td className="small">{a.actor ?? (a.actor_id ? `#${a.actor_id}` : '시스템')}</td>
              <td className="mono small">{a.action}</td>
              <td className="small">{a.target_type ? `${a.target_type}#${a.target_id}` : ''}</td>
              <td className="small mono ellipsis" style={{ maxWidth: 360 }} title={JSON.stringify(a.details)}>
                {JSON.stringify(a.details)}
              </td>
              <td className="small mono">{a.ip}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <Empty>기록이 없습니다.</Empty>}
    </div>
  )
}

function Audit() {
  const [action, setAction] = useState('')
  const { data } = useLoad(() => get<any[]>(`/api/super/audit${action ? `?action=${encodeURIComponent(action)}` : ''}`), [action])
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>감사 기록</h1>
          <p>로그인, 관리자 변경, 정책 변경, 학생 대화 열람 등</p>
        </div>
        <select className="select" style={{ width: 200 }} value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">전체</option>
          <option value="auth">로그인</option>
          <option value="policy">정책 변경</option>
          <option value="license">라이선스</option>
          <option value="ai">AI 대화 열람·모델</option>
          <option value="school">학교</option>
          <option value="session">수업</option>
        </select>
      </div>
      <AuditTable rows={data || []} />
    </div>
  )
}
