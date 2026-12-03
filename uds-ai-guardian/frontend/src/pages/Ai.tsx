import { useState } from 'react'
import type { Ctx } from '../App'
import { ago, api, Link, n, SEV_NAME, sevLevel, Status, toast, Top, useData, useRoute, when } from '../lib'
import { Approvals, UsagePanel } from './Platform'
import type { Level } from '../types'

// PHASE 4~8 관리 화면. 승인 버튼은 없다 — 승인·거절은 운영실에서만(대표 + 인증번호).
type Run = { id: string; kind: string; status: string; is_mock: boolean; model: string; input_tokens: number; output_tokens: number; cost_usd: number; created_at: string; error: string }
type Budget = { today: { calls: number; cost_usd: number }; month: { calls: number; cost_usd: number }; daily_cap_usd: number; monthly_cap_usd: number; blocked_reason: string | null }
type AiStatus = { provider: string; model: string; key_configured: boolean; is_mock: boolean; real_ai_ready: boolean; note: string; budget: Budget }
type JobRow = { id: string; created_at: string; status: string; is_mock: boolean; risk_class: string; branch: string; head_commit: string; attempt: number; max_attempts: number; changed_files: string[]; last_error: string; service_name: string; error_title: string }
type TestResult = { name: string; category: string; status: string; detail: string; baseline?: string; regression?: boolean; pre_existing?: boolean }
type Job = JobRow & {
  diff: string; rationale: string; behavior_change: string; base_commit: string; security_findings: { file: string; issue: string }[]
  special_reasons: string[]; history: { at: string; event: string; [k: string]: unknown }[]; report: string
  error: { id: string; title: string; severity: string; count: number }
  analysis: Analysis | null
  tests: { id: string; stage: string; attempt: number; commit_sha: string; summary: { verdict?: string; counts?: Record<string, number>; regressions?: string[] }; results: TestResult[]; duration_ms: number }[]
  approvals: { id: string; kind: string; status: string; risk: string; commit_sha: string; decided_by: string; decided_at: string | null; decision_reason: string; created_at: string }[]
  deployments: { id: string; status: string; commit_sha: string; steps: { step: string; ok: boolean; detail: string }[]; error: string; created_at: string; finished_at: string | null; backup_ref: string }[]
  ai_runs: Run[]
}
export type Analysis = { id: string; created_at: string; status: string; is_mock: boolean; summary: string; cause: string; process: string; evidence: string[]; code_locations: { path: string; line: number; note: string }[]; functions: string[]; affected_features: string[]; reproducibility: string; recommended_fix: string; expected_files: string[]; side_effects: string; confidence: number; fix_risk: string; needs_info: string[]; commit_sha: string; error: string }

export const JOB_ST: Record<string, [Level, string]> = {
  queued: ['unknown', '대기'], generating: ['info', '수정안 만드는 중'], testing: ['info', '시험 중'], generated: ['info', '만듦'],
  needs_special_review: ['warn', '특별 검토 필요'], tests_failed: ['down', '시험 실패'], tests_passed: ['ok', '시험 통과'],
  awaiting_approval: ['warn', '운영실 승인 대기'], approved: ['ok', '승인'], rejected: ['down', '거절'], rework_requested: ['warn', '재수정 요청'],
  review_requested: ['warn', '추가 검토 요청'], deploying: ['info', '배포 중'], deployed: ['ok', '배포됨'], rolled_back: ['warn', '롤백됨'],
  deploy_failed: ['down', '배포 실패'], failed: ['down', '실패'], blocked: ['unknown', '막힘'], cancelled: ['unknown', '취소'],
  interrupted: ['warn', '중단됨(재개 가능)'],
}
const T_LV: Record<string, Level> = { PASS: 'ok', FAIL: 'down', BLOCKED: 'warn', NOT_APPLICABLE: 'unknown' }
const T_NAME: Record<string, string> = { PASS: '통과', FAIL: '실패', BLOCKED: '미실행', NOT_APPLICABLE: '해당 없음' }
const RISK: Record<string, string> = { low: '낮음', medium: '보통', high: '높음', special: '특별 위험' }

const AI_TABS = [['jobs', '작업'], ['approvals', '승인'], ['usage', '사용량·비용']] as const

