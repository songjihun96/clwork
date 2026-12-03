import { useState } from 'react'
import type { Ctx } from '../App'
import { ago, api, Status, Switch, toast, Top, useData } from '../lib'
import type { Page, Role, Service, ServiceAccess, User } from '../types'

export default function Admins({ ctx }: { ctx: Ctx }) {
  const users = useData<User[]>('/users')
  const roles = useData<Role[]>('/roles')
  const svcs = useData<Page<Service>>('/services?size=100')
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const manage = ctx.can('users:manage')
  const svcName = (id: string) => svcs.data?.items.find((s) => s.id === id)?.name ?? '삭제된 서비스'

  return (
    <>
      <Top title="관리자 계정" sub={manage ? '계정 만들기·역할·서비스 권한' : '보기 전용 (바꾸기는 대표만)'}
        right={manage && !adding ? <button className="btn sm primary" onClick={() => setAdding(true)}>계정 만들기</button> : undefined} />
      <div className="page">
        {adding && roles.data && svcs.data && <CreateUser roles={roles.data} services={svcs.data.items}
          onClose={() => setAdding(false)} onDone={() => { setAdding(false); users.reload() }} />}
        {users.error && <div className="notice bad">{users.error}</div>}
        <div className="card list">
          {users.data?.map((u) => (
            <div key={u.id}>
              <button className="list-row w-full border-0 bg-transparent text-left" aria-expanded={open === u.id} onClick={() => setOpen(open === u.id ? null : u.id)}>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 font-semibold">{u.name}<span className="badge gray">{u.role_label}</span>
                    {u.id === ctx.me.id && <span className="badge">나</span>}</div>
                  <div className="truncate text-xs text-ink-3">{u.email} · 마지막 로그인 {u.last_login_at ? ago(u.last_login_at) : '없음'}
                    {!['owner', 'admin'].includes(u.role) && ` · 서비스 ${u.service_access.length}개`}</div>
                </div>
                {u.locked ? <Status level="warn" text="잠김" /> : !u.is_active ? <Status level="unknown" text="꺼짐" />
                  : u.must_change_password ? <Status level="info" text="첫 로그인 전" /> : <Status level="ok" text="사용 중" />}
              </button>
              {open === u.id && roles.data && svcs.data && (manage
                ? <EditUser u={u} me={ctx.me.id} roles={roles.data} services={svcs.data.items} onDone={() => users.reload()} />
                : <div className="list-row block text-sm text-ink-2">{u.service_access.map((a) => `${svcName(a.service_id)}(${a.access_level === 'manage' ? '관리' : '보기'})`).join(', ') || '모든 서비스(역할 기준)'}</div>)}
            </div>
          ))}
        </div>
        {roles.data && <>
          <div className="section-title">역할</div>
          <div className="card list">
            {roles.data.map((r) => (
              <div key={r.id} className="list-row">
                <div className="min-w-0 flex-1">
                  <div className="font-semibold">{r.label} <span className="font-mono text-xs text-ink-3">{r.name}</span></div>
                  <div className="text-xs text-ink-3">{r.description} · {r.all_services ? '모든 서비스' : '맡은 서비스만'} · 권한 {r.permissions.length}개</div>
                </div>
              </div>
            ))}
          </div>
        </>}
      </div>
    </>
  )
}

function AccessPicker({ services, value, onChange }: { services: Service[]; value: ServiceAccess[]; onChange: (v: ServiceAccess[]) => void }) {
  const get = (id: string) => value.find((a) => a.service_id === id)?.access_level ?? ''
  const set = (id: string, lvl: string) => onChange([...value.filter((a) => a.service_id !== id), ...(lvl ? [{ service_id: id, access_level: lvl as 'read' | 'manage' }] : [])])
  if (!services.length) return <div className="text-sm text-ink-3">등록된 서비스가 없습니다</div>
  return (
    <div className="grid gap-2">
      {services.map((s) => (
        <label key={s.id} className="flex items-center gap-2 text-sm">
          <span className="min-w-0 flex-1 truncate">{s.name} <span className="text-xs text-ink-3">{s.key}</span></span>
          <select className="input sm max-w-[120px]" value={get(s.id)} onChange={(e) => set(s.id, e.target.value)} aria-label={`${s.name} 권한`}>
            <option value="">없음</option><option value="read">보기</option><option value="manage">관리</option>
          </select>
        </label>
      ))}
    </div>
  )
}

