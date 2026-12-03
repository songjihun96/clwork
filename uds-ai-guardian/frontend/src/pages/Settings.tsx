import { useState } from 'react'
import type { Ctx } from '../App'
import { ago, api, n, Pager, SEV_NAME, Status, Switch, toast, Top, useData, when } from '../lib'
import type { AuditLog, OpsRoomStatus, Page, Setting } from '../types'
import { PasswordForm } from './Login'

const NOTI_STATUS: Record<string, string> = { pending: '대기', sent: '보냄', failed: '실패', skipped: '건너뜀' }
const KIND: Record<string, string> = { 'guardian.event': '일반', 'error.detected': '오류', 'ai_task.status': 'AI 작업', 'approval.requested': '승인 요청', 'deploy.result': '배포 결과' }

export default function Settings({ ctx, onLogout }: { ctx: Ctx; onLogout: () => void }) {
  const [pw, setPw] = useState(false)
  const logout = async () => {
    try { await api('/auth/logout', { method: 'POST' }) } catch { /* 이미 끊김 */ }
    onLogout()
  }
  return (
    <>
      <Top title="설정" />
      <div className="page">
        <div className="section-title">내 계정</div>
        <div className="card card-pad">
          <dl className="kv"><dt>이름</dt><dd>{ctx.me.name}</dd><dt>이메일</dt><dd>{ctx.me.email}</dd><dt>역할</dt><dd>{ctx.me.role_label}</dd></dl>
          {pw ? <div className="mt-3"><PasswordForm onDone={() => { setPw(false); ctx.reloadMe() }} /></div>
            : <div className="mt-3 flex gap-2"><button className="btn sm" onClick={() => setPw(true)}>비밀번호 바꾸기</button><button className="btn sm danger" onClick={logout}>로그아웃</button></div>}
        </div>
        {ctx.can('settings:read') && <SystemSettings canEdit={ctx.can('settings:manage')} />}
        {ctx.can('system:read') && <OpsRoom />}
        {ctx.can('audit:read') && <Audit />}
      </div>
    </>
  )
}

function SystemSettings({ canEdit }: { canEdit: boolean }) {
  const { data, error, setData } = useData<Setting[]>('/settings')
  const save = async (key: string, value: boolean | number | string) => {
    try {
      const r = await api<Setting>(`/settings/${key}`, { method: 'PATCH', body: { value } })
      setData((data ?? []).map((s) => (s.key === key ? r : s))); toast('바꿨습니다')
    } catch (e) { toast((e as Error).message) }
  }
  return (
    <>
      <div className="section-title">시스템 설정 {!canEdit && <span className="text-xs font-normal text-ink-3">(바꾸기는 대표만)</span>}</div>
      {error && <div className="notice bad">{error}</div>}
      <div className="card list">
        {data?.map((s) => (
          <div key={s.key} className={`list-row ${s.locked ? 'soon' : ''}`}>
            <div className="min-w-0 flex-1">
              <div className="font-semibold">{s.label}</div>
              <div className="text-xs text-ink-3">{s.description}{s.updated_at ? ` · 바꾼 때 ${when(s.updated_at)}` : ''}</div>
            </div>
            {s.locked ? <Status level="info" /> : s.kind === 'bool'
              ? <Switch on={Boolean(s.value)} disabled={!canEdit} label={s.key} onChange={(v) => {
                  if (s.key === 'emergency_stop' && v && !confirm('긴급 정지를 켤까요? 운영실로 가는 이벤트가 모두 멈춥니다.')) return
                  save(s.key, v)
                }} />
              : s.kind === 'str'
                ? <select className="input sm w-auto" aria-label={s.label} disabled={!canEdit} value={String(s.value)}
                    onChange={(e) => save(s.key, e.target.value)}>
                    {(STR_CHOICES[s.key] ?? [String(s.value)]).map((v) => <option key={v} value={v}>{SEV_NAME[v] ?? v}</option>)}
                  </select>
                : <NumberEdit value={Number(s.value)} disabled={!canEdit} onSave={(v) => save(s.key, v)} />}
          </div>
        ))}
      </div>
    </>
  )
}

