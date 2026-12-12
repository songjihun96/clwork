import { useEffect, useState } from 'react'
import { ago, api, n, navigate, Top, useData, useRoute, when } from '../lib.jsx'

// 회원 목록(2026-11-30). 가입한 곳 = 그 계정을 처음 만든 플랫폼.
// 우리동네 직업계고·기록해·준비해는 계정 하나를 같이 쓰므로 '쓰는 곳'이 여러 개일 수 있다.
const COLOR = { udj: '#2563eb', diary: '#16a34a', readyhae: '#f59e0b', issued: '#64748b', udlms: '#7c3aed', gangsa: '#db2777' }
const USE_NAME = { udj: 'UDJ', diary: '기록해', readyhae: '준비해', udlms: 'udlms', gangsa: '강사잇다' }
const STATUS = [['', '모든 상태'], ['active', '사용 중'], ['guardian', '보호자 동의 대기'], ['suspended', '기간 정지'], ['blocked', '정지'], ['withdrawn', '탈퇴']]
const USES = [['', '쓰는 곳 전체'], ['diary', '기록해 쓰는'], ['readyhae', '준비해 쓰는']]
const PAGE = 50

function SignupTag({ id, name }) {
  return <span className="ptag" style={{ '--c': COLOR[id] || '#64748b' }}><i />{name}</span>
}

function StatusTag({ s, name }) {
  if (s === 'active') return null
  return <span className={`status ${s === 'withdrawn' ? 'unknown' : s === 'guardian' ? 'warn' : 'down'}`}>{name}</span>
}