export default function Ai({ ctx }: { ctx: Ctx }) {
  const route = useRoute()
  const tab = new URLSearchParams(route.split('?')[1] || '').get('tab') || 'jobs'
  const st = useData<AiStatus>('/ai/status', 60)
  const jobs = useData<{ items: JobRow[] }>('/ai/fix-jobs', 30)
  const deps = useData<{ items: { id: string; fix_job_id: string; target: string; is_production: boolean; status: string; commit_sha: string; created_at: string; error: string }[] }>('/ai/deployments', 30)
  const s = st.data
  return (
    <>
      <Top title="AI" sub="분석·수정안·시험·배포 (승인은 운영실에서)" />
      <div className="page">
        {s && <div className={`card hero ${s.real_ai_ready ? 'ok' : 'warn'}`}>
          <div className="min-w-0">
            <div className="big">{s.real_ai_ready ? `실제 Claude 연결됨 (${s.model})` : s.is_mock ? '시험용 모의 AI 로 동작 중' : 'AI 꺼짐'}</div>
            <div className="text-[13px] text-ink-2">{s.note || (s.is_mock ? '결과는 모두 "시험용 모의"로 표시되고 실제 분석으로 세지 않습니다' : '')}</div>
          </div>
        </div>}
        {s && <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div className="card tile"><div className="k">오늘 비용</div><div className="v">${s.budget.today.cost_usd.toFixed(2)}<small> / {s.budget.daily_cap_usd}</small></div></div>
          <div className="card tile"><div className="k">이번 달</div><div className="v">${s.budget.month.cost_usd.toFixed(2)}<small> / {s.budget.monthly_cap_usd}</small></div></div>
          <div className="card tile"><div className="k">오늘 호출</div><div className="v">{n(s.budget.today.calls)}</div></div>
          <div className={`card tile ${s.budget.blocked_reason ? 'alert' : ''}`}><div className="k">AI 상태</div><div className="v text-base!">{s.budget.blocked_reason ? '상한 도달' : '사용 가능'}</div></div>
        </div>}
        {s?.budget.blocked_reason && <div className="notice bad mt-2">{s.budget.blocked_reason} — AI 만 멈추고 오류 수집은 계속됩니다</div>}

        <div className="mt-3 flex gap-1.5">
          {AI_TABS.map(([k, label]) => <Link key={k} to={k === 'jobs' ? '/ai' : `/ai?tab=${k}`} className={`chip ${tab === k ? 'on' : ''}`}>{label}</Link>)}
        </div>
        {tab === 'approvals' && <Approvals />}
        {tab === 'usage' && <UsagePanel ctx={ctx} />}
        {tab === 'jobs' && <>
        <div className="section-title">수정 작업</div>
        <div className="card list">
          {jobs.data?.items.length === 0 && <div className="empty">아직 없습니다. 오류 상세에서 'AI 분석' 뒤 '수정안 만들기'</div>}
          {jobs.data?.items.map((j) => {
            const [lv, label] = JOB_ST[j.status] ?? ['unknown', j.status]
            return (
              <Link key={j.id} to={`/ai/jobs/${j.id}`} className="list-row">
                <div className="min-w-0 flex-1">
                  <div className="text-xs text-ink-3">{j.service_name} · {ago(j.created_at)} · 시도 {j.attempt}{j.is_mock ? ' · 시험용 모의' : ''}{j.risk_class === 'special' ? ' · 특별 위험' : ''}</div>
                  <div className="truncate font-semibold">{j.error_title}</div>
                  <div className="truncate font-mono text-xs text-ink-3">{j.branch || '-'} {j.head_commit ? `@ ${j.head_commit.slice(0, 10)}` : ''}</div>
                </div>
                <Status level={lv} text={label} />
                <span className="chev">›</span>
              </Link>
            )
          })}
        </div>

        <div className="section-title">배포 기록</div>
        <div className="card list">
          {deps.data?.items.length === 0 && <div className="empty">배포 기록이 없습니다</div>}
          {deps.data?.items.map((d) => (
            <Link key={d.id} to={`/ai/jobs/${d.fix_job_id}`} className="list-row">
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{d.target}{d.is_production ? ' (운영)' : ' (시험 환경)'}</div>
                <div className="truncate text-xs text-ink-3">{when(d.created_at)} · {d.commit_sha.slice(0, 10)}{d.error ? ` · ${d.error}` : ''}</div>
              </div>
              <Status level={d.status === 'succeeded' ? 'ok' : d.status === 'queued' || d.status === 'claimed' ? 'info' : d.status === 'rolled_back' ? 'warn' : 'down'} text={d.status} />
            </Link>
          ))}
        </div>
        </>}
      </div>
    </>
  )
}

