import { useState } from 'react'
import type { Ctx } from '../App'
import {
  ago, api, BarChart, KIND_NAME, Link, n, navigate, Pager, SEV_NAME, SEVS, sevLevel, SOURCE_NAME, Status, STATUS_NAME,
  toast, Top, useData, useRoute, when,
} from '../lib'
import type { ErrorDetail, ErrorGroup, ErrorStats, Page, Service, Trend } from '../types'
import { ErrorAiSection } from './Ai'

const STATUS_CHIPS: [string, string][] = [['', '전체'], ['open', '열림'], ['resolved', '해결'], ['muted', '무시']]
const SOURCE_CHIPS: [string, string][] = [['', '서버·화면'], ['backend', '서버'], ['frontend', '화면'], ['ops_room', '운영실']]
const st = (s: string) => (s === 'open' ? 'down' : s === 'resolved' ? 'ok' : 'unknown')

export default function Errors() {
  const route = useRoute()
  const qs = new URLSearchParams(route.split('?')[1] || '')
  const cur = {
    status: qs.get('status') || '', severity: qs.get('severity') || '', source: qs.get('source') || '',
    service_id: qs.get('service_id') || '', q: qs.get('q') || '', sort: qs.get('sort') || '', page: qs.get('page') || '1',
  }
  const [q, setQ] = useState(cur.q)
  const set = (k: string, v: string) => {
    const p = Object.fromEntries(Object.entries({ ...cur, page: '1', [k]: v }).filter(([, x]) => x))
    navigate(`/errors?${new URLSearchParams(p)}`, { replace: true })
  }
  const params = new URLSearchParams(Object.fromEntries(Object.entries({ ...cur, size: '30' }).filter(([, x]) => x)))
  const { data, error } = useData<Page<ErrorGroup>>(`/errors?${params}`, 60)
  const stats = useData<ErrorStats>(`/errors/statistics?days=7${cur.service_id ? `&service_id=${cur.service_id}` : ''}`, 60)
  const svcs = useData<Page<Service>>('/services?size=100')
  const s = stats.data

  return (
    <>
      <Top title="오류" sub="서비스별로 묶은 오류 (개인정보 가림 뒤 저장)" />
      <div className="page">
        <div className="grid grid-cols-3 gap-2">
          <div className={`card tile ${s?.open_groups ? 'alert' : ''}`}><div className="k">미해결</div><div className="v">{n(s?.open_groups)}</div></div>
          <div className="card tile"><div className="k">오늘 발생</div><div className="v">{n(s?.events_today)}<small>번</small></div></div>
          <div className="card tile"><div className="k">7일 발생</div><div className="v">{n(s?.events_in_period)}<small>번</small></div></div>
        </div>
        {s && <div className="mt-2 flex flex-wrap gap-1.5">
          {SEVS.map((k) => <button key={k} className={`chip ${cur.severity === k ? 'on' : ''}`} onClick={() => set('severity', cur.severity === k ? '' : k)}>
            {SEV_NAME[k]} 미해결 {n(s.open_by_severity[k])}</button>)}
        </div>}
        <div className="mt-3 mb-2 flex gap-2">
          <select className="input sm max-w-[45%]" aria-label="서비스" value={cur.service_id} onChange={(e) => set('service_id', e.target.value)}>
            <option value="">모든 서비스</option>
            {svcs.data?.items.map((sv) => <option key={sv.id} value={sv.id}>{sv.name}</option>)}
          </select>
          <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); set('q', q.trim()) }}>
            <input className="input sm" placeholder="제목·위치 검색" maxLength={100} value={q} onChange={(e) => setQ(e.target.value)} aria-label="오류 검색" />
            <button className="btn sm">검색</button>
          </form>
        </div>
        <div className="chips">{STATUS_CHIPS.map(([k, l]) => <button key={k} className={`chip ${cur.status === k ? 'on' : ''}`} onClick={() => set('status', k)}>{l}</button>)}</div>
        <div className="chips">
          {SOURCE_CHIPS.map(([k, l]) => <button key={k} className={`chip ${cur.source === k ? 'on' : ''}`} onClick={() => set('source', k)}>{l}</button>)}
          <select className="input sm ml-auto w-auto" aria-label="정렬" value={cur.sort} onChange={(e) => set('sort', e.target.value)}>
            <option value="">최근 발생순</option><option value="severity">심각도순</option><option value="count">많이 난 순</option><option value="first_seen">처음 본 순</option>
          </select>
        </div>
        {error && <div className="notice bad">{error}</div>}
        <div className="card list">
          {!data && !error && <div className="empty">불러오는 중…</div>}
          {data && data.items.length === 0 && (s?.total_groups === 0
            ? <div className="empty">아직 수집된 오류가 없습니다.<br />서비스에 수집 키를 발급하고 SDK 를 붙이면 여기에 쌓입니다.</div>
            : <div className="empty">조건에 맞는 오류가 없습니다</div>)}
          {data?.items.map((e) => (
            <Link key={e.id} to={`/errors/${e.id}`} className="list-row">
              <div className="min-w-0 flex-1">
                <div className="text-xs text-ink-3">{e.service_name} · {SOURCE_NAME[e.source] ?? e.source} · {KIND_NAME[e.kind] ?? e.kind}</div>
                <div className="truncate font-semibold">{e.title}</div>
                <div className="truncate text-xs text-ink-3">모두 {n(e.event_count)}번 · 처음 {when(e.first_seen_at)} · 마지막 {ago(e.last_seen_at)}</div>
              </div>
              <div className="flex flex-col items-end gap-1">
                <Status level={sevLevel(e.severity)} text={SEV_NAME[e.severity]} />
                <span className="text-xs text-ink-3">{STATUS_NAME[e.status]}</span>
              </div>
              <span className="chev">›</span>
            </Link>
          ))}
        </div>
        {data && <Pager page={data.page} size={data.size} total={data.total} onPage={(p) => set('page', String(p))} />}
      </div>
    </>
  )
}

