import { useEffect, useState } from 'react'
import { ago, api, BarChart, Link, n, navigate, toast, Top, useData, useRoute } from '../lib.jsx'

// 영업 지표(2026-11-30). UDJ·기록해·준비해를 UDJ 학교 번호로 묶은 학교 단위 집계만 본다(학생 개인 정보 없음).
const SIG_TONE = { renew: 'warn', lapsed: 'down', organic: 'ok', interest: 'ok', cross: 'unknown', idle: 'warn' }
const STATE_TONE = { active: 'ok', trial: 'warn', scheduled: 'ok', expired: 'down', none: 'unknown' }

function pct(a, b) {
  if (!b) return ''
  const p = Math.round(((a - b) / b) * 100)
  return `${p > 0 ? '+' : ''}${p}%`
}

function SigTag({ s }) {
  return <span className={`status ${SIG_TONE[s.key] || 'unknown'}`}>{s.name}</span>
}

function SchoolItem({ s }) {
  return (
    <Link to={`/sales/s/${encodeURIComponent(s.id)}`}>
      <div className="grow">
        <div className="row" style={{ gap: 6 }}>
          <span className="title ellipsis">{s.name}</span>
          <span className="tiny muted" style={{ flex: 'none' }}>{s.region}</span>
        </div>
        {s.signals.length > 0 && <div className="acct-meta">{[...new Map(s.signals.map((x) => [x.key, x])).values()].map((x) => <SigTag key={x.key} s={x} />)}</div>}
        {s.signals.slice(0, 2).map((x, i) => <div key={i} className="tiny ellipsis" style={{ marginTop: 3 }}>{x.text}</div>)}
        <div className="tiny muted ellipsis" style={{ marginTop: 3 }}>UDJ {s.contract.udj} · 기록해 {s.contract.diary} · 준비해 {s.contract.readyhae}</div>
      </div>
      <span className="chev">›</span>
    </Link>
  )
}

function SourceProblems({ sources }) {
  const bad = Object.entries(sources || {}).filter(([, v]) => v.error)
  if (!bad.length) return null
  return <div className="notice warn small" style={{ marginBottom: 10 }}>지난 집계에서 못 읽은 곳: {bad.map(([k, v]) => `${k}(${v.error.slice(0, 50)})`).join(', ')} — 그곳은 마지막 값입니다</div>
}

