import { useState } from 'react'
import type { Ctx } from '../App'
import { ago, api, BarChart, ENV_NAME, Link, n, navigate, Pager, pct, SENSITIVITY, SEV_NAME, STATE, Status, SVC_STATUS, toast, Top, useData, useRoute, when } from '../lib'
import { ServiceIntegration } from './Platform'
import type { Environment, MonitorRow, Page, Service, ServiceDetail, ServiceMonitorDetail } from '../types'

const STATUS_CHIPS: [string, string][] = [['', '전체'], ['active', '운영 중'], ['paused', '일시 중지'], ['archived', '보관']]
const ENVS: Environment['name'][] = ['production', 'staging', 'development']
const statusLevel = (s: string) => (s === 'active' ? 'ok' : s === 'paused' ? 'warn' : 'unknown')

export default function Services({ ctx }: { ctx: Ctx }) {
  const route = useRoute()
  const qs = new URLSearchParams(route.split('?')[1] || '')
  const status = qs.get('status') || ''
  const page = Number(qs.get('page') || 1)
  const [q, setQ] = useState(qs.get('q') || '')
  const [adding, setAdding] = useState(false)
  const set = (k: string, v: string) => {
    const p = new URLSearchParams({ status, q, page: '1', [k]: v })
    navigate(`/services?${p}`, { replace: true })
  }
  const path = `/services?${new URLSearchParams({ ...(status && { status }), ...(qs.get('q') && { q: qs.get('q')! }), page: String(page), size: '20' })}`
  const { data, error, reload } = useData<Page<Service>>(path)
  const mon = useData<{ items: MonitorRow[] }>('/monitoring/services', 30)
  const byId = Object.fromEntries((mon.data?.items ?? []).map((m) => [m.id, m]))

  return (
    <>
      <Top title="서비스" sub="Guardian 이 관리할 서비스" right={ctx.can('services:create') && !adding
        ? <button className="btn sm primary" onClick={() => setAdding(true)}>서비스 등록</button> : undefined} />
      <div className="page">
        {adding && <CreateForm onClose={() => setAdding(false)} onCreated={(id) => { setAdding(false); reload(); navigate(`/services/${id}`) }} />}
        <form className="mb-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); set('q', q.trim()) }}>
          <input className="input sm" placeholder="이름·키 검색" value={q} maxLength={64} onChange={(e) => setQ(e.target.value)} aria-label="서비스 검색" />
          <button className="btn sm">검색</button>
        </form>
        <div className="chips">{STATUS_CHIPS.map(([k, l]) => <button key={k} className={`chip ${status === k ? 'on' : ''}`} onClick={() => set('status', k)}>{l}</button>)}</div>
        {error && <div className="notice bad">{error}</div>}
        <div className="card list">
          {data && data.items.length === 0 && <div className="empty">{ctx.me.all_services ? '서비스가 없습니다' : '맡은 서비스가 없습니다. 대표에게 서비스 권한을 요청하세요'}</div>}
          {!data && !error && <div className="empty">불러오는 중…</div>}
          {data?.items.map((s) => (
            <Link key={s.id} to={`/services/${s.id}`} className="list-row">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 font-semibold">{s.name}{s.is_pilot && <span className="badge">시범</span>}
                  {s.my_access === 'read' && !ctx.me.all_services && <span className="badge gray">보기만</span>}</div>
                <div className="truncate text-xs text-ink-3">{s.key} · {SVC_STATUS[s.status]} · 미해결 {n(s.open_errors)} · 오늘 오류 {n(byId[s.id]?.errors_today)}번 · 마지막 보고 {byId[s.id]?.last_report_at ? ago(byId[s.id].last_report_at) : '없음'}</div>
                {byId[s.id]?.metric && <div className="truncate text-xs text-ink-3">서버 CPU {pct(byId[s.id].metric!.cpu_percent)} · 메모리 {pct(byId[s.id].metric!.mem_percent)} · 디스크 {pct(byId[s.id].metric!.disk_percent)} · p95 {n(byId[s.id].metric!.p95_ms)}ms</div>}
                {byId[s.id]?.latest_error && <div className="truncate text-xs text-ink-2">최근 오류: [{SEV_NAME[byId[s.id].latest_error!.severity]}] {byId[s.id].latest_error!.title}</div>}
              </div>
              {byId[s.id] ? <Status level={STATE[byId[s.id].state].level} text={STATE[byId[s.id].state].label} />
                : <Status level={statusLevel(s.status)} text={SVC_STATUS[s.status]} />}
              <span className="chev">›</span>
            </Link>
          ))}
        </div>
        {data && <Pager page={page} size={data.size} total={data.total} onPage={(p) => set('page', String(p))} />}
      </div>
    </>
  )
}