export function ErrorDetailPage({ id, ctx }: { id: string; ctx: Ctx }) {
  const { data: e, error, setData } = useData<ErrorDetail>(`/errors/${id}`)
  const [span, setSpan] = useState<'hour' | 'day'>('hour')
  const trend = useData<Trend>(`/errors/${id}/trend?bucket=${span}&span=${span === 'hour' ? 48 : 14}`, 60)
  const [busy, setBusy] = useState(false)
  if (error) return <><Top title="오류" backTo="/errors" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!e) return <Top title="불러오는 중…" backTo="/errors" />
  const canManage = ctx.can('errors:manage')
  const patch = async (body: Record<string, string>, msg: string) => {
    setBusy(true)
    try { setData(await api<ErrorDetail>(`/errors/${e.id}`, { method: 'PATCH', body })); toast(msg) }
    catch (x) { toast((x as Error).message) } finally { setBusy(false) }
  }
  const last = e.events[0]
  return (
    <>
      <Top title="오류" sub={e.service_name} backTo="/errors" right={<Status level={st(e.status)} text={STATUS_NAME[e.status]} />} />
      <div className="page">
        <div className="card card-pad">
          <div className="text-base font-bold break-words">{e.title}</div>
          <dl className="kv mt-3">
            <dt>심각도</dt><dd><Status level={sevLevel(e.severity)} text={SEV_NAME[e.severity]} />
              <span className="ml-2 text-xs text-ink-3">{e.severity_source === 'admin' ? '관리자 지정' : '규칙'} · {e.severity_reason}</span></dd>
            <dt>종류</dt><dd>{SOURCE_NAME[e.source] ?? e.source} · {KIND_NAME[e.kind] ?? e.kind}</dd>
            <dt>오류 유형</dt><dd className="font-mono text-[13px]">{e.exception_type || '-'}</dd>
            <dt>어디서</dt><dd className="font-mono text-[13px] break-all">{e.location || '-'}</dd>
            <dt>서비스</dt><dd><Link to={`/services/${e.service_id}`}>{e.service_name}</Link>{e.environment ? ` · ${e.environment}` : ''}</dd>
            <dt>횟수</dt><dd>{n(e.event_count)}번 <span className="text-xs text-ink-3">(저장한 기록 {n(e.stored_count)}건)</span></dd>
            <dt>처음</dt><dd>{when(e.first_seen_at, true)}</dd>
            <dt>마지막</dt><dd>{when(e.last_seen_at, true)} ({ago(e.last_seen_at)})</dd>
            <dt>릴리스</dt><dd className="font-mono text-[13px]">{e.last_release || '-'}</dd>
            <dt>fingerprint</dt><dd className="font-mono text-[12px] break-all text-ink-2">{e.fingerprint}</dd>
            {e.status_changed_at && <><dt>처리</dt><dd>{STATUS_NAME[e.status]} · {e.status_changed_by ?? '자동(다시 발생)'} · {when(e.status_changed_at)}</dd></>}
          </dl>
          {canManage && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {e.status !== 'resolved' && <button className="btn sm primary" disabled={busy} onClick={() => patch({ status: 'resolved' }, '해결로 바꿨습니다')}>해결</button>}
              {e.status !== 'muted' && <button className="btn sm" disabled={busy} onClick={() => patch({ status: 'muted' }, '무시로 바꿨습니다(알림 안 함)')}>무시</button>}
              {e.status !== 'open' && <button className="btn sm" disabled={busy} onClick={() => patch({ status: 'open' }, '다시 열었습니다')}>다시 열기</button>}
              <select className="input sm ml-auto w-auto" aria-label="심각도 바꾸기" value={e.severity} disabled={busy}
                onChange={(x) => { const r = prompt('심각도를 바꾸는 이유(선택)') ?? ''; patch({ severity: x.target.value, reason: r.slice(0, 200) }, '심각도를 바꿨습니다') }}>
                {SEVS.map((k) => <option key={k} value={k}>{SEV_NAME[k]}</option>)}
              </select>
            </div>
          )}
        </div>

        <ErrorAiSection groupId={e.id} ctx={ctx} severity={e.severity} />

        <div className="section-title">발생 추이
          <span className="more flex gap-1">
            <button className={`chip ${span === 'hour' ? 'on' : ''}`} onClick={() => setSpan('hour')}>48시간</button>
            <button className={`chip ${span === 'day' ? 'on' : ''}`} onClick={() => setSpan('day')}>14일</button>
          </span>
        </div>
        <div className="card card-pad">
          {trend.data ? <BarChart labels={trend.data.points.map((p) => p.t)} values={trend.data.points.map((p) => p.count)} name="발생" unit="번"
            fmt={(t) => span === 'hour' ? new Date(t).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', hour12: false }) : t.slice(5).replace('-', '/')} />
            : <div className="empty">불러오는 중…</div>}
        </div>

        {last && (last.request_path || last.http_status || last.browser) && <>
          <div className="section-title">관련 요청·환경 <span className="text-xs font-normal text-ink-3">(최근 기록 기준 · 요청 본문·쿼리는 모으지 않음)</span></div>
          <div className="card card-pad">
            <dl className="kv">
              {last.request_path && <><dt>요청</dt><dd className="font-mono text-[13px] break-all">{last.request_method} {last.request_path}</dd></>}
              {last.http_status !== null && <><dt>응답</dt><dd>{last.http_status}</dd></>}
              {last.processing_ms !== null && <><dt>처리 시간</dt><dd>{n(last.processing_ms)}ms</dd></>}
              {last.browser && <><dt>브라우저</dt><dd>{last.browser} · {last.os || '-'}</dd></>}
              {Object.keys(last.context || {}).length > 0 && <><dt>추가 정보</dt><dd className="font-mono text-[12px] break-all">{JSON.stringify(last.context)}</dd></>}
            </dl>
          </div>
        </>}

        <div className="section-title">최근 기록 {e.events.length}건 <span className="text-xs font-normal text-ink-3">(개인정보 가림 처리된 값)</span></div>
        {e.events.length === 0 && <div className="card empty">저장된 기록이 없습니다(횟수만 셈)</div>}
        {e.events.map((ev) => (
          <div key={ev.id} className="card card-pad">
            <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
              <span>{when(ev.occurred_at, true)}</span>
              {ev.occurrence_count > 1 && <span className="badge gray">{n(ev.occurrence_count)}번 합침</span>}
              {ev.request_path && <span className="font-mono">{ev.request_method} {ev.request_path}{ev.http_status ? ` → ${ev.http_status}` : ''}</span>}
              {ev.release && <span>· {ev.release}</span>}
              {ev.pii_suspect && <span className="badge">개인정보 의심 · AI 제외</span>}
            </div>
            {ev.message && <div className="mt-1 text-sm whitespace-pre-wrap break-words">{ev.message}</div>}
            {ev.stacktrace && <pre className="code mt-2">{ev.stacktrace}</pre>}
          </div>
        ))}
      </div>
    </>
  )
}