export default function Sales() {
  const { data: o, error } = useData('/sales', { every: 300 })
  if (error && !o) return <><Top title="영업" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!o) return <><Top title="영업" /><div className="page muted">불러오는 중…</div></>
  const s = o.summary
  const empty = !o.updated_at
  const total = o.trend.map((t) => t.udj + t.diary + t.readyhae)
  return (
    <>
      <Top title="영업" sub={o.updated_at ? `UDJ·기록해·준비해 학교 단위 · ${ago(o.updated_at)} 집계` : 'UDJ·기록해·준비해 학교 단위'}
        right={<div className="btns" style={{ flexWrap: 'nowrap' }}>
          <Link className="btn sm" to="/sales/docs">견적서·영수증</Link>
          <a className="btn sm" href="/api/sales/export.csv" download>CSV</a></div>} />
      <div className="page">
        <SourceProblems sources={o.sources} />
        {empty && <div className="notice small">아직 영업 지표를 받지 못했습니다. 수집기가 10분 안에 보냅니다.</div>}

        <div className="section-title">지금 연락할 학교 <Link className="more" to="/sales/schools">학교 전체 ›</Link></div>
        <div className="sig-grid">
          {o.signals.map((g) => (
            <Link key={g.key} to={`/sales/schools?signal=${g.key}`} className={`card sig ${g.count ? '' : 'zero'}`}>
              <div className="row" style={{ justifyContent: 'space-between', gap: 6 }}><SigTag s={g} /><b className="num" style={{ flex: 'none' }}>{n(g.count)}</b></div>
              <div className="tiny muted" style={{ marginTop: 5 }}>{g.help}</div>
            </Link>
          ))}
        </div>
        {o.top.length > 0 && <div className="card list" style={{ marginTop: 8 }}>{o.top.map((x) => <SchoolItem key={x.id} s={x} />)}</div>}

        <div className="section-title">계약 현황</div>
        <div className="tiles">
          <div className="card tile"><div className="k">UDJ 유료</div><div className="v">{n(s.udj_paid)}<small>무상 {n(s.udj_trial)}</small></div></div>
          <div className="card tile"><div className="k">기록해 좌석</div><div className="v">{n(s.diary_schools)}<small>{n(s.diary_holders)}/{n(s.diary_seats)}석</small></div></div>
          <div className="card tile"><div className="k">준비해 이용권</div><div className="v">{n(s.ready_schools)}</div></div>
          <div className="card tile"><div className="k">두 서비스 이상</div><div className="v">{n(s.two + s.all_three)}<small>셋 {n(s.all_three)}</small></div></div>
          <div className="card tile"><div className="k">개인 결제</div><div className="v">{n(s.diary_personal_paid)}<small>명</small></div></div>
          <div className="card tile"><div className="k">UDJ 학교 계정</div><div className="v">{n(s.udj_accounts)}<small>/{n(s.vocational)}곳</small></div></div>
        </div>

        <div className="section-title">최근 30일 우리동네 직업계고</div>
        <div className="tiles">
          <div className="card tile"><div className="k">페이지 조회</div><div className="v">{n(s.views30)}<small>{pct(s.views30, s.views_prev30)}</small></div></div>
          <div className="card tile"><div className="k">검색 노출</div><div className="v">{n(s.search30)}</div></div>
          <div className="card tile"><div className="k">진로 추천</div><div className="v">{n(s.quiz30)}</div></div>
          <div className="card tile"><div className="k">학교 문의</div><div className="v">{n(s.inq30)}</div></div>
          <div className="card tile"><div className="k">자료 받기</div><div className="v">{n(s.material_subs)}<small>누적</small></div></div>
          <div className="card tile"><div className="k">30일 활동</div><div className="v" style={{ fontSize: 15, paddingTop: 6 }}>기록해 {n(o.active30.diary)} · 준비해 {n(o.active30.readyhae)}</div></div>
        </div>
        <div className="tiny muted" style={{ marginTop: 6 }}>조회 옆 %는 그 전 30일과 견준 값입니다.</div>

        <div className="section-title">월별 가입(공용 계정, 가입한 곳 기준)</div>
        <div className="card card-pad">
          <BarChart labels={o.trend.map((t) => t.month)} values={total} name="가입" unit="명" fmt={(m) => (m ? `${Number(m.slice(5))}월` : '')} />
          <table className="tbl num">
            <thead><tr><th>월</th><th>UDJ</th><th>기록해</th><th>준비해</th></tr></thead>
            <tbody>{[...o.trend].reverse().slice(0, 6).map((t) => <tr key={t.month}><td>{t.month}</td><td>{t.udj}</td><td>{t.diary}</td><td>{t.readyhae}</td></tr>)}</tbody>
          </table>
        </div>

        <div className="section-title">지역별</div>
        <div className="card" style={{ overflowX: 'auto' }}>
          <table className="tbl num">
            <thead><tr><th>지역</th><th>직업계고</th><th>UDJ 유료</th><th>기록해</th><th>준비해</th><th>조회 30일</th><th>진로 수요 90일</th></tr></thead>
            <tbody>{o.regions.map((g) => (
              <tr key={g.region} onClick={() => navigate(`/sales/schools?region=${encodeURIComponent(g.region)}`)} style={{ cursor: 'pointer' }}>
                <td>{g.region}</td><td>{g.vocational}</td><td>{g.udj_paid || ''}</td><td>{g.diary || ''}</td><td>{g.ready || ''}</td><td>{n(g.views30)}</td><td>{g.demand90 || ''}</td>
              </tr>))}</tbody>
          </table>
        </div>

        {o.demand.length > 0 && <>
          <div className="section-title">진로 테스트 수요(학생이 원한 계열)</div>
          <div className="card list">
            {o.demand.map((g) => (
              <div key={g.region + g.axis} className="item">
                <div className="grow"><span className="title">{g.region}</span> <span className="small">· {g.axis_name}</span></div>
                <span className="tiny muted num">30일 {g.n30} · 90일 {g.n90}</span>
              </div>
            ))}
          </div>
          <div className="tiny muted" style={{ marginTop: 6 }}>수요가 많은 지역의 그 계열 학교에는 '찾는 학생이 이만큼 있다'는 근거가 됩니다.</div>
        </>}

        {o.apps.length > 0 && <>
          <div className="section-title">학교와 아직 안 이어진 준비해 이용권 신청</div>
          <div className="card list">{o.apps.map((a) => (
            <div key={a.id} className="item"><div className="grow"><div className="title">{a.name}</div><div className="tiny muted">{a.region} · {a.plan === 'per_student' ? `인원제 ${a.students || ''}명` : '학교 정액'} · {n(a.amount)}원 · {a.status === 'contacted' ? '연락함' : '접수'}</div></div><span className="tiny muted">{ago(a.created_at)}</span></div>
          ))}</div>
        </>}
      </div>
    </>
  )
}