function CreateForm({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const [f, setF] = useState({ key: '', name: '', description: '', data_sensitivity: 'medium', is_pilot: false, base_url: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const { base_url, ...rest } = f
      const d = await api<ServiceDetail>('/services', { method: 'POST', body: { ...rest, environments: base_url ? [{ name: 'production', base_url }] : [] } })
      toast('서비스를 등록했습니다')
      onCreated(d.id)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <form className="card card-pad mb-3" onSubmit={submit}>
      <div className="font-bold">새 서비스</div>
      <div className="grid gap-x-3 sm:grid-cols-2">
        <label className="field"><span>키 (운영실 플랫폼 ID와 같게)</span>
          <input className="input sm" required pattern="[a-z][a-z0-9\-]{1,31}" placeholder="readyhae" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} /></label>
        <label className="field"><span>이름</span>
          <input className="input sm" required maxLength={64} placeholder="준비해" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="field"><span>개인정보 민감도</span>
          <select className="input sm" value={f.data_sensitivity} onChange={(e) => setF({ ...f, data_sensitivity: e.target.value })}>
            {Object.entries(SENSITIVITY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="field"><span>운영 주소 (선택)</span>
          <input className="input sm" type="url" placeholder="https://" value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })} /></label>
      </div>
      <label className="field"><span>설명</span>
        <textarea className="input sm" maxLength={4000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_pilot} onChange={(e) => setF({ ...f, is_pilot: e.target.checked })} />시범 서비스</label>
      {err && <div className="mt-2 text-sm text-bad" role="alert">{err}</div>}
      <div className="mt-3 flex gap-2"><button className="btn primary sm" disabled={busy}>등록</button><button type="button" className="btn sm" onClick={onClose}>취소</button></div>
    </form>
  )
}

