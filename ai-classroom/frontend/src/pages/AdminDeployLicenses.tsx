// 학교 관리자: 배포 이용량·Claude Code 이용권·비용 / 최고 관리자: 배포 서비스·이용권 정책 확인·전체 비용
import { useState } from 'react'
import { ExternalLink, Plus, RotateCcw, ShieldCheck, Trash2, UserPlus } from 'lucide-react'
import { Alert, Badge, Empty, Field, Modal, Stat, useAction, useLoad } from '../components/ui'
import { del, get, patch, post, put } from '../lib/api'
import { fmtDateTime, num } from '../lib/format'

const mb = (b: number) => `${(b / 1024 / 1024).toFixed(1)}MB`
const money = (v: number | null | undefined) => (v == null ? '-' : `$${v.toFixed(2)}`)

function UsageBar({ used, limit }: { used: number; limit: number }) {
  const pct = limit ? Math.min(100, (used / limit) * 100) : 0
  return (
    <div className="col" style={{ gap: 4 }}>
      <div className="progress">
        <i style={{ width: `${pct}%`, background: pct > 90 ? 'var(--danger)' : undefined }} />
      </div>
      <span className="tiny muted">
        {mb(used)} / {mb(limit)} ({pct.toFixed(0)}%)
      </span>
    </div>
  )
}

// ── 학교 관리자 ──