const CONTRACTS = [['', '계약 전체'], ['any', '계약 있는 학교'], ['none', '계약 없는 학교']]
const PAGE = 50

export function SalesSchools() {
  const route = useRoute()
  const qs = new URLSearchParams(route.split('?')[1] || '')
  const signal = qs.get('signal') || ''
  const region = qs.get('region') || ''
  const contract = qs.get('contract') || ''
  const q = qs.get('q') || ''
  const [search, setSearch] = useState(q)
  const [more, setMore] = useState([])
  const set = (k, v) => {
    const p = new URLSearchParams({ signal, region, contract, q, [k]: v })
    for (const [kk, vv] of [...p.entries()]) if (!vv) p.delete(kk)
    navigate(`/sales/schools${p.toString() ? '?' + p.toString() : ''}`, { replace: true })
  }
  const base = `signal=${signal}&region=${encodeURIComponent(region)}&contract=${contract}&search=${encodeURIComponent(q)}`
  const { data, error } = useData(`/sales/schools?${base}&limit=${PAGE}`)
  useEffect(() => { setMore([]) }, [base])
  const items = data ? [...data.items, ...more] : []
  const loadMore = async () => {
    const d = await api(`/sales/schools?${base}&limit=${PAGE}&offset=${items.length}`)
    setMore((m) => [...m, ...d.items])
  }
  const help = data && signal ? data.signals.find((g) => g.key === signal)?.help : ''
  return (
    <>
      <Top title="영업 · 학교" backTo="/sales" right={<a className="btn sm" href={`/api/sales/export.csv?${base}`} download>CSV</a>} />
      <div className="page">
        <div className="chips">
          <button className={`chip ${!signal ? 'on' : ''}`} onClick={() => set('signal', '')}>전체</button>
          {data && data.signals.map((g) => (
            <button key={g.key} className={`chip ${signal === g.key ? 'on' : ''}`} onClick={() => set('signal', g.key)}>{g.name}<span className="n">{g.count}</span></button>
          ))}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); set('q', search.trim()) }} style={{ marginBottom: 8 }}>
          <input className="input" style={{ fontSize: 15, padding: '9px 12px' }} placeholder="학교 이름 찾기" value={search}
            onChange={(e) => setSearch(e.target.value)} enterKeyHint="search" aria-label="학교 찾기" />
        </form>
        <div className="row" style={{ gap: 6, marginBottom: 10 }}>
          <select className="input sel" value={region} onChange={(e) => set('region', e.target.value)} aria-label="지역">
            <option value="">지역 전체</option>
            {data && data.regions_list.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
          <select className="input sel" value={contract} onChange={(e) => set('contract', e.target.value)} aria-label="계약">
            {CONTRACTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        {help && <div className="notice small" style={{ marginBottom: 10 }}>{help}</div>}
        {error && <div className="notice bad">{error}</div>}
        {data && <div className="section-title" style={{ marginTop: 4 }}>{n(data.total)}곳 <span className="muted tiny" style={{ fontWeight: 400 }}>급한 순</span></div>}
        <div className="card list">
          {data && items.length === 0 && <div className="empty">해당하는 학교가 없습니다</div>}
          {items.map((s) => <SchoolItem key={s.id} s={s} />)}
        </div>
        {data && items.length < data.total && <button className="btn block" style={{ marginTop: 10 }} onClick={loadMore}>더 보기 ({n(data.total - items.length)}곳 남음)</button>}
      </div>
    </>
  )
}

function Num({ k, v, sub }) {
  return <div className="card tile"><div className="k">{k}</div><div className="v">{n(v)}{sub ? <small>{sub}</small> : null}</div></div>
}