export function ServiceDetailPage({ id, ctx }: { id: string; ctx: Ctx }) {
  const { data: s, error, reload, setData } = useData<ServiceDetail>(`/services/${id}`)
  const [editing, setEditing] = useState(false)
  if (error) return <><Top title="서비스" backTo="/services" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!s) return <Top title="불러오는 중…" backTo="/services" />
  const manage = s.my_access === 'manage' && ctx.can('services:update')
  const credOk = s.my_access === 'manage' && ctx.can('credentials:manage')
  const remove = async () => {
    if (!confirm(`'${s.name}' 서비스를 삭제할까요?\n목록에서 사라지고 자격 증명은 지워집니다. 오류 기록과 감사 로그는 남습니다.`)) return
    try { await api(`/services/${s.id}`, { method: 'DELETE' }); toast('삭제했습니다'); navigate('/services') } catch (e) { toast((e as Error).message) }
  }
  const sendTest = async () => {
    try {
      const r = await api<{ queued: boolean; detail: string }>('/integrations/ops-room/test', { method: 'POST', body: { service_id: s.id } })
      toast(r.detail)
    } catch (e) { toast((e as Error).message) }
  }
  return (
    <>
      <Top title={s.name} sub={s.key} backTo="/services" right={<Status level={statusLevel(s.status)} text={SVC_STATUS[s.status]} />} />
      <div className="page">
        <div className="grid grid-cols-3 gap-2">
          <Link to={`/errors?service_id=${s.id}&status=open`} className={`card tile ${s.open_errors ? 'alert' : ''}`}><div className="k">열린 오류</div><div className="v">{n(s.open_errors)}</div></Link>
          <div className="card tile"><div className="k">24시간 발생</div><div className="v">{n(s.errors_24h)}</div></div>
          <div className="card tile"><div className="k">마지막 오류</div><div className="v text-base!">{s.last_error_at ? ago(s.last_error_at) : '없음'}</div></div>
        </div>

        <Monitoring id={s.id} />

        <ServiceIntegration id={s.id} ctx={ctx} />

        <div className="section-title">기본 정보 {manage && !editing && <button className="more btn sm" onClick={() => setEditing(true)}>수정</button>}</div>
        {editing ? <EditForm s={s} onDone={(d) => { setEditing(false); if (d) setData(d) }} /> : (
          <div className="card card-pad">
            <dl className="kv">
              <dt>이름</dt><dd>{s.name} {s.is_pilot && <span className="badge">시범</span>}</dd>
              <dt>키</dt><dd className="font-mono text-[13px]">{s.key}</dd>
              <dt>민감도</dt><dd>{SENSITIVITY[s.data_sensitivity]}</dd>
              <dt>설명</dt><dd className="whitespace-pre-wrap">{s.description || '-'}</dd>
              <dt>등록</dt><dd>{when(s.created_at, true)}</dd>
              <dt>내 권한</dt><dd>{s.my_access === 'manage' ? '관리' : '보기'}</dd>
            </dl>
          </div>
        )}

        <div className="section-title">환경</div>
        <div className="card list">
          {s.environments.length === 0 && <div className="empty">등록된 환경이 없습니다{manage ? ' — 수정에서 더할 수 있습니다' : ''}</div>}
          {s.environments.map((e) => (
            <div key={e.name} className="list-row">
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{ENV_NAME[e.name]}{e.server_label && <span className="ml-2 text-xs text-ink-3">서버 {e.server_label}</span>}</div>
                <div className="truncate text-xs text-ink-3">{e.base_url || '주소 없음'}{e.health_url ? ` · 헬스 ${e.health_url}` : ''}</div>
              </div>
            </div>
          ))}
        </div>

        <div className="section-title">수집 키 <span className="text-xs font-normal text-ink-3">(서비스 서버 SDK 용 · 비밀값은 발급할 때 한 번만 보임)</span></div>
        <IngestKeys s={s} canEdit={credOk} onChange={reload} />

        <div className="section-title">자격 증명 <span className="text-xs font-normal text-ink-3">(암호화 저장 · 끝 4자리만 표시)</span></div>
        <Credentials s={s} canEdit={credOk} onChange={reload} />

        <div className="section-title">운영실 연동</div>
        <div className="card card-pad">
          <p className="text-sm text-ink-2">운영실로 시험 이벤트 한 건을 보냅니다(설정의 운영실 연동 방식: 꺼짐·모의·http). 운영실의 AI 창구(/api/event/ai)는 별도 브랜치 시험 서버에만 있고 운영 운영실에는 아직 반영되지 않았습니다.</p>
          <button className="btn sm mt-2" disabled={!ctx.can('integrations:manage')} onClick={sendTest}>시험 이벤트 보내기</button>
        </div>

        {ctx.can('services:delete') && s.my_access === 'manage' && (
          <div className="mt-6"><button className="btn sm danger" onClick={remove}>서비스 삭제</button></div>
        )}
      </div>
    </>
  )
}