export function SchoolDeployLicenses() {
  const usage = useLoad(() => get('/api/school/deploy-usage'))
  const lic = useLoad(() => get('/api/school/ai-licenses'))
  const [creating, setCreating] = useState(false)
  const [assignFor, setAssignFor] = useState<any>(null)
  const [cost, setCost] = useState({ license_id: '', month: new Date().toISOString().slice(0, 7), amount_usd: 0, kind: 'actual', note: '' })
  const { run, busy } = useAction()
  const u = usage.data
  const d = lic.data
  const enabledModes = d ? Object.entries(d.state.modes).filter(([, m]: any) => m.verified && m.allowed).map(([k]) => k) : []
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>배포·AI 이용권</h1>
          <p>학생 프로젝트 임시 배포 이용량과 Claude Code 이용권·비용을 관리합니다. 보관 기간·용량 한도는 'AI·개인정보 정책'에서 바꿉니다.</p>
        </div>
      </div>
      {u && (
        <div className="grid grid-4">
          <Stat label="배포 중인 사이트" value={num(u.live)} sub={`전체 프로젝트 ${u.projects}개 · 만료 ${u.expired}개`} />
          <Stat label="최근 7일 배포" value={num(u.deploys_7d)} sub={`실패 ${u.failed_7d}건`} />
          <div className="card stat" style={{ gridColumn: 'span 2' }}>
            <div className="stat-label">학교 배포 저장 용량</div>
            <UsageBar used={u.storage_bytes} limit={u.storage_limit_bytes} />
          </div>
        </div>
      )}
      <div className="card">
        <div className="card-head">
          <h3>Claude Code 이용권</h3>
          <button className="btn btn-sm btn-primary" disabled={!enabledModes.length} onClick={() => setCreating(true)}>
            <Plus size={13} /> 이용권 등록
          </button>
        </div>
        <div className="card-pad col">
          {!enabledModes.length && (
            <Alert kind="warning">
              아직 쓸 수 있는 이용 방식이 없습니다. 중·고등학생(미성년자)의 Claude Code 이용 조건을 서비스 운영자가 Anthropic 공식 정책으로 확인·기록한 방식만 켜집니다. 개인 구독(Pro·Max)은 Anthropic 약관상 만 18세 이상만 이용할 수 있습니다.
            </Alert>
          )}
          <Alert kind="info">관제 툴은 이용권을 기록·배정·집계만 합니다. Claude 계정 비밀번호·로그인 정보·API 키는 받지 않으며, 계정 하나를 여러 학생이 함께 쓰는 것은 약관상 금지입니다.</Alert>
        </div>
        {d?.licenses.length ? (
          <table className="table">
            <thead>
              <tr>
                <th>이름</th>
                <th>방식</th>
                <th>기간</th>
                <th className="num">좌석(배정/전체)</th>
                <th className="num">월 예산</th>
                <th className="num">예상 월 비용</th>
                <th>상태</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {d.licenses.map((l: any) => (
                <tr key={l.id}>
                  <td>
                    <b>{l.name}</b>
                  </td>
                  <td className="small">{l.billing_mode_label}</td>
                  <td className="small">
                    {l.starts_on} ~ {l.ends_on}
                  </td>
                  <td className="num">
                    {l.assigned} / {l.seats || '∞'}
                  </td>
                  <td className="num">{money(l.monthly_budget_usd)}</td>
                  <td className="num">{money(l.est_monthly_cost_usd)}</td>
                  <td>{l.active ? <Badge kind="success">사용 중</Badge> : <Badge>{l.status === 'ended' ? '종료' : '기간 아님'}</Badge>}</td>
                  <td className="num nowrap">
                    <button className="btn btn-sm" onClick={() => setAssignFor(l)}>
                      <UserPlus size={13} /> 배정
                    </button>
                    {l.status === 'active' && (
                      <button className="btn btn-sm btn-ghost" onClick={() => confirm('이용권을 종료할까요? 배정이 모두 회수됩니다.') && run(() => patch(`/api/school/ai-licenses/${l.id}`, { status: 'ended' }), '종료했습니다.').then(lic.reload)}>
                        종료
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty>등록된 이용권이 없습니다.</Empty>
        )}
      </div>
      <div className="card">
        <div className="card-head">
          <h3>이용권 비용(월별)</h3>
        </div>
        <div className="card-pad col">
          <Alert kind="info">'실제'는 청구서·공식 이용 내역의 금액, '예상'은 계약 조건으로 계산한 금액입니다. 공식 이용 데이터 자동 연동은 아직 없으므로 청구서 금액을 직접 입력합니다.</Alert>
          <div className="row-wrap">
            <select className="select" style={{ width: 180 }} value={cost.license_id} onChange={(e) => setCost({ ...cost, license_id: e.target.value })}>
              <option value="">이용권 선택(선택)</option>
              {d?.licenses.map((l: any) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
            <input className="input" style={{ width: 120 }} type="month" value={cost.month} onChange={(e) => setCost({ ...cost, month: e.target.value })} />
            <select className="select" style={{ width: 100 }} value={cost.kind} onChange={(e) => setCost({ ...cost, kind: e.target.value })}>
              <option value="actual">실제</option>
              <option value="estimate">예상</option>
            </select>
            <input className="input" style={{ width: 110 }} type="number" min={0} step="0.01" value={cost.amount_usd} onChange={(e) => setCost({ ...cost, amount_usd: +e.target.value })} />
            <input className="input" style={{ width: 200 }} placeholder="메모(청구서 번호 등)" value={cost.note} onChange={(e) => setCost({ ...cost, note: e.target.value })} />
            <button className="btn" disabled={busy} onClick={() => run(() => post('/api/school/ai-cost-records', { ...cost, license_id: cost.license_id ? +cost.license_id : null }), '기록했습니다.').then(lic.reload)}>
              추가
            </button>
          </div>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>월</th>
              <th className="num">실제</th>
              <th className="num">예상</th>
            </tr>
          </thead>
          <tbody>
            {d?.cost_summary.map((c: any) => (
              <tr key={c.month}>
                <td>{c.month}</td>
                <td className="num">{money(c.actual_usd)}</td>
                <td className="num">{money(c.estimate_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!!d?.cost_records.length && (
          <div className="card-pad small">
            {d.cost_records.slice(0, 20).map((r: any) => (
              <div key={r.id} className="row">
                <span>{r.month}</span>
                <Badge kind={r.kind === 'actual' ? 'success' : undefined}>{r.kind === 'actual' ? '실제' : '예상'}</Badge>
                <span>{money(r.amount_usd)}</span>
                <span className="muted">{r.note}</span>
                <span className="spacer" />
                <button className="btn btn-ghost btn-sm btn-icon" onClick={() => run(() => del(`/api/school/ai-cost-records/${r.id}`)).then(lic.reload)}>
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
      {creating && <LicenseForm modes={enabledModes} labels={d.mode_labels} onClose={() => setCreating(false)} onDone={() => (setCreating(false), lic.reload())} />}
      {assignFor && <AssignModal lic={assignFor} onClose={() => (setAssignFor(null), lic.reload())} />}
    </div>
  )
}

function LicenseForm({ modes, labels, onClose, onDone }: { modes: string[]; labels: Record<string, string>; onClose: () => void; onDone: () => void }) {
  const today = new Date().toISOString().slice(0, 10)
  const [f, setF] = useState<any>({ billing_mode: modes[0], name: 'Claude Code', seats: 30, starts_on: today, ends_on: new Date(Date.now() + 180 * 864e5).toISOString().slice(0, 10), monthly_budget_usd: 0, est_monthly_cost_usd: 0, note: '' })
  const { run, busy } = useAction()
  return (
    <Modal
      title="이용권 등록"
      onClose={onClose}
      footer={
        <button className="btn btn-primary" disabled={busy} onClick={() => run(() => post('/api/school/ai-licenses', f), '등록했습니다.').then((r) => r && onDone())}>
          등록
        </button>
      }
    >
      <div className="grid grid-2">
        <Field label="이용 방식">
          <select className="select" value={f.billing_mode} onChange={(e) => setF({ ...f, billing_mode: e.target.value })}>
            {modes.map((m) => (
              <option key={m} value={m}>
                {labels[m]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="이름">
          <input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </Field>
        <Field label="좌석 수(0 = 제한 없음)">
          <input className="input" type="number" min={0} value={f.seats} onChange={(e) => setF({ ...f, seats: +e.target.value })} />
        </Field>
        <Field label="월 예산(USD)">
          <input className="input" type="number" min={0} value={f.monthly_budget_usd} onChange={(e) => setF({ ...f, monthly_budget_usd: +e.target.value })} />
        </Field>
        <Field label="시작일">
          <input className="input" type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} />
        </Field>
        <Field label="종료일">
          <input className="input" type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} />
        </Field>
        <Field label="예상 월 비용(USD, 계약 기준)">
          <input className="input" type="number" min={0} value={f.est_monthly_cost_usd} onChange={(e) => setF({ ...f, est_monthly_cost_usd: +e.target.value })} />
        </Field>
      </div>
      <Field label="메모(계약·담당자 등)">
        <textarea className="textarea" rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      </Field>
    </Modal>
  )
}

function AssignModal({ lic, onClose }: { lic: any; onClose: () => void }) {
  const rows = useLoad(() => get<any[]>(`/api/school/ai-licenses/${lic.id}/assignments`))
  const [q, setQ] = useState('')
  const users = useLoad(() => get<any[]>(`/api/school/users?role=student${q ? `&q=${encodeURIComponent(q)}` : ''}`), [q])
  const { run } = useAction()
  const active = new Set((rows.data || []).filter((r) => r.status === 'active').map((r) => r.user_id))
  return (
    <Modal title={`${lic.name} 배정`} wide onClose={onClose}>
      <div className="grid grid-2">
        <div className="col">
          <b>배정된 사람 {active.size}{lic.seats ? ` / ${lic.seats}석` : ''}</b>
          <div className="card" style={{ maxHeight: 380, overflowY: 'auto' }}>
            <table className="table">
              <tbody>
                {rows.data?.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {r.name} <span className="tiny muted">{r.student_number}</span>
                    </td>
                    <td>{r.status === 'active' ? <Badge kind="success">배정</Badge> : <Badge>회수 {fmtDateTime(r.revoked_at)}</Badge>}</td>
                    <td className="num">
                      {r.status === 'active' && (
                        <button className="btn btn-sm btn-ghost" onClick={() => run(() => del(`/api/school/ai-licenses/${lic.id}/assignments/${r.id}`)).then(rows.reload)}>
                          회수
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="col">
          <input className="input" placeholder="학생 검색" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="card" style={{ maxHeight: 380, overflowY: 'auto' }}>
            <table className="table">
              <tbody>
                {users.data
                  ?.filter((u) => !active.has(u.id))
                  .map((u) => (
                    <tr key={u.id}>
                      <td>
                        {u.name} <span className="tiny muted">{u.student_number}</span>
                      </td>
                      <td className="num">
                        <button className="btn btn-sm" onClick={() => run(() => post(`/api/school/ai-licenses/${lic.id}/assignments`, { user_ids: [u.id] })).then(rows.reload)}>
                          배정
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

// ── 최고 관리자 ──

export function SuperDeploy() {
  const { data, reload } = useLoad(() => get('/api/super/deploy'))
  const { run } = useAction()
  if (!data) return <div className="page">불러오는 중…</div>
  const p = data.provider
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>배포 서비스</h1>
          <p>학생 프로젝트 임시 배포 인프라 상태. 접속 키는 서버 환경변수에만 있고 화면에는 설정 여부만 보입니다.</p>
        </div>
      </div>
      <div className="grid grid-3">
        {p.providers.map((x: any) => (
          <div key={x.id} className="card card-pad col">
            <div className="row">
              <b style={{ flex: 1 }}>{x.label}</b>
              {p.active === x.id && <Badge kind="accent">사용 중</Badge>}
            </div>
            {x.configured ? <Badge kind="success">설정됨</Badge> : <Badge kind="warning">설정 안 됨</Badge>}
          </div>
        ))}
        <Stat label="대기·처리 중 작업" value={num(data.queued_jobs)} />
      </div>
      <div className="card card-pad col small">
        <div>
          학생 사이트 주소 형식: <span className="mono">{p.url_template}</span>
        </div>
        {p.active === 'local' && <Alert kind="warning">지금은 개발용 로컬 미리보기 서버를 씁니다. 운영에서는 Cloudflare R2 + Workers(DEPLOY_PROVIDER=cloudflare_r2)와 운영 서비스와 다른 미리보기 도메인을 설정하세요. 설정 방법은 deploy/preview-worker/wrangler.toml 에 있습니다.</Alert>}
      </div>
      <div className="card table-wrap">
        <div className="card-head">
          <h3>학교별 배포 이용량</h3>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>학교</th>
              <th className="num">배포 중</th>
              <th className="num">7일 배포</th>
              <th className="num">7일 실패</th>
              <th>저장 용량</th>
            </tr>
          </thead>
          <tbody>
            {data.schools.map((s: any) => (
              <tr key={s.school_id}>
                <td>{s.school_name}</td>
                <td className="num">{s.live}</td>
                <td className="num">{s.deploys_7d}</td>
                <td className="num">{s.failed_7d}</td>
                <td style={{ minWidth: 200 }}>
                  <UsageBar used={s.storage_bytes} limit={s.storage_limit_bytes} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card table-wrap">
        <div className="card-head">
          <h3>실패한 작업</h3>
        </div>
        <table className="table">
          <tbody>
            {data.failed_jobs.map((j: any) => (
              <tr key={j.id}>
                <td className="small nowrap">{fmtDateTime(j.created_at)}</td>
                <td>{j.kind === 'deploy' ? '배포' : '삭제'}</td>
                <td className="mono small">{j.site_id}</td>
                <td className="small">{j.last_error}</td>
                <td className="num">
                  {j.kind === 'delete' && (
                    <button className="btn btn-sm" onClick={() => run(() => post(`/api/super/deploy/jobs/${j.id}/retry`), '다시 시도합니다.').then(reload)}>
                      <RotateCcw size={13} /> 다시
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data.failed_jobs.length && <Empty>실패한 작업이 없습니다.</Empty>}
      </div>
    </div>
  )
}

export function SuperLicenses() {
  const pol = useLoad(() => get('/api/super/ai-licenses/policy'))
  const all = useLoad(() => get('/api/super/ai-licenses'))
  const [edit, setEdit] = useState<any>(null)
  const { run, busy } = useAction()
  if (!pol.data) return <div className="page">불러오는 중…</div>
  const st = pol.data.state
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Claude Code 이용권</h1>
          <p>학교별 이용 방식·좌석·비용. 미성년자 이용 정책을 확인·기록한 방식만 학교가 쓸 수 있습니다.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setEdit(JSON.parse(JSON.stringify(st.modes)))}>
          <ShieldCheck size={15} /> 정책 확인 기록
        </button>
      </div>
      <div className="card">
        <div className="card-head">
          <h3>공식 정책 조사 요약({pol.data.researched_on})</h3>
        </div>
        <div className="card-pad col">
          <Alert kind="warning">정책은 바뀔 수 있습니다. 아래 원문을 직접 확인하고, 필요하면 Anthropic 에 서면으로 문의한 뒤 기록하세요. 이 요약은 법률 검토를 대신하지 않습니다.</Alert>
          {pol.data.findings.map((f: any, i: number) => (
            <div key={i} className="q-item">
              <b>{f.topic}</b>
              <span className="small">{f.finding}</span>
              <div className="row-wrap tiny">
                {f.sources.map((u: string) => (
                  <a key={u} href={u} target="_blank" rel="noopener noreferrer" className="row" style={{ gap: 3 }}>
                    <ExternalLink size={11} /> {u.replace(/^https:\/\//, '').slice(0, 60)}
                  </a>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="card table-wrap">
        <div className="card-head">
          <h3>이용 방식별 상태</h3>
          <span className="small muted">{st.verified_by ? `${st.verified_by} · ${fmtDateTime(st.verified_at)}` : '기록 없음'}</span>
        </div>
        <table className="table">
          <tbody>
            {Object.entries(st.modes).map(([k, m]: any) => (
              <tr key={k}>
                <td>{pol.data.mode_labels[k]}</td>
                <td>{m.verified ? <Badge kind="info">확인함</Badge> : <Badge>미확인</Badge>}</td>
                <td>{m.allowed ? <Badge kind="success">허용</Badge> : <Badge kind="warning">사용 안 함</Badge>}</td>
                <td className="small muted">{m.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card table-wrap">
        <div className="card-head">
          <h3>학교별 이용권</h3>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>학교</th>
              <th>이름</th>
              <th>방식</th>
              <th className="num">배정/좌석</th>
              <th>기간</th>
              <th className="num">월 예산</th>
            </tr>
          </thead>
          <tbody>
            {all.data?.licenses.map((l: any) => (
              <tr key={l.id}>
                <td>{l.school_name}</td>
                <td>{l.name}</td>
                <td className="small">{l.billing_mode_label}</td>
                <td className="num">
                  {l.assigned}/{l.seats || '∞'}
                </td>
                <td className="small">
                  {l.starts_on} ~ {l.ends_on} {!l.active && <Badge>비활성</Badge>}
                </td>
                <td className="num">{money(l.monthly_budget_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!all.data?.licenses.length && <Empty>등록된 이용권이 없습니다.</Empty>}
      </div>
      <div className="card table-wrap">
        <div className="card-head">
          <h3>학교별 월 비용(실제·예상 구분)</h3>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>월</th>
              <th>학교</th>
              <th className="num">실제</th>
              <th className="num">예상</th>
              <th className="num">예산</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {all.data?.costs.map((c: any, i: number) => (
              <tr key={i}>
                <td>{c.month}</td>
                <td>{c.school_name}</td>
                <td className="num">{money(c.actual_usd)}</td>
                <td className="num">{money(c.estimate_usd)}</td>
                <td className="num">{c.budget_usd ? money(c.budget_usd) : '-'}</td>
                <td>{c.over_budget && <Badge kind="danger">예산 초과</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!all.data?.costs.length && <Empty>비용 기록이 없습니다.</Empty>}
      </div>
      {edit && (
        <Modal
          title="정책 확인 기록"
          onClose={() => setEdit(null)}
          footer={
            <button className="btn btn-primary" disabled={busy} onClick={() => run(() => put('/api/super/ai-licenses/policy', { modes: edit }), '기록했습니다.').then((r) => r && (setEdit(null), pol.reload(), all.reload()))}>
              저장
            </button>
          }
        >
          <Alert kind="warning">'허용'은 공식 정책을 확인하고 근거를 적은 경우에만 켤 수 있습니다. 확인되지 않은 방식은 꺼 두세요.</Alert>
          {Object.entries(edit).map(([k, m]: any) => (
            <div key={k} className="q-item">
              <b>{pol.data.mode_labels[k]}</b>
              <div className="row">
                <label className="check small">
                  <input type="checkbox" checked={m.verified} onChange={(e) => setEdit({ ...edit, [k]: { ...m, verified: e.target.checked, allowed: e.target.checked && m.allowed } })} /> 공식 정책 확인함
                </label>
                <label className="check small">
                  <input type="checkbox" checked={m.allowed} disabled={!m.verified} onChange={(e) => setEdit({ ...edit, [k]: { ...m, allowed: e.target.checked } })} /> 학교에서 사용 허용
                </label>
              </div>
              <input className="input" placeholder="근거(확인한 문서 주소, Anthropic 답변 날짜 등)" value={m.note} onChange={(e) => setEdit({ ...edit, [k]: { ...m, note: e.target.value } })} />
            </div>
          ))}
        </Modal>
      )}
    </div>
  )
}