export function SalesSchool({ id }) {
  const { data: s, error } = useData(`/sales/schools/${encodeURIComponent(id)}`)
  if (error) return <><Top title="학교" backTo="/sales/schools" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!s) return <Top title="불러오는 중…" backTo="/sales/schools" />
  const u = s.udj || {}, d = s.diary || {}, r = s.readyhae || {}
  const copy = async () => {
    try { await navigator.clipboard.writeText(s.pitch); toast('지표 문구를 복사했습니다') } catch (_) { toast('복사하지 못했습니다. 길게 눌러 복사하세요') }
  }
  return (
    <>
      <Top title={s.name} sub={[s.region, s.category].filter(Boolean).join(' · ')} backTo="/sales/schools" />
      <div className="page">
        <div className="btns">
          {s.phone && <a className="btn sm" href={`tel:${s.phone.replace(/[^\d]/g, '')}`}>전화 {s.phone}</a>}
          {s.website && <a className="btn sm" href={s.website.startsWith('http') ? s.website : `http://${s.website}`} target="_blank" rel="noreferrer">홈페이지</a>}
        </div>

        <div className="section-title">계약</div>
        <div className="card list">
          {[['UDJ', 'udj'], ['기록해', 'diary'], ['준비해', 'readyhae']].map(([name, k]) => (
            <div key={k} className="item">
              <div className="grow"><div className="title">{name}</div><div className="tiny muted">{s.contract[k]}</div></div>
              <span className={`status ${STATE_TONE[s.state[k]]}`}>{s.contract_state[k]}</span>
            </div>
          ))}
        </div>

        {s.signals.length > 0 && <>
          <div className="section-title">영업 신호</div>
          <div className="card list">{s.signals.map((x, i) => (
            <div key={i} className="item"><SigTag s={x} /><div className="grow small">{x.text}</div></div>
          ))}</div>
        </>}

        <div className="section-title">학교에 보낼 지표 문구 <button className="btn sm" style={{ marginLeft: 'auto' }} onClick={copy}>복사</button></div>
        <div className="card card-pad"><div className="mailbody small">{s.pitch}</div></div>
        <div className="tiny muted" style={{ marginTop: 6 }}>학생 개인 정보 없이 숫자만 담았습니다. 메일·문자에 붙여 쓰세요.</div>

        {s.udj && Object.keys(u).length > 0 && <>
          <div className="section-title">우리동네 직업계고(최근 30일)</div>
          <div className="tiles">
            <Num k="페이지 조회" v={u.views30} sub={pct(u.views30, u.views_prev30)} />
            <Num k="검색 노출" v={u.search30} />
            <Num k="진로 추천" v={u.quiz30} />
            <Num k="찜(누적)" v={u.favs} sub={u.favs30 ? `30일 +${u.favs30}` : ''} />
            <Num k="학교 문의" v={u.inq30} sub={u.inq_open ? `답 대기 ${u.inq_open}` : ''} />
            <Num k="자료 받기" v={u.material_subs} />
          </div>
          <div className="tiny muted" style={{ marginTop: 6 }}>
            학교 계정 {u.accounts ? '있음' : '없음'} · 재학생 인증 {n(u.verified)}명 · 소개 {u.has_intro ? '있음' : '없음'} · 학과 {u.has_depts ? '있음' : '없음'} · 누적 조회 {n(u.views_total)}
          </div>
        </>}

        {Object.keys(d).length > 0 && <>
          <div className="section-title">기록해</div>
          <div className="tiles">
            <Num k="가입 학생" v={d.students} />
            <Num k="30일 활동" v={d.active30} />
            <Num k="일지 30일" v={d.journals30} />
            <Num k="좌석" v={d.seats_active} sub={d.seats_active ? `배정 ${d.holders}` : ''} />
            <Num k="개인 결제" v={d.personal_paid} />
            <Num k="선생님·학교" v={d.staff} />
          </div>
        </>}

        {Object.keys(r).length > 0 && <>
          <div className="section-title">준비해</div>
          <div className="tiles">
            <Num k="가입 학생" v={r.students} />
            <Num k="30일 활동" v={r.active30} />
            <Num k="선생님" v={r.teachers} />
          </div>
          <div className="tiny muted" style={{ marginTop: 6 }}>
            {r.plan ? (r.plan === 'per_student' ? `인원제${r.seats ? ` ${r.seats}명` : ''}` : '학교 정액') : '요금제 없음'}
            {r.period_end ? ` · ${r.period_start || ''} ~ ${r.period_end}` : ''}{r.field ? ` · ${r.field}` : ''}
          </div>
        </>}
      </div>
    </>
  )
}
