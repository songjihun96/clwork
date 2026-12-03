import { useState } from 'react'
import type { Ctx } from '../App'
import { ago, api, Link, n, Status, Switch, toast, useData, when } from '../lib'
import type { Level } from '../types'

// PHASE 10: 서비스별 통합 현황(B)·승인 이력(E)·AI 사용량(F)·전체 진행(A). 승인 버튼은 없다(운영실에서만).

type Check = { name: string; status: 'ok' | 'warn' | 'fail' | 'blocked'; detail: string }
type Integration = {
  sdk: { instances_recent: number; instances: { key: string; sdk: string; release: string; last_report_at: string | null }[]
    ingest_keys: { id: string; name: string; last4: string }[]
    ingest: { last_test_at: string | null; last_received_at: string | null; success_rate: number | null
      total: Record<string, number> } }
  repo: { connected: boolean; path?: string; default_branch?: string; head?: string; guardian_branches?: string[]; tests?: string[]; test_profile?: boolean; detail?: string }
  service_tests: { at: string; commit: string; summary: Record<string, number>; duration_ms: number } | null
  deploy_targets: { id: string; name: string; is_production: boolean; enabled: boolean; auto_rollback_allowed: boolean; agent_key: boolean; last_seen_at: string | null }[]
  ai_policy: { ai_allowed: boolean; auto_analyze: boolean; fix_enabled: boolean; paused: boolean }
  collect_policy: { enabled: boolean; min_severity: string; ignore_error_types: string[]; ignore_path_prefixes: string[]; mask_words: string[]; drop_metadata_keys: string[] }
  fix_jobs: Record<string, number>
  approvals: { id: string; kind: string; status: string; commit: string; decided_by: string; decided_at: string | null; created_at: string }[]
  deployments: { id: string; status: string; commit: string; created_at: string }[]
  ai_usage_month: { calls: number; cost_usd: number; input_tokens: number; output_tokens: number; mock_calls: number }
}
const CK: Record<string, Level> = { ok: 'ok', warn: 'warn', fail: 'down', blocked: 'unknown' }
const CK_NAME: Record<string, string> = { ok: '정상', warn: '확인', fail: '문제', blocked: '막힘' }
export const APPR: Record<string, [Level, string]> = {
  pending: ['warn', '승인 대기'], approved: ['ok', '승인'], rejected: ['down', '거절'], rework_requested: ['warn', '재수정 요청'],
  review_requested: ['warn', '추가 검토'], invalidated: ['unknown', '무효(취소·코드 바뀜)'], expired: ['unknown', '만료'], cancelled: ['unknown', '취소'],
}