function CreateUser({ roles, services, onClose, onDone }: { roles: Role[]; services: Service[]; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ email: '', name: '', role: 'viewer', temporary_password: '' })
  const [access, setAccess] = useState<ServiceAccess[]>([])
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const allS = roles.find((r) => r.name === f.role)?.all_services
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await api('/users', { method: 'POST', body: { ...f, service_access: allS ? [] : access } })
      toast('계정을 만들었습니다. 임시 비밀번호는 따로 안전하게 전해 주세요'); onDone()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <form className="card card-pad mb-3" onSubmit={submit}>
      <div className="font-bold">새 관리자 계정</div>
      <div className="grid gap-x-3 sm:grid-cols-2">
        <label className="field"><span>이메일</span><input className="input sm" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
        <label className="field"><span>이름</span><input className="input sm" required maxLength={64} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="field"><span>역할</span><select className="input sm" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
          {roles.map((r) => <option key={r.name} value={r.name}>{r.label}</option>)}</select></label>
        <label className="field"><span>임시 비밀번호</span><input className="input sm" type="password" autoComplete="new-password" required value={f.temporary_password} onChange={(e) => setF({ ...f, temporary_password: e.target.value })} /></label>
      </div>
      <p className="text-xs text-ink-3">첫 로그인 때 본인이 새 비밀번호로 바꿔야 합니다. 12자 이상, 3가지 글자 종류 이상.</p>
      {!allS && <><div className="mt-3 mb-2 text-[13px] font-semibold text-ink-2">맡을 서비스</div><AccessPicker services={services} value={access} onChange={setAccess} /></>}
      {err && <div className="mt-2 text-sm text-bad" role="alert">{err}</div>}
      <div className="mt-3 flex gap-2"><button className="btn primary sm" disabled={busy}>만들기</button><button type="button" className="btn sm" onClick={onClose}>취소</button></div>
    </form>
  )
}

function EditUser({ u, me, roles, services, onDone }: { u: User; me: string; roles: Role[]; services: Service[]; onDone: () => void }) {
  const [role, setRole] = useState(u.role)
  const [access, setAccess] = useState<ServiceAccess[]>(u.service_access)
  const [busy, setBusy] = useState(false)
  const allS = roles.find((r) => r.name === role)?.all_services
  const save = async (body: Record<string, unknown>, msg: string) => {
    setBusy(true)
    try { await api(`/users/${u.id}`, { method: 'PATCH', body }); toast(msg); onDone() } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="list-row block bg-surface-2">
      <div className="grid gap-x-3 sm:grid-cols-2">
        <label className="field"><span>역할</span><select className="input sm" value={role} disabled={u.id === me} onChange={(e) => setRole(e.target.value)}>
          {roles.map((r) => <option key={r.name} value={r.name}>{r.label}</option>)}</select></label>
        <div className="field"><span>사용</span>
          <div className="flex items-center gap-2 text-sm"><Switch on={u.is_active} disabled={busy || u.id === me} label="계정 사용" onChange={(v) => save({ is_active: v }, v ? '켰습니다' : '껐습니다. 바로 로그아웃됩니다')} />{u.is_active ? '켜짐' : '꺼짐'}</div>
        </div>
      </div>
      {!allS && <><div className="mb-2 text-[13px] font-semibold text-ink-2">맡은 서비스</div><AccessPicker services={services} value={access} onChange={setAccess} /></>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn primary sm" disabled={busy} onClick={() => save({ role, ...(allS ? {} : { service_access: access }) }, '저장했습니다')}>저장</button>
        {u.locked && <button className="btn sm" disabled={busy} onClick={() => save({ unlock: true }, '잠금을 풀었습니다')}>잠금 풀기</button>}
      </div>
    </div>
  )
}