const STR_CHOICES: Record<string, string[]> = { error_notify_min_severity: ['critical', 'high', 'medium', 'low'] }

function NumberEdit({ value, disabled, onSave }: { value: number; disabled: boolean; onSave: (v: number) => void }) {
  const [v, setV] = useState(String(value))
  return (
    <form className="flex items-center gap-1" onSubmit={(e) => { e.preventDefault(); onSave(Number(v)) }}>
      <input className="input sm w-20 text-right" type="number" min={1} max={3650} value={v} disabled={disabled} onChange={(e) => setV(e.target.value)} aria-label="일수" />
      <span className="text-sm text-ink-3">일</span>
      {!disabled && Number(v) !== value && <button className="btn sm">저장</button>}
    </form>
  )
}

function OpsRoom() {
  const { data, error } = useData<OpsRoomStatus>('/integrations/ops-room', 30)
  return (
    <>
      <div className="section-title">운영실 연동 <span className="text-xs font-normal text-ink-3">계약 v{data?.contract ?? '1'}</span></div>
      {error && <div className="notice bad">{error}</div>}
      {data && <div className="card list">
        <div className="list-row">
          <div className="min-w-0 flex-1">
            <div className="font-semibold">{data.mode === 'http' ? '운영실에 연결' : data.mode === 'mock' ? '모의(Mock) 운영실' : '연동 꺼짐'}</div>
            <div className="text-xs text-ink-3">{data.health.detail}</div>
          </div>
          <Status level={data.health.ok ? (data.mode === 'http' ? 'ok' : 'warn') : 'down'} text={data.mode} />
        </div>
        {data.mode !== 'http' && <div className="list-row text-[13px] text-ink-2">운영실에 Guardian 창구(POST /api/event/ai)가 아직 없어, 계약대로 동작하는 모의 운영실로 시험합니다. 운영실 연결은 대표 승인 뒤 운영실 쪽 작업이 필요합니다.</div>}
        {data.recent.length === 0 && <div className="empty">보낸 이벤트가 없습니다</div>}
        {data.recent.map((r) => (
          <div key={r.id} className="list-row">
            <div className="min-w-0 flex-1">
              <div className="font-semibold">{KIND[r.kind] ?? r.kind}</div>
              <div className="truncate text-xs text-ink-3">{ago(r.created_at)} · 시도 {n(r.attempts)}번{r.last_error ? ` · ${r.last_error}` : ''}</div>
            </div>
            <Status level={r.status === 'sent' ? 'ok' : r.status === 'failed' ? 'down' : r.status === 'pending' ? 'warn' : 'unknown'} text={NOTI_STATUS[r.status]} />
          </div>
        ))}
      </div>}
    </>
  )
}

function Audit() {
  const [page, setPage] = useState(1)
  const { data, error } = useData<Page<AuditLog>>(`/audit-logs?page=${page}&size=20`)
  return (
    <>
      <div className="section-title">감사 로그 <span className="text-xs font-normal text-ink-3">(고치거나 지울 수 없음)</span></div>
      {error && <div className="notice bad">{error}</div>}
      <div className="card list">
        {data?.items.length === 0 && <div className="empty">기록이 없습니다</div>}
        {data?.items.map((a) => (
          <div key={a.id} className="list-row">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 font-semibold"><span className="font-mono text-[13px]">{a.action}</span>
                {a.outcome !== 'success' && <span className="badge gray">{a.outcome}</span>}</div>
              <div className="truncate text-xs text-ink-3">{when(a.created_at, true)} · {a.actor_label || '-'}{a.ip ? ` · ${a.ip}` : ''}{a.target_type ? ` · ${a.target_type}` : ''}</div>
            </div>
          </div>
        ))}
      </div>
      {data && <Pager page={page} size={data.size} total={data.total} onPage={setPage} />}
    </>
  )
}