export function ServiceIntegration({ id, ctx }: { id: string; ctx: Ctx }) {
  const { data: d, reload } = useData<Integration>(`/services/${id}/integration`, 60)
  const [checks, setChecks] = useState<{ overall: string; checks: Check[]; checked_at: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [words, setWords] = useState<string | null>(null)
  const canEdit = ctx.can('services:update')
  if (!d) return null
  const run = async () => {
    setBusy(true)
    try { setChecks(await api(`/services/${id}/connection-check`, { method: 'POST' })) } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const tests = async () => {
    setBusy(true)
    try { const r = await api<{ queued: boolean }>(`/services/${id}/service-tests`, { method: 'POST' }); toast(r.queued ? '시험 환경 점검을 시작했습니다(몇 분)' : '끝났습니다'); reload() } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const setPolicy = async (body: object) => {
    try { await api(`/services/${id}/policies`, { method: 'PUT', body }); toast('바꿨습니다'); reload() } catch (e) { toast((e as Error).message) }
  }
  const ing = d.sdk.ingest
  const ap = d.ai_policy
  return (
    <>
      <div className="section-title">연결·통합 <button className="more btn sm" disabled={busy} onClick={run}>연결 점검</button></div>
      {checks && <div className="card list mb-2">
        <div className="list-row"><div className="flex-1 font-semibold">점검 결과 · {when(checks.checked_at)}</div><Status level={CK[checks.overall]} text={CK_NAME[checks.overall]} /></div>
        {checks.checks.map((c) => <div key={c.name} className="list-row">
          <div className="min-w-0 flex-1"><div className="text-sm font-semibold">{c.name}</div><div className="truncate text-xs text-ink-3">{c.detail}</div></div>
          <Status level={CK[c.status]} text={CK_NAME[c.status]} /></div>)}
      </div>}
      <div className="card card-pad">
        <dl className="kv">
          <dt>SDK</dt><dd>최근 10분 보고 {n(d.sdk.instances_recent)}개 · 수집 키 {d.sdk.ingest_keys.length}개{d.sdk.instances[0] ? ` · ${d.sdk.instances[0].sdk}` : ''}</dd>
          <dt>수신(7일)</dt><dd>받음 {n(ing.total.received)} · 저장 {n(ing.total.stored)} · 횟수만 {n(ing.total.counted)} · 중복 {n(ing.total.duplicates)} · 설정으로 거름 {n(ing.total.filtered)} · 상한 거절 {n(ing.total.rate_limited)}
            {ing.success_rate !== null && ` · 수집 성공률 ${(ing.success_rate * 100).toFixed(1)}%`}</dd>
          <dt>마지막 수신</dt><dd>{ing.last_received_at ? ago(ing.last_received_at) : '없음'} · 연결 시험 {ing.last_test_at ? ago(ing.last_test_at) : '없음'}</dd>
          <dt>Git 사본</dt><dd className="break-all">{d.repo.connected ? <>{d.repo.default_branch} @ <span className="font-mono">{d.repo.head}</span> · Guardian 브랜치 {d.repo.guardian_branches?.length ?? 0}개</> : <span className="text-ink-3">{d.repo.detail}</span>}</dd>
          <dt>시험 환경</dt><dd>{d.repo.tests?.length ? d.repo.tests.join(', ') : '시험 설정 없음'}
            {d.service_tests && <div className="text-xs text-ink-3">마지막 점검 {ago(d.service_tests.at)} · 통과 {d.service_tests.summary.pass} · 실패 {d.service_tests.summary.fail} · 미실행 {d.service_tests.summary.blocked} · {Math.round(d.service_tests.duration_ms / 1000)}초</div>}</dd>
          <dt>배포 대상</dt><dd>{d.deploy_targets.length ? d.deploy_targets.map((t) => `${t.name}(${t.is_production ? '운영' : '시험'}·${t.enabled ? '켜짐' : '꺼짐'}${t.auto_rollback_allowed ? '·자동 롤백' : ''})`).join(', ') : '없음'}</dd>
          <dt>수정 작업</dt><dd>{Object.entries(d.fix_jobs).map(([k, v]) => `${k} ${v}`).join(' · ') || '없음'}</dd>
          <dt>이번 달 AI</dt><dd>{n(d.ai_usage_month.calls)}번 · ${d.ai_usage_month.cost_usd.toFixed(2)} · 토큰 {n(d.ai_usage_month.input_tokens + d.ai_usage_month.output_tokens)}{d.ai_usage_month.mock_calls ? ` (시험용 모의 ${d.ai_usage_month.mock_calls}번)` : ''}</dd>
        </dl>
        {ctx.can('ai:run') && d.repo.connected && <button className="btn sm mt-2" disabled={busy} onClick={tests}>시험 환경 점검(기준 커밋 시험 돌리기)</button>}
      </div>

      <div className="section-title">AI·수집 설정 <span className="text-xs font-normal text-ink-3">(이 서비스만)</span></div>
      <div className="card list">
        <div className="list-row"><div className="flex-1"><div className="font-semibold">AI 로 보내기 허용</div><div className="text-xs text-ink-3">끄면 이 서비스 기록은 AI 에 가지 않음</div></div>
          <Switch on={ap.ai_allowed} disabled={!canEdit} label="AI 허용" onChange={(v) => setPolicy({ ai_policy: { ai_allowed: v } })} /></div>
        <div className="list-row"><div className="flex-1"><div className="font-semibold">AI 일시 중지</div><div className="text-xs text-ink-3">켜면 분석·수정 호출을 멈춤(수집은 계속), 끄면 재개</div></div>
          <Switch on={ap.paused} disabled={!canEdit || !ap.ai_allowed} label="일시 중지" onChange={(v) => setPolicy({ ai_policy: { paused: v } })} /></div>
        <div className="list-row"><div className="flex-1 font-semibold">새 오류 자동 분석</div>
          <Switch on={ap.auto_analyze} disabled={!canEdit || !ap.ai_allowed} label="자동 분석" onChange={(v) => setPolicy({ ai_policy: { auto_analyze: v } })} /></div>
        <div className="list-row"><div className="flex-1 font-semibold">AI 수정안 만들기</div>
          <Switch on={ap.fix_enabled} disabled={!canEdit || !ap.ai_allowed} label="수정안" onChange={(v) => setPolicy({ ai_policy: { fix_enabled: v } })} /></div>
        <div className="list-row"><div className="flex-1"><div className="font-semibold">오류 수집</div><div className="text-xs text-ink-3">최소 심각도 {d.collect_policy.min_severity}</div></div>
          <Switch on={d.collect_policy.enabled} disabled={!canEdit} label="수집" onChange={(v) => setPolicy({ collect_policy: { enabled: v } })} /></div>
        <div className="list-row">
          <div className="min-w-0 flex-1"><div className="font-semibold">추가 가림 낱말</div>
            <div className="truncate text-xs text-ink-3">{d.collect_policy.mask_words.length ? d.collect_policy.mask_words.join(', ') : '없음'} (공통 가림 다음에 글자 그대로 [가림])</div>
            {words !== null && <div className="mt-2 flex gap-2"><input className="input flex-1" value={words} onChange={(e) => setWords(e.target.value)} placeholder="쉼표로 나눔 예: 근명고등학교, 우리동네" />
              <button className="btn sm" onClick={() => { setPolicy({ collect_policy: { mask_words: words.split(',').map((x) => x.trim()).filter(Boolean) } }); setWords(null) }}>저장</button></div>}
          </div>
          {canEdit && words === null && <button className="btn sm" onClick={() => setWords(d.collect_policy.mask_words.join(', '))}>바꾸기</button>}
        </div>
      </div>

      {(d.approvals.length > 0 || d.deployments.length > 0) && <>
        <div className="section-title">승인·배포 이력</div>
        <div className="card list">
          {d.approvals.map((a) => { const [lv, t] = APPR[a.status] ?? ['unknown', a.status]; return (
            <div key={a.id} className="list-row"><div className="min-w-0 flex-1"><div className="text-sm font-semibold">{a.kind === 'rollback' ? '롤백 승인' : '배포 승인'} · <span className="font-mono">{a.commit}</span></div>
              <div className="text-xs text-ink-3">요청 {when(a.created_at)}{a.decided_at ? ` · ${a.decided_by || '운영실'} ${when(a.decided_at)}` : ''}</div></div>
              <Status level={lv} text={t} /></div>) })}
          {d.deployments.map((x) => <div key={x.id} className="list-row"><div className="min-w-0 flex-1"><div className="text-sm">배포 <span className="font-mono">{x.commit}</span></div><div className="text-xs text-ink-3">{when(x.created_at)}</div></div>
            <Status level={x.status === 'succeeded' ? 'ok' : x.status === 'rolled_back' ? 'warn' : ['queued', 'claimed'].includes(x.status) ? 'info' : 'down'} text={x.status} /></div>)}
        </div>
      </>}
    </>
  )
}

type ApprRow = { id: string; service: string; kind: string; risk: string; status: string; title: string; fix_job_id: string | null; commit: string; requested_at: string; decided_at: string | null; decided_by: string; reauthenticated: boolean; wait_seconds: number | null; deployment: { status: string } | null }

export function Approvals() {
  const [st, setSt] = useState('')
  const { data } = useData<{ items: ApprRow[]; counts: Record<string, number> }>(`/approvals${st ? `?status=${st}` : ''}`, 30)
  return (
    <>
      <div className="notice mt-3">승인·거절·재수정 요청은 <b>운영실</b>에서만 합니다(대표 + 인증번호). 여기는 이력만 보여 줍니다.</div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {['', 'pending', 'approved', 'rejected', 'rework_requested', 'invalidated'].map((k) => (
          <button key={k} className={`chip ${st === k ? 'on' : ''}`} onClick={() => setSt(k)}>{k ? APPR[k][1] : '전체'} {k ? n(data?.counts[k] ?? 0) : ''}</button>))}
      </div>
      <div className="card list mt-2">
        {data?.items.length === 0 && <div className="empty">없습니다</div>}
        {data?.items.map((a) => { const [lv, t] = APPR[a.status] ?? ['unknown', a.status]; return (
          <Link key={a.id} to={a.fix_job_id ? `/ai/jobs/${a.fix_job_id}` : '/ai'} className="list-row">
            <div className="min-w-0 flex-1">
              <div className="text-xs text-ink-3">{a.service} · {a.kind === 'rollback' ? '롤백' : '배포'} · 위험 {a.risk}</div>
              <div className="truncate font-semibold">{a.title}</div>
              <div className="truncate text-xs text-ink-3">커밋 <span className="font-mono">{a.commit.slice(0, 12)}</span> · 요청 {when(a.requested_at)}
                {a.decided_at ? ` · ${a.decided_by || '운영실'} ${when(a.decided_at)}${a.reauthenticated ? '(재확인)' : ''}` : ''}
                {a.wait_seconds !== null ? ` · 대기 ${Math.round(a.wait_seconds)}초` : ''}{a.deployment ? ` · 배포 ${a.deployment.status}` : ''}</div>
            </div>
            <Status level={lv} text={t} />
          </Link>) })}
      </div>
    </>
  )
}

type UsageRow = { service: string; month: string; calls: number; cost_usd: number; input_tokens: number; output_tokens: number; cache_read_tokens: number; mock_calls: number; failed_calls: number }
type Usage = { rows: UsageRow[]; warnings: { level: string; text: string }[]; note: string
  summary: { today: { calls: number; cost_usd: number }; month: { calls: number; cost_usd: number }; daily_cap_usd: number; monthly_cap_usd: number }
  global: { ai_analysis_enabled: boolean; ai_fix_enabled: boolean; emergency_stop: boolean; calls_per_hour_cap: number; provider: string; real_ai_ready: boolean }
  services: { id: string; name: string; policy: { ai_allowed: boolean; paused: boolean } }[] }

export function UsagePanel({ ctx }: { ctx: Ctx }) {
  const { data: u, reload } = useData<Usage>('/ai/usage?months=6', 60)
  if (!u) return null
  const canSet = ctx.can('settings:update')
  const setG = async (key: string, v: boolean) => {
    try { await api(`/settings/${key}`, { method: 'PATCH', body: { value: v } }); toast('바꿨습니다'); reload() } catch (e) { toast((e as Error).message) }
  }
  const pause = async (id: string, v: boolean) => {
    try { await api(`/services/${id}/policies`, { method: 'PUT', body: { ai_policy: { paused: v } } }); toast(v ? '멈췄습니다' : '재개했습니다'); reload() } catch (e) { toast((e as Error).message) }
  }
  const months = [...new Set(u.rows.map((r) => r.month))].sort().reverse()
  return (
    <>
      {u.note && <div className="notice mt-3">{u.note}</div>}
      {u.warnings.map((w) => <div key={w.text} className={`notice ${w.level === 'stop' ? 'bad' : ''} mt-2`}>{w.text}</div>)}
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="card tile"><div className="k">오늘</div><div className="v">${u.summary.today.cost_usd.toFixed(2)}<small> / {u.summary.daily_cap_usd}</small></div></div>
        <div className="card tile"><div className="k">이번 달</div><div className="v">${u.summary.month.cost_usd.toFixed(2)}<small> / {u.summary.monthly_cap_usd}</small></div></div>
        <div className="card tile"><div className="k">시간당 호출 상한</div><div className="v">{n(u.global.calls_per_hour_cap)}</div></div>
        <div className="card tile"><div className="k">제공자</div><div className="v text-base!">{u.global.real_ai_ready ? '실제 Claude' : u.global.provider === 'mock' ? '시험용 모의' : '꺼짐'}</div></div>
      </div>
      <div className="section-title">AI 호출 켜기·끄기 <span className="text-xs font-normal text-ink-3">(전체는 대표)</span></div>
      <div className="card list">
        <div className="list-row"><div className="flex-1 font-semibold">AI 분석(전체)</div><Switch on={u.global.ai_analysis_enabled} disabled={!canSet} label="분석" onChange={(v) => setG('ai_analysis_enabled', v)} /></div>
        <div className="list-row"><div className="flex-1 font-semibold">AI 수정안(전체)</div><Switch on={u.global.ai_fix_enabled} disabled={!canSet} label="수정" onChange={(v) => setG('ai_fix_enabled', v)} /></div>
        {u.services.map((s) => <div key={s.id} className="list-row"><div className="flex-1"><div className="font-semibold">{s.name}</div>
          <div className="text-xs text-ink-3">{!s.policy.ai_allowed ? 'AI 금지(서비스 정책)' : s.policy.paused ? '일시 중지 — 켜면 재개' : '사용 중'}</div></div>
          <Switch on={!s.policy.paused && s.policy.ai_allowed} disabled={!ctx.can('services:update') || !s.policy.ai_allowed} label="사용" onChange={(v) => pause(s.id, !v)} /></div>)}
      </div>
      <div className="section-title">서비스별·월별</div>
      <div className="card card-pad overflow-x-auto">
        {u.rows.length === 0 ? <div className="empty">AI 호출 기록이 없습니다</div> : (
          <table className="tbl w-full text-sm">
            <thead><tr><th className="text-left">월</th><th className="text-left">서비스</th><th>호출</th><th>입력 토큰</th><th>출력 토큰</th><th>비용</th></tr></thead>
            <tbody>{months.flatMap((m) => u.rows.filter((r) => r.month === m).map((r) => (
              <tr key={m + r.service}><td>{m}</td><td>{r.service}</td><td className="text-right">{n(r.calls)}{r.mock_calls ? <small className="text-ink-3"> (모의 {r.mock_calls})</small> : ''}{r.failed_calls ? <small className="text-bad"> 실패 {r.failed_calls}</small> : ''}</td>
                <td className="text-right">{n(r.input_tokens)}</td><td className="text-right">{n(r.output_tokens)}</td><td className="text-right">${r.cost_usd.toFixed(3)}</td></tr>)))}</tbody>
          </table>)}
      </div>
    </>
  )
}

type Pipeline = { open_errors: number; ai_runs_24h: Record<string, number>; approvals_pending: number
  fix_jobs: { active: number; awaiting_approval: number; interrupted: number; failed: number; deployed: number }
  recent_deployments: { id: string; service: string; target: string; status: string; commit: string; at: string }[] }
type Queues = { ok: boolean; queues: Record<string, number>; fix_leases: number; ingest_queue_max: number; backlog_state: string }

export function PipelinePanel({ ctx }: { ctx: Ctx }) {
  const { data: p } = useData<Pipeline>('/overview/pipeline', 30)
  const q = useData<Queues>(ctx.can('system:read') ? '/system/queues' : null, 30).data
  if (!p) return null
  const ok = p.ai_runs_24h.succeeded ?? 0
  const all = Object.values(p.ai_runs_24h).reduce((a, b) => a + b, 0)
  return (
    <>
      <div className="section-title">AI 처리 흐름 <Link to="/ai" className="more">AI ›</Link></div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Link to="/errors?status=open" className={`card tile ${p.open_errors ? 'alert' : ''}`}><div className="k">처리 대기 오류</div><div className="v">{n(p.open_errors)}</div></Link>
        <div className="card tile"><div className="k">AI 분석(24시간)</div><div className="v">{n(ok)}<small> / {n(all)}</small></div></div>
        <Link to="/ai" className="card tile"><div className="k">수정 진행</div><div className="v">{n(p.fix_jobs.active)}{p.fix_jobs.interrupted ? <small className="text-bad"> 중단 {p.fix_jobs.interrupted}</small> : ''}</div></Link>
        <Link to="/ai?tab=approvals" className={`card tile ${p.approvals_pending ? 'alert' : ''}`}><div className="k">승인 대기</div><div className="v">{n(p.approvals_pending)}</div></Link>
      </div>
      {p.recent_deployments.length > 0 && <div className="card list mt-2">
        {p.recent_deployments.map((d) => <div key={d.id} className="list-row"><div className="min-w-0 flex-1"><div className="text-sm font-semibold">{d.service} → {d.target}</div>
          <div className="text-xs text-ink-3"><span className="font-mono">{d.commit}</span> · {ago(d.at)}</div></div>
          <Status level={d.status === 'succeeded' ? 'ok' : d.status === 'rolled_back' ? 'warn' : ['queued', 'claimed'].includes(d.status) ? 'info' : 'down'} text={d.status} /></div>)}
      </div>}
      {q && <div className="mt-2 text-xs text-ink-3">작업 큐 {n(q.queues.celery)}개 대기(상한 {n(q.ingest_queue_max)}) · 도는 수정 작업 {q.fix_leases}개 · {q.backlog_state === 'ok' ? '적체 없음' : q.backlog_state === 'warn' ? '적체 주의' : '적체 — 수집 일시 거절 중'}</div>}
    </>
  )
}