function EditForm({ s, onDone }: { s: ServiceDetail; onDone: (d?: ServiceDetail) => void }) {
  const [f, setF] = useState({ name: s.name, description: s.description, status: s.status, data_sensitivity: s.data_sensitivity, is_pilot: s.is_pilot })
  const [envs, setEnvs] = useState<Record<string, Environment>>(Object.fromEntries(
    ENVS.map((nm) => [nm, s.environments.find((e) => e.name === nm) ?? { name: nm, base_url: '', health_url: '', server_label: '', notes: '' }])))
  const [use, setUse] = useState<Record<string, boolean>>(Object.fromEntries(ENVS.map((nm) => [nm, s.environments.some((e) => e.name === nm)])))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const environments = ENVS.filter((nm) => use[nm]).map((nm) => {
        const { name, base_url, health_url, server_label, notes } = envs[nm]
        return { name, base_url, health_url, server_label, notes }
      })
      const d = await api<ServiceDetail>(`/services/${s.id}`, { method: 'PATCH', body: { ...f, environments } })
      toast('저장했습니다'); onDone(d)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const env = (nm: string, k: keyof Environment, v: string) => setEnvs({ ...envs, [nm]: { ...envs[nm], [k]: v } })
  return (
    <form className="card card-pad" onSubmit={submit}>
      <div className="grid gap-x-3 sm:grid-cols-2">
        <label className="field"><span>이름</span><input className="input sm" required maxLength={64} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="field"><span>상태</span><select className="input sm" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value as Service['status'] })}>
          {Object.entries(SVC_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="field"><span>개인정보 민감도</span><select className="input sm" value={f.data_sensitivity} onChange={(e) => setF({ ...f, data_sensitivity: e.target.value as Service['data_sensitivity'] })}>
          {Object.entries(SENSITIVITY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="field flex items-end gap-2 text-sm"><input type="checkbox" checked={f.is_pilot} onChange={(e) => setF({ ...f, is_pilot: e.target.checked })} />시범 서비스</label>
      </div>
      <label className="field"><span>설명</span><textarea className="input sm" maxLength={4000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
      {ENVS.map((nm) => (
        <fieldset key={nm} className="mt-3 rounded-[10px] border border-line p-3">
          <legend className="px-1 text-sm font-semibold"><label className="flex items-center gap-2"><input type="checkbox" checked={use[nm]} onChange={(e) => setUse({ ...use, [nm]: e.target.checked })} />{ENV_NAME[nm]} 환경</label></legend>
          {use[nm] && <div className="grid gap-x-3 sm:grid-cols-2">
            <label className="field"><span>주소</span><input className="input sm" type="url" value={envs[nm].base_url} onChange={(e) => env(nm, 'base_url', e.target.value)} /></label>
            <label className="field"><span>헬스체크 주소</span><input className="input sm" type="url" value={envs[nm].health_url} onChange={(e) => env(nm, 'health_url', e.target.value)} /></label>
            <label className="field"><span>서버</span><input className="input sm" maxLength={64} value={envs[nm].server_label} onChange={(e) => env(nm, 'server_label', e.target.value)} /></label>
          </div>}
        </fieldset>
      ))}
      {err && <div className="mt-2 text-sm text-bad" role="alert">{err}</div>}
      <div className="mt-3 flex gap-2"><button className="btn primary sm" disabled={busy}>저장</button><button type="button" className="btn sm" onClick={() => onDone()}>취소</button></div>
    </form>
  )
}

function Credentials({ s, canEdit, onChange }: { s: ServiceDetail; canEdit: boolean; onChange: () => void }) {
  const [f, setF] = useState({ name: '', kind: 'ops_room_token', secret: '' })
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true)
    try {
      await api(`/services/${s.id}/credentials`, { method: 'POST', body: f })
      setF({ name: '', kind: 'ops_room_token', secret: '' }); setOpen(false); toast('암호화해 저장했습니다'); onChange()
    } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const del = async (cid: string, name: string) => {
    if (!confirm(`자격 증명 '${name}' 을(를) 지울까요? 되돌릴 수 없습니다.`)) return
    try { await api(`/services/${s.id}/credentials/${cid}`, { method: 'DELETE' }); toast('지웠습니다'); onChange() } catch (e) { toast((e as Error).message) }
  }
  return (
    <div className="card list">
      {s.credentials.filter((c) => c.kind !== 'ingest_key').length === 0 && !open && <div className="empty">저장된 자격 증명이 없습니다</div>}
      {s.credentials.filter((c) => c.kind !== 'ingest_key').map((c) => (
        <div key={c.id} className="list-row">
          <div className="min-w-0 flex-1">
            <div className="font-semibold">{c.name}</div>
            <div className="text-xs text-ink-3">{c.kind} · ••••{c.secret_last4} · {c.rotated_at ? `교체 ${when(c.rotated_at)}` : `저장 ${when(c.created_at)}`}</div>
          </div>
          {canEdit && <button className="btn sm danger" onClick={() => del(c.id, c.name)}>지우기</button>}
        </div>
      ))}
      {canEdit && (open ? (
        <form className="list-row block" onSubmit={save}>
          <div className="grid gap-x-3 sm:grid-cols-3">
            <label className="field"><span>이름</span><input className="input sm" required pattern="[A-Za-z0-9_.\-]+" maxLength={64} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
            <label className="field"><span>종류</span><select className="input sm" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              {['ops_room_token', 'api_token', 'webhook_secret', 'other'].map((k) => <option key={k}>{k}</option>)}</select></label>
            <label className="field"><span>값 (8자 이상)</span><input className="input sm" type="password" autoComplete="off" required minLength={8} value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} /></label>
          </div>
          <p className="text-xs text-ink-3">같은 이름이면 새 값으로 교체합니다. 저장한 값은 다시 볼 수 없습니다.</p>
          <div className="mt-2 flex gap-2"><button className="btn primary sm" disabled={busy}>저장</button><button type="button" className="btn sm" onClick={() => setOpen(false)}>취소</button></div>
        </form>
      ) : <div className="list-row"><button className="btn sm" onClick={() => setOpen(true)}>자격 증명 추가</button></div>)}
    </div>
  )
}

function Monitoring({ id }: { id: string }) {
  const { data: m, error } = useData<ServiceMonitorDetail>(`/monitoring/services/${id}`, 30)
  if (error) return <div className="notice bad mt-3">{error}</div>
  if (!m) return null
  const S = STATE[m.state]
  const mt = m.metric
  return (
    <>
      <div className="section-title">서비스 상태 <span className="more"><Status level={S.level} text={S.label} /></span></div>
      <div className="card card-pad">
        {m.reasons.length > 0 && <div className={`notice ${m.state === 'ok' ? '' : 'bad'} mb-2 text-[13px]`}>{m.reasons.join(' · ')}</div>}
        <dl className="kv">
          <dt>마지막 보고</dt><dd>{m.last_report_at ? `${when(m.last_report_at)} (${ago(m.last_report_at)})` : '없음 — SDK 가 아직 보고하지 않았습니다'}</dd>
          <dt>보고 중 프로세스</dt><dd>{m.instances_reporting} / {m.instances_total} <span className="text-xs text-ink-3">(최근 1시간)</span></dd>
          {m.last_check && <><dt>헬스체크</dt><dd><Status level={m.last_check.ok ? 'ok' : 'down'} text={m.last_check.ok ? '응답' : '실패'} />
            <span className="ml-2 text-xs text-ink-3">{m.last_check.source === 'probe' ? 'Guardian 확인' : 'SDK'} · {m.last_check.status_code ?? '-'} · {n(m.last_check.latency_ms)}ms · {ago(m.last_check.checked_at)}</span></dd></>}
          {mt && <>
            <dt>요청(1분)</dt><dd>{n(mt.requests)}건 · 5xx {n(mt.errors_5xx)} · p50 {n(mt.p50_ms)}ms · p95 {n(mt.p95_ms)}ms</dd>
            <dt>DB</dt><dd>{mt.db_ok === null ? '-' : mt.db_ok ? `정상 · ${n(mt.db_latency_ms)}ms` : '확인 실패'}</dd>
            <dt>서버 자원</dt><dd>CPU {pct(mt.cpu_percent)} · 메모리 {pct(mt.mem_percent)} · 디스크 {pct(mt.disk_percent)} · 프로세스 {mt.proc_rss_mb ?? '-'}MB</dd>
            {mt.unavailable.length > 0 && <><dt>수집 불가</dt><dd className="text-xs text-ink-3">{mt.unavailable.join(' / ')}</dd></>}
          </>}
        </dl>
      </div>
      {m.series.length > 1 && (
        <div className="card card-pad">
          <BarChart labels={m.series.map((x) => x.t)} values={m.series.map((x) => x.p95_ms ?? 0)} name="p95 응답" unit="ms"
            fmt={(t) => new Date(t).toLocaleTimeString('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false })} />
        </div>
      )}
      {m.health.length > 0 && (
        <details className="card card-pad">
          <summary className="cursor-pointer text-sm font-semibold">헬스체크 기록 {m.health.length}건</summary>
          <div className="mt-2 space-y-1 text-xs">
            {m.health.map((h, i) => <div key={i} className="flex gap-2"><span className="text-ink-3">{when(h.checked_at)}</span><span>{h.name}</span>
              <span className={h.ok ? 'text-good-text' : 'text-bad'}>{h.ok ? '정상' : '실패'}</span><span className="text-ink-3">{h.status_code ?? ''} {h.latency_ms ?? ''}ms {h.detail}</span></div>)}
          </div>
        </details>
      )}
    </>
  )
}

function IngestKeys({ s, canEdit, onChange }: { s: ServiceDetail; canEdit: boolean; onChange: () => void }) {
  const keys = s.credentials.filter((c) => c.kind === 'ingest_key')
  const [env, setEnv] = useState(s.environments[0]?.name ?? 'production')
  const [shown, setShown] = useState<{ key_id: string; secret: string; name: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const issue = async () => {
    setBusy(true)
    try {
      setShown(await api<{ key_id: string; secret: string; name: string }>(`/services/${s.id}/ingest-keys`, { method: 'POST', body: { environment: env } }))
      onChange()
    } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const del = async (cid: string, name: string) => {
    if (!confirm(`수집 키 '${name}' 을(를) 지울까요? 이 키를 쓰는 서버는 바로 보낼 수 없게 됩니다.`)) return
    try { await api(`/services/${s.id}/credentials/${cid}`, { method: 'DELETE' }); toast('지웠습니다'); onChange() } catch (e) { toast((e as Error).message) }
  }
  return (
    <div className="card list">
      {keys.length === 0 && <div className="empty">발급한 수집 키가 없습니다</div>}
      {keys.map((c) => (
        <div key={c.id} className="list-row">
          <div className="min-w-0 flex-1">
            <div className="font-semibold">{c.name}</div>
            <div className="truncate text-xs text-ink-3">키 id {c.id} · ••••{c.secret_last4} · 발급 {when(c.created_at)}</div>
          </div>
          {canEdit && <button className="btn sm danger" onClick={() => del(c.id, c.name)}>지우기</button>}
        </div>
      ))}
      {shown && (
        <div className="list-row block">
          <div className="notice text-[13px]">비밀값은 지금 한 번만 보입니다. 서비스 서버의 환경 변수에만 넣고, 화면(프론트) 코드에는 넣지 마세요.</div>
          <pre className="code mt-2 select-all">{`GUARDIAN_KEY_ID=${shown.key_id}\nGUARDIAN_KEY_SECRET=${shown.secret}`}</pre>
          <button className="btn sm mt-2" onClick={() => setShown(null)}>다 옮겼습니다(숨기기)</button>
        </div>
      )}
      {canEdit && s.environments.length > 0 && !shown && (
        <div className="list-row">
          <select className="input sm w-auto" aria-label="환경" value={env} onChange={(e) => setEnv(e.target.value as Environment['name'])}>
            {s.environments.map((e) => <option key={e.name} value={e.name}>{ENV_NAME[e.name]}</option>)}
          </select>
          <button className="btn sm" disabled={busy} onClick={issue}>수집 키 발급</button>
        </div>
      )}
      {canEdit && s.environments.length === 0 && <div className="list-row text-xs text-ink-3">환경을 먼저 등록해야 수집 키를 발급할 수 있습니다</div>}
    </div>
  )
}