export function JobPage({ id, ctx }: { id: string; ctx: Ctx }) {
  const { data: j, error, reload } = useData<Job>(`/ai/fix-jobs/${id}`, 15)
  const [busy, setBusy] = useState(false)
  if (error) return <><Top title="수정 작업" backTo="/ai" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!j) return <Top title="불러오는 중…" backTo="/ai" />
  const [lv, label] = JOB_ST[j.status] ?? ['unknown', j.status]
  const after = j.tests.filter((t) => t.stage === 'after')
  const special = async () => {
    const reason = prompt('특별 위험 수정안을 검토했습니다. 시험·승인 요청까지 진행할 이유(5자 이상)') ?? ''
    if (reason.length < 5) return
    setBusy(true)
    try { await api(`/ai/fix-jobs/${j.id}/special-review`, { method: 'POST', body: { reason } }); toast('진행합니다'); reload() } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const resume = async () => {
    setBusy(true)
    try { await api(`/ai/fix-jobs/${j.id}/resume`, { method: 'POST' }); toast('처음 시도부터 다시 합니다'); reload() } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const cancel = async () => {
    if (!confirm('이 작업을 취소할까요? 대기 중인 승인 요청도 무효가 됩니다.')) return
    setBusy(true)
    try { await api(`/ai/fix-jobs/${j.id}/cancel`, { method: 'POST' }); toast('취소했습니다'); reload() } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <>
      <Top title="수정 작업" sub={j.service_name} backTo="/ai" right={<Status level={lv} text={label} />} />
      <div className="page">
        <div className="card card-pad">
          <div className="text-base font-bold break-words"><Link to={`/errors/${j.error.id}`}>{j.error.title}</Link></div>
          {j.is_mock && <div className="notice mt-2 text-[13px]">시험용 모의 AI 결과입니다(실제 Claude 분석·수정 아님)</div>}
          <dl className="kv mt-3">
            <dt>브랜치</dt><dd className="font-mono text-[13px] break-all">{j.branch || '-'}</dd>
            <dt>커밋</dt><dd className="font-mono text-[12px] break-all">{j.base_commit.slice(0, 12)} → {j.head_commit.slice(0, 12) || '-'}</dd>
            <dt>위험</dt><dd>{j.risk_class === 'special' ? `특별 위험 — ${j.special_reasons.join('; ')}` : '일반'}</dd>
            <dt>시도</dt><dd>{j.attempt} / {j.max_attempts + 1}</dd>
            <dt>바뀐 파일</dt><dd className="font-mono text-[12px] break-all">{j.changed_files.join(', ') || '-'}</dd>
            {j.last_error && <><dt>멈춘 이유</dt><dd className="text-bad">{j.last_error}</dd></>}
          </dl>
          <div className="mt-3 flex flex-wrap gap-2">
            {j.status === 'needs_special_review' && ctx.me.role === 'owner' && <button className="btn sm primary" disabled={busy} onClick={special}>특별 검토 뒤 진행</button>}
            {j.status === 'interrupted' && ctx.can('ai:run') && <button className="btn sm" disabled={busy} onClick={resume}>재개</button>}
            {!['deployed', 'approved', 'cancelled', 'rejected'].includes(j.status) && ctx.can('ai:run') && <button className="btn sm danger" disabled={busy} onClick={cancel}>취소</button>}
          </div>
          <div className="notice mt-3 text-[13px]">승인·거절·재수정 요청은 운영실(ops.ggm.kr)의 AI 탭에서 대표가 인증번호로 합니다. 여기서는 승인할 수 없습니다.</div>
        </div>

        {j.analysis && <><div className="section-title">AI 분석</div><AnalysisCard a={j.analysis} /></>}

        {j.diff && <>
          <div className="section-title">바뀐 코드</div>
          <div className="card card-pad">
            {j.rationale && <div className="text-sm"><b>이유</b> {j.rationale}</div>}
            {j.behavior_change && <div className="mt-1 text-sm"><b>동작 변화</b> {j.behavior_change}</div>}
            {j.security_findings.length > 0 && <div className="notice bad mt-2 text-[13px]">{j.security_findings.map((f) => `${f.file}: ${f.issue}`).join(' · ')}</div>}
            <pre className="code mt-2">{j.diff}</pre>
          </div>
        </>}

        {after.map((t) => (
          <div key={t.id}>
            <div className="section-title">시험(시도 {t.attempt}) — {t.summary.verdict === 'passed' ? '통과' : t.summary.verdict === 'failed' ? '실패' : '미실행 있음'}
              <span className="text-xs font-normal text-ink-3"> · 통과 {t.summary.counts?.PASS ?? 0} · 실패 {t.summary.counts?.FAIL ?? 0} · 미실행 {t.summary.counts?.BLOCKED ?? 0} · 해당 없음 {t.summary.counts?.NOT_APPLICABLE ?? 0} · {Math.round(t.duration_ms / 1000)}초</span></div>
            <div className="card list">
              {t.results.map((r, i) => (
                <div key={i} className="list-row">
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold">{r.name}{r.regression ? ' · 회귀' : ''}{r.pre_existing ? ' · 수정 전에도 실패' : ''}</div>
                    <div className="truncate text-xs text-ink-3" title={r.detail}>{r.baseline ? `수정 전 ${T_NAME[r.baseline] ?? r.baseline} · ` : ''}{r.detail}</div>
                  </div>
                  <Status level={T_LV[r.status] ?? 'unknown'} text={T_NAME[r.status] ?? r.status} />
                </div>
              ))}
            </div>
          </div>
        ))}

        {j.approvals.length > 0 && <>
          <div className="section-title">승인(운영실)</div>
          <div className="card list">
            {j.approvals.map((a) => (
              <div key={a.id} className="list-row">
                <div className="min-w-0 flex-1">
                  <div className="font-semibold">{a.kind === 'rollback' ? '롤백 승인' : '배포 승인'} · 위험 {RISK[a.risk] ?? a.risk}</div>
                  <div className="truncate text-xs text-ink-3">커밋 {a.commit_sha.slice(0, 12)} · 요청 {when(a.created_at)}{a.decided_by ? ` · ${a.decided_by} ${when(a.decided_at)}` : ''}{a.decision_reason ? ` · ${a.decision_reason}` : ''}</div>
                </div>
                <Status level={a.status === 'approved' ? 'ok' : a.status === 'pending' ? 'warn' : 'unknown'} text={a.status} />
              </div>
            ))}
          </div>
        </>}

        {j.deployments.map((d) => (
          <div key={d.id}>
            <div className="section-title">배포 {when(d.created_at)} — {d.status}</div>
            <div className="card list">
              {d.steps.map((s, i) => (
                <div key={i} className="list-row"><div className="min-w-0 flex-1"><div className="font-semibold">{s.step}</div>
                  <div className="truncate text-xs text-ink-3">{s.detail}</div></div><Status level={s.ok ? 'ok' : 'down'} text={s.ok ? '성공' : '실패'} /></div>
              ))}
              {d.error && <div className="list-row text-sm text-bad">{d.error}</div>}
            </div>
          </div>
        ))}

        <div className="section-title">AI 호출·비용</div>
        <div className="card list">
          {j.ai_runs.map((r) => (
            <div key={r.id} className="list-row"><div className="min-w-0 flex-1"><div className="font-semibold">{r.kind} · {r.status}{r.is_mock ? ' · 모의' : ''}</div>
              <div className="text-xs text-ink-3">{when(r.created_at)} · {r.model} · 입력 {n(r.input_tokens)} · 출력 {n(r.output_tokens)} · ${r.cost_usd.toFixed(4)}{r.error ? ` · ${r.error}` : ''}</div></div></div>
          ))}
        </div>

        <details className="card card-pad mt-3"><summary className="cursor-pointer text-sm font-semibold">수정 결과 보고서</summary><pre className="code mt-2">{j.report}</pre></details>
        <details className="card card-pad"><summary className="cursor-pointer text-sm font-semibold">이력 {j.history.length}건</summary>
          <div className="mt-2 space-y-1 text-xs">{j.history.map((h, i) => <div key={i} className="font-mono break-all">{when(h.at)} {h.event} {JSON.stringify(Object.fromEntries(Object.entries(h).filter(([k]) => !['at', 'event'].includes(k))))}</div>)}</div>
        </details>
      </div>
    </>
  )
}

export function AnalysisCard({ a }: { a: Analysis }) {
  if (a.status !== 'completed') return <div className="card card-pad"><div className="notice text-[13px]">분석 {a.status === 'blocked' ? '보류' : '실패'}: {a.error}</div></div>
  return (
    <div className="card card-pad text-sm">
      {a.is_mock && <div className="notice mb-2 text-[13px]">시험용 모의 분석(실제 Claude 아님)</div>}
      <div><b>요약</b> {a.summary}</div>
      <div className="mt-1"><b>원인</b> {a.cause}</div>
      {a.process && <div className="mt-1"><b>발생 과정</b> {a.process}</div>}
      {a.evidence.length > 0 && <><div className="mt-2 font-semibold">근거</div><ul className="ml-5 list-disc">{a.evidence.map((x, i) => <li key={i}>{x}</li>)}</ul></>}
      {a.code_locations.length > 0 && <div className="mt-2 font-mono text-[12px] break-all">{a.code_locations.map((c) => `${c.path}:${c.line}`).join(' · ')}</div>}
      <dl className="kv mt-2">
        <dt>영향</dt><dd>{a.affected_features.join(', ') || '-'}</dd>
        <dt>재현</dt><dd>{a.reproducibility || '-'}</dd>
        <dt>해결 방법</dt><dd>{a.recommended_fix}</dd>
        <dt>예상 수정 파일</dt><dd className="font-mono text-[12px]">{a.expected_files.join(', ') || '-'}</dd>
        <dt>부작용</dt><dd>{a.side_effects || '-'}</dd>
        <dt>신뢰도·위험</dt><dd>{Math.round(a.confidence * 100)}% · 수정 위험 {RISK[a.fix_risk] ?? a.fix_risk}</dd>
        {a.needs_info.length > 0 && <><dt>더 필요한 정보</dt><dd>{a.needs_info.join(' · ')}</dd></>}
      </dl>
    </div>
  )
}

export function ErrorAiSection({ groupId, ctx, severity }: { groupId: string; ctx: Ctx; severity: string }) {
  const { data, reload } = useData<{ items: Analysis[]; jobs: { id: string; status: string; branch: string; created_at: string; is_mock: boolean }[] }>(`/errors/${groupId}/analyses`, 20)
  const [busy, setBusy] = useState(false)
  if (!ctx.can('ai:read')) return null
  const latest = data?.items[0]
  const run = async (path: string, body?: unknown, msg = '요청했습니다') => {
    setBusy(true)
    try { await api(path, { method: 'POST', body }); toast(msg); setTimeout(reload, 1500) } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <>
      <div className="section-title">AI 분석 <span className="text-xs font-normal text-ink-3">(가림 끝·개인정보 의심 없는 기록만 보냄 · 심각도 {SEV_NAME[severity]})</span></div>
      {latest ? <AnalysisCard a={latest} /> : <div className="card empty">아직 분석하지 않았습니다</div>}
      {ctx.can('ai:run') && <div className="mt-2 flex flex-wrap gap-2">
        <button className="btn sm" disabled={busy} onClick={() => run(`/errors/${groupId}/analyze`, undefined, 'AI 분석을 요청했습니다')}>AI 분석</button>
        {latest?.status === 'completed' && <button className="btn sm primary" disabled={busy} onClick={() => run('/ai/fix-jobs', { group_id: groupId }, '수정안 만들기를 시작했습니다')}>수정안 만들기</button>}
      </div>}
      {data && data.jobs.length > 0 && <div className="card list mt-2">
        {data.jobs.map((j) => { const [lv, label] = JOB_ST[j.status] ?? ['unknown', j.status]; return (
          <Link key={j.id} to={`/ai/jobs/${j.id}`} className="list-row"><div className="min-w-0 flex-1"><div className="truncate font-mono text-xs">{j.branch || '-'}</div>
            <div className="text-xs text-ink-3">{ago(j.created_at)}{j.is_mock ? ' · 모의' : ''}</div></div><Status level={lv} text={label} /><span className="chev">›</span></Link>) })}
      </div>}
    </>
  )
}

export const sevLv = sevLevel