export default function Accounts() {
  const route = useRoute()
  const qs = new URLSearchParams(route.split('?')[1] || '')
  const signup = qs.get('signup') || ''
  const uses = qs.get('uses') || ''
  const status = qs.get('status') || ''
  const q = qs.get('q') || ''
  const [search, setSearch] = useState(q)
  const [more, setMore] = useState([])
  const [loadingMore, setLoadingMore] = useState(false)
  const set = (k, v) => {
    const p = new URLSearchParams({ signup, uses, status, q, [k]: v })
    for (const [kk, vv] of [...p.entries()]) if (!vv) p.delete(kk)
    navigate(`/accounts${p.toString() ? '?' + p.toString() : ''}`, { replace: true })
  }
  const base = `signup=${signup}&uses=${uses}&status=${status}&search=${encodeURIComponent(q)}`
  const { data, error } = useData(`/accounts?${base}&limit=${PAGE}`, { every: 120 })
  useEffect(() => { setMore([]) }, [base])

  const items = data ? [...data.items, ...more] : []
  const loadMore = async () => {
    setLoadingMore(true)
    try {
      const d = await api(`/accounts?${base}&limit=${PAGE}&offset=${items.length}`)
      setMore((m) => [...m, ...d.items])
    } finally { setLoadingMore(false) }
  }
  const srcErr = data ? Object.entries(data.sources || {}).filter(([, v]) => v.error) : []
  const shared = signup === '' || ['udj', 'diary', 'readyhae', 'issued'].includes(signup)

  return (
    <>
      <Top title="회원" sub={data?.updated_at ? `모든 플랫폼 계정 · ${ago(data.updated_at)} 집계(10분마다)` : '모든 플랫폼 계정'} />
      <div className="page">
        <div className="chips" role="tablist" aria-label="가입한 곳">
          <button className={`chip ${!signup ? 'on' : ''}`} onClick={() => set('signup', '')}>전체<span className="n">{data ? n(data.all_count) : ''}</span></button>
          {data && data.signups.map((s) => (
            <button key={s.id} className={`chip ${signup === s.id ? 'on' : ''}`} onClick={() => set('signup', s.id)}>
              <i className="chip-dot" style={{ background: COLOR[s.id] }} />{s.name}<span className="n">{n(s.count)}</span>
            </button>
          ))}
        </div>
        {data && <div className="tiny muted" style={{ margin: '-2px 0 8px' }}>
          오늘 가입 {data.signups.filter((s) => s.today).map((s) => `${s.name} ${s.today}`).join(' · ') || '없음'}
        </div>}
        <form onSubmit={(e) => { e.preventDefault(); set('q', search.trim()) }} style={{ marginBottom: 8 }}>
          <input className="input" style={{ fontSize: 15, padding: '9px 12px' }} placeholder="이름·이메일·학교(기관) 찾기" value={search}
            onChange={(e) => setSearch(e.target.value)} enterKeyHint="search" aria-label="회원 찾기" />
        </form>
        <div className="row" style={{ gap: 6, marginBottom: 10 }}>
          <select className="input sel" value={status} onChange={(e) => set('status', e.target.value)} aria-label="상태">
            {STATUS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          {shared && <select className="input sel" value={uses} onChange={(e) => set('uses', e.target.value)} aria-label="쓰는 곳">
            {USES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>}
        </div>

        {signup === 'issued' && <div className="notice small" style={{ marginBottom: 10 }}>본인이 가입하지 않고 만든 계정입니다 — 학교 계정, 운영자·상담 직원 계정, 학교가 만든 선생님 계정.</div>}
        {['udj', 'diary', 'readyhae'].includes(signup) && <div className="notice small" style={{ marginBottom: 10 }}>
          우리동네 직업계고·기록해·준비해는 계정을 같이 씁니다. 가입한 곳은 계정이 생긴 시각과 각 플랫폼 회원 정보가 생긴 시각으로 판정합니다.
        </div>}
        {srcErr.length > 0 && <div className="notice warn small" style={{ marginBottom: 10 }}>
          지난 집계에서 못 읽은 곳: {srcErr.map(([k, v]) => `${USE_NAME[k] || k}(${v.error.slice(0, 60)})`).join(', ')} — 그곳은 마지막으로 읽은 목록입니다
        </div>}
        {error && <div className="notice bad">{error}</div>}
        {data && data.all_count === 0 && !error && <div className="notice small">아직 회원 목록을 받지 못했습니다. 수집기가 10분 안에 보냅니다.</div>}

        {data && <div className="section-title" style={{ marginTop: 4 }}>{q ? `‘${q}’ ` : ''}{n(data.total)}명 <span className="muted tiny" style={{ fontWeight: 400 }}>최근 가입 순</span></div>}
        <div className="card list">
          {data && items.length === 0 && <div className="empty">해당하는 계정이 없습니다</div>}
          {items.map((a) => (
            <a key={a.key} href={`/accounts/${encodeURIComponent(a.key)}`} onClick={(e) => { e.preventDefault(); navigate(`/accounts/${encodeURIComponent(a.key)}`) }}>
              <div className="grow">
                <div className="row" style={{ gap: 6 }}>
                  <span className="title ellipsis">{a.name || '(이름 없음)'}</span>
                  <StatusTag s={a.status} name={a.status_name} />
                </div>
                <div className="tiny muted ellipsis">{a.email || '-'}{a.school ? ` · ${a.school}` : ''}</div>
                <div className="acct-meta">
                  <SignupTag id={a.signup} name={a.signup_name} />
                  {a.group === 'shared' && a.uses.filter((u) => u !== 'udj' && u !== a.signup).map((u) => <span key={u} className="use">{USE_NAME[u]} 이용</span>)}
                  <span className="tiny muted">{when(a.created_at, true)} 가입</span>
                </div>
              </div>
              <span className="chev">›</span>
            </a>
          ))}
        </div>
        {data && items.length < data.total && (
          <button className="btn block" style={{ marginTop: 10 }} disabled={loadingMore} onClick={loadMore}>
            {loadingMore ? '불러오는 중…' : `더 보기 (${n(data.total - items.length)}명 남음)`}
          </button>
        )}
      </div>
    </>
  )
}

function Field({ k, v }) {
  return <div className="kv"><span>{k}</span><b>{v === null || v === undefined || v === '' ? '-' : v}</b></div>
}

const ROLE_UDJ = { student: '학생', teacher: '선생님', school: '학교', cs: '상담 직원', admin: '운영자' }
const ROLE_READY = { student: '학생', teacher: '선생님', super: '최종관리자' }
const ROLE_GANGSA = { teacher: '교사', instructor: '강사', admin: '관리자' }
const VERIFY = { pending: '인증 대기', approved: '인증됨', rejected: '반려' }

export function AccountDetail({ id }) {
  const { data: a, error } = useData(`/accounts/${encodeURIComponent(id)}`)
  if (error) return <><Top title="회원" backTo="/accounts" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!a) return <Top title="불러오는 중…" backTo="/accounts" />
  const d = a.detail || {}
  return (
    <>
      <Top title={a.name || '(이름 없음)'} sub={a.email} backTo="/accounts" />
      <div className="page">
        <div className="card card-pad">
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <SignupTag id={a.signup} name={`${a.signup_name}에서 가입`} />
            <span className={`status ${a.status === 'active' ? 'ok' : a.status === 'withdrawn' ? 'unknown' : a.status === 'guardian' ? 'warn' : 'down'}`}>{a.status_name}</span>
          </div>
          <div className="small" style={{ marginTop: 8 }}>{a.signup_note}</div>
          <div className="kvs" style={{ marginTop: 10 }}>
            <Field k="가입" v={when(a.created_at, true)} />
            <Field k="권한" v={a.role} />
            <Field k={a.group === 'udlms' ? '기관' : '학교'} v={a.school} />
            {a.last_login_at && <Field k="마지막 로그인" v={`${when(a.last_login_at, true)} (${ago(a.last_login_at)})`} />}
          </div>
        </div>

        {a.group === 'shared' && <>
          <div className="section-title">플랫폼별</div>
          <div className="card list">
            <div className="item">
              <div className="grow">
                <div className="title">우리동네 직업계고 <span className="tiny muted">계정 원본 · #{d.udj?.uid}</span></div>
                <div className="tiny muted">{ROLE_UDJ[d.udj?.role] || d.udj?.role} · 계정 생성 {when(d.udj?.created_at, true)}
                  {d.udj?.consent_at ? ` · 보호자 동의 ${when(d.udj.consent_at, true)}` : ''}
                  {d.udj?.suspended_until && a.status === 'suspended' ? ` · ${when(d.udj.suspended_until, true)}까지 정지` : ''}</div>
              </div>
            </div>
            <div className="item">
              <div className="grow">
                <div className="title">기록해</div>
                <div className="tiny muted">{d.diary ? `${ROLE_UDJ[d.diary.role] || d.diary.role}${d.diary.school ? ` · ${d.diary.school}` : ''} · 처음 들어옴 ${when(d.diary.created_at, true)} · 마지막 로그인 ${d.diary.last_login_at ? ago(d.diary.last_login_at) : '-'}` : '들어온 적 없음'}</div>
              </div>
            </div>
            <div className="item">
              <div className="grow">
                <div className="title">준비해</div>
                <div className="tiny muted">{d.readyhae ? `${d.readyhae.is_chief ? '총괄 ' : ''}${ROLE_READY[d.readyhae.role] || d.readyhae.role}${d.readyhae.school ? ` · ${d.readyhae.school}` : ''} · 처음 들어옴 ${when(d.readyhae.created_at, true)} · 마지막 로그인 ${d.readyhae.last_login_at ? ago(d.readyhae.last_login_at) : '-'}` : '들어온 적 없음'}</div>
              </div>
            </div>
          </div>
          <div className="tiny muted" style={{ marginTop: 8 }}>우리동네 직업계고는 로그인 시각을 따로 남기지 않아 기록해·준비해 로그인만 보입니다.</div>
        </>}

        {a.group === 'udlms' && <div className="card card-pad" style={{ marginTop: 12 }}>
          <div className="kvs">
            <Field k="로그인 아이디" v={d.login_id} />
            <Field k="역할" v={d.roles} />
            {d.withdrawn_at && <Field k="탈퇴" v={when(d.withdrawn_at, true)} />}
          </div>
        </div>}

        {a.group === 'gangsa' && <div className="card card-pad" style={{ marginTop: 12 }}>
          <div className="kvs">
            <Field k="구분" v={ROLE_GANGSA[d.role] || d.role} />
            {d.role === 'teacher' && <Field k="교사 인증" v={VERIFY[d.verify] || d.verify} />}
            <Field k="이메일 확인" v={d.email_verified ? '확인함' : '안 함'} />
          </div>
        </div>}

        <div className="tiny muted" style={{ marginTop: 12 }}>운영실은 목록을 읽기만 합니다. 정지·탈퇴 등은 각 플랫폼 관리 화면에서 하세요.</div>
      </div>
    </>
  )
}
