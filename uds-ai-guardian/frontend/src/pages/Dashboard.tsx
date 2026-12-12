import type { Ctx } from '../App'
import { ago, BarChart, Icon, Link, n, pct, SEV_NAME, SEVS, sevLevel, Soon, STATE, Status, Top, useData } from '../lib'
import type { ErrorStats, MonitorRow, Overview, SystemStatus } from '../types'
import { PipelinePanel } from './Platform'

function level(ok: boolean | undefined) { return ok === undefined ? 'unknown' : ok ? 'ok' : 'down' }

export default function Dashboard({ ctx }: { ctx: Ctx }) {
  const canSys = ctx.can('system:read')
  const st = useData<SystemStatus>(canSys ? '/system/status' : null, 30)
  const ov = useData<Overview>('/monitoring/overview', 30)
  const mon = useData<{ items: MonitorRow[] }>('/monitoring/services', 30)
  const stats = useData<ErrorStats>('/errors/statistics?days=14', 60)
  const s = st.data
  const o = ov.data
  const core = s ? [s.database.ok, s.redis.ok, s.worker.ok] : []
  const bad = core.filter((x) => !x).length
  const down = o ? o.services_down : 0
  const heroLevel = !o ? 'unknown' : s?.emergency_stop ? 'warn' : down ? 'down' : (o.services_degraded || bad) ? 'warn' : 'ok'
  const heroText = !o ? '상태를 확인하는 중'
    : s?.emergency_stop ? '긴급 정지 중'
    : down ? `서비스 ${down}개 장애`
    : o.services_degraded ? `서비스 ${o.services_degraded}개 주의`
    : bad ? `중앙 시스템 구성 요소 ${bad}개에 문제` : '모든 서비스 정상'

  return (
    <>
      <Top title="현황" sub={`${ctx.me.name} · ${ctx.me.role_label}`} />
      <div className="page">
        <div className={`card hero ${heroLevel}`}>
          <Icon name={heroLevel === 'ok' ? 'check' : heroLevel === 'unknown' ? 'dash' : 'alert'} className="hero-icon" />
          <div className="min-w-0">
            <div className="big">{heroText}</div>
            {s && <div className="text-[13px] text-ink-2">버전 {s.app.version} · {s.app.env} · 여러 서비스 통합 관리(수집·AI 분석·수정·시험·승인·배포)</div>}
          </div>
        </div>
        {(st.error || ov.error) && <div className="notice bad mt-3">{st.error || ov.error}</div>}

        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          <Link to="/services" className="card tile"><div className="k">등록 서비스</div><div className="v">{n(o?.services_total)}</div></Link>
          <div className="card tile"><div className="k">정상</div><div className="v">{n(o?.services_ok)}</div></div>
          <div className={`card tile ${o && (o.services_down + o.services_degraded) ? 'alert' : ''}`}><div className="k">장애·주의</div>
            <div className="v">{n(o?.services_down)}<small> · {n(o?.services_degraded)}</small></div></div>
          <Link to="/errors" className="card tile"><div className="k">오늘 오류</div><div className="v">{n(o?.errors_today)}<small>번</small></div></Link>
          <Link to="/errors?status=open" className={`card tile ${o?.open_errors ? 'alert' : ''}`}><div className="k">미해결</div><div className="v">{n(o?.open_errors)}</div></Link>
          <div className="card tile"><div className="k">승인 대기</div><div className="v">{n(s?.counts.approvals_pending)}</div></div>
        </div>
        {o && <div className="mt-2 flex flex-wrap gap-1.5">
          {SEVS.map((k) => <Link key={k} to={`/errors?status=open&severity=${k}`} className="chip">
            <Status level={sevLevel(k)} text={`${SEV_NAME[k]} ${n(o.open_by_severity[k])}`} /></Link>)}
        </div>}

        {ctx.can('ai:read') && <PipelinePanel ctx={ctx} />}

        <div className="section-title">서비스별 현황 <Link to="/services" className="more">모두 ›</Link></div>
        <div className="card list">
          {mon.data?.items.length === 0 && <div className="empty">{ctx.me.all_services ? '등록된 서비스가 없습니다' : '맡은 서비스가 없습니다'}</div>}
          {mon.data?.items.map((v) => (
            <Link key={v.id} to={`/services/${v.id}`} className="list-row">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 font-semibold">{v.name} {v.is_pilot && <span className="badge">시범</span>}</div>
                <div className="truncate text-xs text-ink-3">
                  마지막 보고 {v.last_report_at ? ago(v.last_report_at) : '없음'} · 오늘 오류 {n(v.errors_today)}번
                  {v.metric ? ` · CPU ${pct(v.metric.cpu_percent)} · 메모리 ${pct(v.metric.mem_percent)} · 디스크 ${pct(v.metric.disk_percent)}` : ''}
                </div>
                {v.latest_error && <div className="truncate text-xs text-ink-2">최근: [{SEV_NAME[v.latest_error.severity]}] {v.latest_error.title} · {ago(v.latest_error.last_seen_at)}</div>}
                {v.reasons.length > 0 && v.state !== 'ok' && <div className="truncate text-xs text-bad">{v.reasons.join(' · ')}</div>}
              </div>
              <Status level={STATE[v.state].level} text={STATE[v.state].label} />
              <span className="chev">›</span>
            </Link>
          ))}
        </div>

        <div className="section-title">오류 발생 (14일) <Link to="/errors" className="more">오류 보기 ›</Link></div>
        <div className="card card-pad">
          {stats.data && stats.data.total_groups === 0
            ? <div className="empty">아직 수집된 오류가 없습니다.<br />서비스에 수집 키를 발급하고 SDK 를 붙이면 여기에 쌓입니다.</div>
            : stats.data && <BarChart labels={stats.data.daily.map((d) => d.day)} values={stats.data.daily.map((d) => d.events)}
              name="발생" unit="번" fmt={(d) => { const [, m, dd] = d.split('-'); return m ? `${+m}/${+dd}` : d }} />}
        </div>

        {s && <>
          <div className="section-title">중앙 시스템 구성 요소</div>
          <div className="card list">
            <Row name="PostgreSQL" lv={level(s.database.ok)} sub={s.database.ok ? `${s.database.version} · ${s.database.latency_ms}ms` : s.database.detail} />
            <Row name="Redis" lv={level(s.redis.ok)} sub={s.redis.ok ? `${s.redis.latency_ms}ms` : s.redis.detail} />
            <Row name="작업 처리기(Celery)" lv={level(s.worker.ok)} sub={s.worker.ok ? `worker ${s.worker.workers}개 · 수집 큐 처리` : s.worker.detail} />
            <Row name="운영실 연동" lv={s.ops_room.ok ? (s.ops_room.mode === 'http' ? 'ok' : 'warn') : 'down'}
              text={s.ops_room.mode === 'http' ? '연결' : s.ops_room.mode === 'mock' ? '모의(Mock)' : '꺼짐'} sub={s.ops_room.detail} />
            <Row name="긴급 정지" lv={s.emergency_stop ? 'warn' : 'ok'} text={s.emergency_stop ? '켜짐' : '꺼짐'} sub="설정에서 바꿉니다(대표)" />
          </div>
        </>}

        <div className="section-title">다음 단계 기능</div>
        <div className="card list">
          <Soon title="실제 Claude 분석" desc="Guardian 전용 Anthropic 키를 넣으면 시험용 모의 AI 대신 실제 분석(지금은 보류)" phase="키 등록 뒤" />
          <Soon title="운영 배포" desc="승인된 수정을 운영 서버에 반영 — 배포 에이전트 설치·운영 대상 켜기는 대표 승인 뒤" phase="승인 뒤" />
        </div>
      </div>
    </>
  )
}

function Row({ name, lv, sub, text }: { name: string; lv: 'ok' | 'warn' | 'down' | 'unknown'; sub?: string; text?: string }) {
  return (
    <div className="list-row">
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{name}</div>
        {sub && <div className="truncate text-xs text-ink-3">{sub}</div>}
      </div>
      <Status level={lv} text={text} />
    </div>
  )
}
