// 강사에타 · 교사에타 — 익명 커뮤니티(전국 / 우리지역). 1:1 대화는 EtaChat.jsx, 관리자 신고함은 EtaAdmin.jsx.
// 화면·문구는 프로토타입을 따르고, 데이터·권한은 모두 서버(/api/eta/*) 결과를 따른다(브라우저 저장 안 씀).
import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, qs } from '../api.js'
import { Loading, Pager, closeModal, errToast, openModal, toast, useApp, useLoad } from '../ui.jsx'

export const ETA_NAME = { inst: '강사에타', teach: '교사에타' }
export const ETA_WHO = { inst: '강사', teach: '선생님' }
export const etaPre = (board) => (board === 'inst' ? '/i/' : '/t/')
const rgLabel = (c) => (!c || c === 'nat' ? '전국' : String(c))
const POST_WHY = ['욕설·비하', '개인정보 노출', '특정인 비방', '광고·도배', '기타']

export function etaAgo(at) {
  const t = Date.parse(at); if (!t) return ''
  const s = (Date.now() - t) / 1000
  if (s < 60) return '방금'; if (s < 3600) return Math.floor(s / 60) + '분 전'; if (s < 86400) return Math.floor(s / 3600) + '시간 전'; if (s < 86400 * 7) return Math.floor(s / 86400) + '일 전'
  const d = new Date(t); return `${d.getMonth() + 1}/${d.getDate()}`
}
const Badge = ({ b }) => (b ? <span className="eta-cert">{String(b).slice(0, 20)}</span> : null)

/* ---------- 에타 설명 ---------- */
export function EtaIntro({ board, rules }) {
  const n = ETA_NAME[board], w = ETA_WHO[board]
  return <>
    <h2 style={{ marginBottom: 6 }}>💬 {n}가 뭐예요?</h2>
    <p>에브리타임은 대학생들이 쓰는 익명 커뮤니티 앱이에요. <b>{n}</b>는 그것처럼 <b>같은 지역·전국의 {w}님들이 이름 없이</b> 정보를 나누고 소통하는 강사잇다 안의 공간이에요.</p>
    <div className="eta-intro-g">
      <div><b>🌏 전국 {n}</b><p className="small muted" style={{ margin: '4px 0 0' }}>전국 {w}님 누구나 함께 보는 게시판이에요.</p></div>
      <div><b>📍 우리지역 {n}</b><p className="small muted" style={{ margin: '4px 0 0' }}>{board === 'inst' ? <><b>주 활동 지역</b>(시·도 한 곳) 게시판이에요. 다른 지역은 둘러보기로 읽을 수 있어요.</> : <><b>근무 학교 소재지</b> 기준으로 자동 지정돼요. 다른 지역은 둘러보기로 읽을 수 있어요.</>}</p></div>
      <div><b>✉️ 1:1 대화</b><p className="small muted" style={{ margin: '4px 0 0' }}>글·댓글 작성자에게 익명으로 대화를 걸 수 있어요. 이름은 원할 때만 공개해요.</p></div>
    </div>
    <ul className="rule-list small">
      <li>모든 글은 <b>익명이 기본</b>이고, 원하면 닉네임을 쓸 수 있어요.</li>
      <li><b>강사에타와 교사에타는 따로</b> 운영돼요. 1:1 대화도 <b>같은 직군끼리만</b>(강사는 강사끼리, 선생님은 선생님끼리) 나눌 수 있어요.</li>
      {rules && <li>{rules}</li>}
    </ul>
    <button className="btn pri" style={{ marginTop: 8 }} onClick={closeModal}>시작하기</button>
  </>
}
// 처음 들어왔을 때 한 번 안내(브라우저에 저장하지 않으므로 페이지를 새로 열 때마다 한 번)
const INTRO_SEEN = new Set()
export function useIntroOnce(em) {
  useEffect(() => {
    if (!em || INTRO_SEEN.has(em.board)) return
    INTRO_SEEN.add(em.board)
    const t = setTimeout(() => openModal(<EtaIntro board={em.board} rules={em.rules} />), 60)
    return () => clearTimeout(t)
  }, [em?.board]) // eslint-disable-line
}

/* ---------- 머리 · 탭 · 안내 ---------- */
export function EtaTabs({ board, act }) {
  const { me } = useApp()
  const n = ETA_NAME[board], pre = etaPre(board), u = me?.badges?.[pre === '/i/' ? 'i-eta' : 't-eta'] || 0
  const nav = useNavigate()
  const t = [['eta', '🌏', <>전국<span className="tn"> {n}</span></>], ['leta', '📍', <>우리지역<span className="tn"> {n}</span></>], ['dm', '✉️', '1:1 대화']]
  return <><div className="eta-ptitle">💬 {n} <span>(커뮤니티)</span></div>
    <div className="eta-ptabs">{t.map(([k, ic, l]) => <button key={k} className={act === k ? 'on' : ''} onClick={() => nav(pre + k)}>{ic} {l}{k === 'dm' && <i className="tcnt">{u || ''}</i>}</button>)}</div></>
}
function EtaHero({ em }) {
  const b = em.board
  return <div className="eta-hero"><div style={{ minWidth: 0 }}><div className="eta-logo">{b === 'inst' ? '강사' : '교사'}<b>에타</b></div>
    <p>{b === 'inst' ? '강사님들끼리만 보는 익명 게시판이에요. 수업 노하우, 궁금한 점, 고민을 이름 없이 편하게 나눠요.' : '선생님들끼리만 보는 익명 게시판이에요. 진로·취업 업무, 강사 섭외 정보, 고민을 이름 없이 편하게 나눠요.'}</p></div>
    <div className="eta-hero-btns"><button onClick={() => openModal(<EtaIntro board={b} rules={em.rules} />)}>{em.name}가 뭐예요?</button></div></div>
}
export function EtaStatus({ em }) {
  if (!em || em.canWrite) return null
  if (em.board === 'teach') return <div className="banner wait small">교사 인증을 마치면 교사에타에 글을 쓸 수 있어요. 지금은 읽기만 돼요.</div>
  return <div className="banner info small">지금은 <b>읽기만</b> 할 수 있어요.</div>
}

/* ---------- 강사 주 활동 지역 ---------- */
const RG_GUIDE = <div className="field-tip small">📍 <b>우리지역은 프로필의 '주 활동 지역'이 기준이에요.</b> GPS 현재 위치나 사는 곳이 아니에요. 강사님은 매일 다른 학교를 오가서 현재 위치는 계속 바뀌고, 사는 곳은 일감 정보와 상관이 없기 때문이에요. <b>시·도 한 곳</b>만 고를 수 있어요. 지역은 <b>하루에 한 번</b>만 바꿀 수 있고, 다른 지역 게시판은 둘러보기(읽기 전용)로 볼 수 있어요.</div>
function RegionPick({ em, regions, onDone }) {
  const lock = em.regionLockedUntil || ''
  const [c, setC] = useState(em.myRegion || '')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    if (!c) { toast('주 활동 지역을 골라주세요'); return }
    if (c === em.myRegion) { closeModal(); return }
    setBusy(true)
    try { await api.put('/api/eta/region', { region: c }); closeModal(); toast(`주 활동 지역을 ${c}(으)로 정했어요`); onDone && onDone() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <><h2>주 활동 지역 설정</h2>{RG_GUIDE}
    {lock && <div className="banner wait small">지역은 하루에 한 번만 바꿀 수 있어요. <b>{lock}</b>부터 다시 바꿀 수 있어요.</div>}
    <label className="f"><span>주 활동 지역 (시·도)</span><select className="in" style={{ maxWidth: 240 }} disabled={!!lock} value={c} onChange={(e) => setC(e.target.value)}><option value="">시·도 고르기</option>{regions.map((r) => <option key={r}>{r}</option>)}</select></label>
    {!lock && <><p className="tiny muted">저장하면 내일부터 다시 바꿀 수 있어요.</p><button className="btn pri" disabled={busy} onClick={save}>저장</button></>}</>
}

/* ---------- 게시판 화면 ---------- */
const MEM = { tab: 'all', q: '' } // 목록 ↔ 글 사이를 오가도 탭·검색어 유지(메모리만)
export default function EtaBoard({ scope }) {
  const { id } = useParams()
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const { regions } = useApp()
  const [em, reloadMe, emErr] = useLoad('/api/eta/me')
  useIntroOnce(em)
  if (!em) return <Loading err={emErr} />
  const board = em.board, pre = etaPre(board)
  const base = pre + (scope === 'rg' ? 'leta' : 'eta')
  const browseRg = scope === 'rg' ? (sp.get('rg') || '') : ''
  const rg = scope === 'rg' ? (browseRg && browseRg !== em.myRegion ? browseRg : em.myRegion) : 'nat'
  const search = browseRg && browseRg !== em.myRegion ? '?rg=' + encodeURIComponent(browseRg) : ''
  const pickRegion = () => openModal(<RegionPick em={em} regions={regions} onDone={() => { reloadMe(); nav(base) }} />)
  const head = <><EtaTabs board={board} act={scope === 'rg' ? 'leta' : 'eta'} /><EtaHero em={em} /></>
  if (scope === 'rg' && !rg) {
    return <>{head}{board === 'inst'
      ? <div className="card" style={{ textAlign: 'center', padding: '26px 18px' }}><h3>주 활동 지역을 먼저 정해주세요</h3>{RG_GUIDE}<button className="btn pri" onClick={pickRegion}>주 활동 지역 정하기</button></div>
      : <div className="empty">학교 소재지 정보가 없어요. 내 정보에서 학교 지역을 확인해주세요.</div>}</>
  }
  if (id) {
    return <>{head}<EtaStatus em={em} />
      <div style={{ marginBottom: 10 }}><Link className="small" to={base + search}>← {scope === 'rg' ? rgLabel(rg) + ' ' : '전국 '}{em.name} 목록</Link></div>
      <EtaDetail key={id} id={id} em={em} listUrl={base + search} /></>
  }
  const browsing = scope === 'rg' && rg !== em.myRegion
  const rgBar = scope !== 'rg' ? null : <>
    <div className="eta-rgbar"><b className="small">📍 우리지역</b>
      {em.myRegion && <button className={'eta-rgchip ' + (rg === em.myRegion ? 'on' : '')} onClick={() => nav(base)}>{rgLabel(em.myRegion)}</button>}
      <select className="in" value={browsing ? rg : ''} onChange={(e) => { if (e.target.value) nav(base + '?rg=' + encodeURIComponent(e.target.value)) }}>
        <option value="">다른 지역 둘러보기</option>{regions.filter((c) => c !== em.myRegion).map((c) => <option key={c} value={c}>{rgLabel(c)}</option>)}</select>
      {board === 'inst' ? <button className="btn sm" onClick={pickRegion}>지역 설정</button> : <span className="tiny muted">근무 학교 소재지 기준 · 자동 지정</span>}</div>
    {browsing && <div className="banner info small">👀 <b>{rgLabel(rg)}</b> 게시판을 둘러보는 중이에요. 내 지역이 아니라서 <b>읽기만</b> 할 수 있어요. <Link to={base}>내 지역으로 돌아가기</Link></div>}</>
  return <>{head}<EtaStatus em={em} />{rgBar}
    <EtaList key={scope + ':' + rg} em={em} scope={scope} rg={rg} browsing={browsing} openPost={(pid) => nav(`${base}/${pid}${search}`)} />
    <p className="tiny muted" style={{ marginTop: 12 }}>{em.rules} 특정 학교·선생님·강사를 알아볼 수 있는 비방은 운영진이 숨길 수 있어요.</p></>
}

function EtaList({ em, scope, rg, browsing, openPost }) {
  const nav = useNavigate()
  const cats = em.cats || []
  const [tab, setTabS] = useState(['all', 'hot', 'mine', ...cats.map((c) => c[0])].includes(MEM.tab) ? MEM.tab : 'all')
  const [qIn, setQIn] = useState(MEM.q)
  const [q, setQ] = useState(MEM.q.trim())
  const [page, setPage] = useState(1)
  const setTab = (k) => { MEM.tab = k; setTabS(k); setPage(1) }
  useEffect(() => { MEM.q = qIn; const t = setTimeout(() => { setQ(qIn.trim()); setPage(1) }, 300); return () => clearTimeout(t) }, [qIn])
  const url = '/api/eta/posts' + qs({ scope, region: scope === 'rg' ? rg : '', tab, q, page })
  const [d, , err] = useLoad(url)
  const catOf = (k) => cats.find((c) => c[0] === k) || cats[0] || [k, k, '']
  const canW = d ? d.canWrite && !d.browsing : false
  const write = () => openModal(<EtaWrite em={em} rg={scope === 'rg' ? rg : 'nat'} defCat={cats.some((c) => c[0] === tab) ? tab : (cats[0] || [])[0]}
    onDone={(pid) => { setTab('all'); openPost(pid) }} />)
  const tools = <div className="eta-tools"><input className="in" placeholder="제목·내용 검색" value={qIn} onChange={(e) => setQIn(e.target.value)} />{canW && !browsing && <button className="btn pri" onClick={write}>✏️ 글쓰기</button>}</div>
  if (!d) return <>{tools}{err ? <div className="empty small">{err.message}</div> : <div className="empty small">게시판을 불러오는 중이에요…</div>}</>
  const c = d.counts || {}
  const tabs = [['all', '전체', c.all], ['hot', '🔥 인기글', c.hot], ...cats.map((x) => [x[0], x[2] + ' ' + x[1], c[x[0]]]), ['mine', '내가 쓴 글', c.mine]]
  const hotN = em.limits?.hot ?? 5
  const strip = tab === 'all' && !q && d.hot?.length ? <div className="eta-hot"><div className="eta-hot-h">🔥 지금 인기글 <span className="tiny muted" style={{ fontWeight: 500 }}>공감 {hotN}개 이상</span></div>
    {d.hot.slice(0, 3).map((p) => <div key={p.id} className="eta-hot-row" onClick={() => openPost(p.id)}><span className="eta-catpill">{catOf(p.cat)[1]}</span><b>{p.title}</b><span className="eta-meta"><span className="lk">♥ {p.likes}</span><span className="cm">💬 {p.comments}</span></span></div>)}</div> : null
  const row = (p) => {
    // '내가 쓴 글'은 전국·모든 지역 글을 함께 주므로 글이 있는 게시판을 표시하고 그곳으로 연다
    const go = () => { if (tab === 'mine') nav(`${etaPre(em.board)}${p.region === 'nat' ? 'eta' : 'leta'}/${p.id}${p.region !== 'nat' && p.region !== em.myRegion ? '?rg=' + encodeURIComponent(p.region) : ''}`); else openPost(p.id) }
    if (p.blind) return <div key={p.id} className="eta-row" onClick={go}><div className="eta-blind">🚫 신고가 쌓여 블라인드된 글이에요</div></div>
    const k = catOf(p.cat)
    return <div key={p.id} className="eta-row" onClick={go}><div className="eta-row-top"><span className="eta-catpill">{k[2]} {k[1]}</span>{tab === 'mine' && <span className="eta-rgtag">{p.region === 'nat' ? '🌏 전국' : '📍 ' + rgLabel(p.region)}</span>}{p.hot && <span className="eta-hotpill">🔥 인기</span>}</div>
      <b className="eta-title">{p.title}</b><p className="eta-snip">{p.snippet}</p>
      <div className="eta-meta"><span>{p.author || '익명'}</span><Badge b={p.badge} /><span>{etaAgo(p.at)}</span><span className="lk">♥ {p.likes}</span><span className="cm">💬 {p.comments}</span></div></div>
  }
  return <>{tools}
    <div className="eta-tabs">{tabs.map(([k, l, n]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}<i>{n ?? 0}</i></button>)}</div>{strip}
    {d.items.length ? <div className="eta-list">{d.items.map(row)}</div> : <div className="empty small">{q ? '검색 결과가 없어요' : tab === 'mine' ? '아직 쓴 글이 없어요' : '아직 글이 없어요. 첫 글을 남겨보세요!'}</div>}
    <Pager page={page} pages={Math.ceil((d.total || 0) / 20)} go={setPage} /></>
}

/* ---------- 글쓰기 ---------- */
function EtaWrite({ em, rg, defCat, onDone }) {
  const [f, setF] = useState({ cat: defCat || 'free', title: '', body: '', anon: true, nick: '', showBadge: true })
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }))
  const submit = async () => {
    if (f.title.trim().length < 2) { toast('제목을 2자 이상 적어주세요'); return }
    if (f.body.trim().length < 5) { toast('내용을 5자 이상 적어주세요'); return }
    if (!f.anon && (f.nick.trim().length < 2 || f.nick.trim().length > 12)) { toast('닉네임은 2~12자로 적어주세요'); return }
    setBusy(true)
    try {
      const r = await api.post('/api/eta/posts', { scope: rg === 'nat' ? 'nat' : 'rg', region: rg === 'nat' ? '' : rg, cat: f.cat, title: f.title.trim(), body: f.body.trim(), anon: f.anon, nick: f.anon ? '' : f.nick.trim(), showBadge: !!em.badge && f.showBadge })
      closeModal(); toast(r.masked ? '글을 올렸어요 · 욕설·비하 표현은 ●로 가렸어요' : '글을 올렸어요'); onDone && onDone(r.id)
    } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <><h2>{rgLabel(rg)} {em.name} 글쓰기</h2><p className="small muted" style={{ marginTop: 0 }}>{em.board === 'inst' ? '선생님 화면에는 보이지 않는 강사 전용 게시판이에요.' : '강사 화면에는 보이지 않는 선생님 전용 게시판이에요.'}</p>
    <label className="f"><span>게시판 <em>*</em></span><div className="checks">{(em.cats || []).map((c) => <label key={c[0]} className={'ck ' + (f.cat === c[0] ? 'on' : '')}><input type="radio" name="eta-cat" checked={f.cat === c[0]} onChange={() => set('cat', c[0])} /> {c[2]} {c[1]}</label>)}</div></label>
    <label className="f"><span>제목 <em>*</em></span><input className="in" maxLength={60} value={f.title} onChange={(e) => set('title', e.target.value)} /></label>
    <label className="f"><span>내용 <em>*</em></span><textarea className="in" maxLength={2000} style={{ minHeight: 170 }} placeholder="자유롭게 적어주세요." value={f.body} onChange={(e) => set('body', e.target.value)} /><div className="help">⚠️ {em.rules}</div></label>
    <div className="f"><span style={{ display: 'block', fontWeight: 700, fontSize: 13.5, marginBottom: 6 }}>이름 표시</span>
      <div className="checks"><label className={'ck ' + (f.anon ? 'on' : '')}><input type="radio" name="eta-anon" checked={f.anon} onChange={() => set('anon', true)} /> 🎭 익명 (기본)</label><label className={'ck ' + (!f.anon ? 'on' : '')}><input type="radio" name="eta-anon" checked={!f.anon} onChange={() => set('anon', false)} /> 🙂 닉네임</label></div>
      {!f.anon && <input className="in" maxLength={12} autoFocus placeholder="닉네임 2~12자 (실명은 피해주세요)" value={f.nick} onChange={(e) => set('nick', e.target.value)} style={{ marginTop: 8, maxWidth: 280 }} />}</div>
    {em.badge && <label className="row small" style={{ gap: 8, marginBottom: 14, cursor: 'pointer' }}><input type="checkbox" checked={f.showBadge} onChange={(e) => set('showBadge', e.target.checked)} style={{ accentColor: 'var(--pri)' }} /> <span><span className="eta-cert">{em.badge}</span> 표시 <span className="tiny muted">(익명이어도 이것만 보여요)</span></span></label>}
    <button className="btn pri" disabled={busy} onClick={submit}>올리기</button></>
}

/* ---------- 신고 ---------- */
function ReportForm({ kind, id, blindN, onDone }) {
  const [why, setWhy] = useState(POST_WHY[0])
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try { await api.post('/api/eta/reports', { kind, id, why }); closeModal(); toast('신고했어요. 운영진이 확인할게요'); onDone && onDone() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <><h3>{kind === 'post' ? '글' : '댓글'} 신고</h3><p className="small muted">신고가 {blindN}건 쌓이면 바로 블라인드되고, 운영진이 확인해요. 신고한 사람은 공개되지 않아요.</p>
    <div className="checks" style={{ margin: '10px 0 14px' }}>{POST_WHY.map((r) => <label key={r} className={'ck ' + (why === r ? 'on' : '')}><input type="radio" name="eta-rep" checked={why === r} onChange={() => setWhy(r)} /> {r}</label>)}</div>
    <div className="row"><button className="btn" onClick={closeModal}>취소</button><button className="btn red" disabled={busy} onClick={go}>신고하기</button></div></>
}

/* ---------- 1:1 대화 시작 ---------- */
function DmStart({ em, post, commentId, onDone }) {
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const send = async () => {
    if (body.trim().length < 2) { toast('메시지를 2자 이상 적어주세요'); return }
    setBusy(true)
    try { const r = await api.post('/api/eta/dm', { postId: post.id, commentId: commentId || undefined, body: body.trim() }); closeModal(); toast('메시지를 보냈어요'); onDone && onDone(r.threadId) } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  const w = ETA_WHO[em.board]
  return <><h2>✉️ 익명 1:1 대화 시작</h2>
    <div className="banner info small">상대에게는 <b>'익명 {w}'</b>로만 보여요. 이름·프로필은 대화창에서 <b>「내 정보 공개」</b>를 누를 때만 보여요.</div>
    <p className="small"><span className="muted">받는 사람</span> <b>익명 {w}</b> · <span className="muted">{commentId ? '댓글을 단 글' : '글'}</span> “{post.title}”</p>
    <textarea className="in" maxLength={1000} placeholder="첫 메시지를 적어주세요" value={body} onChange={(e) => setBody(e.target.value)} /><div className="help">{em.rules}</div>
    <button className="btn pri" style={{ marginTop: 10 }} disabled={busy} onClick={send}>보내기</button></>
}

/* ---------- 글 상세 ---------- */
function EtaDetail({ id, em, listUrl }) {
  const nav = useNavigate()
  const [show, setShow] = useState(false)
  const [d, reload, err] = useLoad(`/api/eta/posts/${id}` + (show ? '?show=1' : ''))
  const [cOpen, setCOpen] = useState({}) // 블라인드 댓글 '보기'로 받은 원문
  const [cbody, setCbody] = useState('')
  const [cbadge, setCbadge] = useState(true)
  const [busy, setBusy] = useState(false)
  const blindN = em.limits?.blind ?? 3
  const hotN = em.limits?.hot ?? 5
  if (err && err.status === 404) return <div className="empty">글을 찾을 수 없어요. 글쓴이가 지웠거나 운영진이 숨긴 글일 수 있어요.<br /><Link to={listUrl}>목록으로 돌아가기</Link></div>
  if (!d) return <Loading err={err} />
  const p = d
  const cat = (em.cats || []).find((c) => c[0] === p.cat) || ['', p.cat, '']
  if (p.blind && !show) return <div className="eta-post"><div className="eta-blind">🚫 신고가 {p.reports}건 쌓여 블라인드된 글이에요. 운영진이 확인하고 있어요. <button className="eta-x" onClick={() => setShow(true)}>그래도 보기</button></div></div>
  const dmGo = (commentId) => openModal(<DmStart em={em} post={p} commentId={commentId} onDone={(tid) => nav(`${etaPre(em.board)}dm/${tid}`)} />)
  const dmBtn = (cid) => <button className="eta-dmbtn" onClick={(e) => { e.stopPropagation(); dmGo(cid) }}>✉️ 1:1 대화</button>
  const report = (kind, xid) => openModal(<ReportForm kind={kind} id={xid} blindN={blindN} onDone={reload} />)
  const like = async () => { try { await api.post(`/api/eta/posts/${p.id}/like`); reload() } catch (e) { errToast(e) } }
  const delPost = () => openModal(<><h3>내 글을 삭제할까요?</h3><p className="small muted">삭제하면 되돌릴 수 없어요. 다른 분들이 단 댓글도 함께 안 보이게 돼요.</p>
    <div className="row"><button className="btn" onClick={closeModal}>취소</button><button className="btn red" onClick={async () => { closeModal(); try { await api.del(`/api/eta/posts/${p.id}`); toast('글을 삭제했어요'); nav(listUrl) } catch (e) { errToast(e) } }}>삭제</button></div></>)
  const delCmt = async (cid) => { try { await api.del(`/api/eta/comments/${cid}`); toast('댓글을 삭제했어요'); reload() } catch (e) { errToast(e) } }
  const openCmt = async (cid) => { try { const r = await api.get(`/api/eta/comments/${cid}/body`); setCOpen((o) => ({ ...o, [cid]: r.body })) } catch (e) { errToast(e) } }
  const addCmt = async () => {
    if (cbody.trim().length < 2) { toast('댓글을 2자 이상 적어주세요'); return }
    setBusy(true)
    try { const r = await api.post(`/api/eta/posts/${p.id}/comments`, { body: cbody.trim(), showBadge: !!em.badge && cbadge }); setCbody(''); toast(r.masked ? '댓글을 남겼어요 · 욕설·비하 표현은 ●로 가렸어요' : '댓글을 남겼어요'); reload() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  const cmts = p.comments || []
  const cm = cmts.map((x) => {
    if (x.blind && !(x.id in cOpen)) return <div key={x.id} className="eta-cmt"><div className="eta-blind">🚫 신고가 쌓여 블라인드된 댓글이에요 <button className="eta-x" onClick={() => openCmt(x.id)}>보기</button></div></div>
    const anonOp = x.author === '익명(글쓴이)'
    return <div key={x.id} className="eta-cmt"><div className="eta-cmt-h"><b className={x.isOp ? 'op' : ''}>{x.author}</b>{x.isOp && !anonOp && <> <span className="eta-catpill">글쓴이</span></>}<Badge b={x.badge} /><span>{etaAgo(x.at)}</span>{x.canDm && dmBtn(x.id)}
      {x.mine ? <button className="eta-x" onClick={() => delCmt(x.id)}>삭제</button> : <button className="eta-x" onClick={() => (x.myReported ? toast('이미 신고했어요. 운영진이 확인할게요') : report('comment', x.id))}>{x.myReported ? '신고함' : '신고'}</button>}</div>
      <p>{x.blind ? cOpen[x.id] : x.body}</p></div>
  })
  const notMine = p.region !== 'nat' && p.region !== em.myRegion
  return <>
    <div className="eta-post"><div className="eta-row-top"><span className="eta-catpill">{cat[2]} {cat[1]}</span><span className="eta-rgtag">{p.region === 'nat' ? '🌏 전국' : '📍 ' + rgLabel(p.region)}</span>{p.likes >= hotN && <span className="eta-hotpill">🔥 인기글</span>}</div>
      <div className="eta-who" style={{ marginTop: 8 }}><span className="eta-av">{p.author && p.author !== '익명' ? '🙂' : '🎭'}</span><div style={{ minWidth: 0 }}><b>{p.author || '익명'}</b> <Badge b={p.badge} /> {p.canDm && dmBtn('')}<div className="tiny muted">{etaAgo(p.at)}</div></div></div>
      <h2>{p.title}</h2><div className="eta-body">{p.body}</div>
      <div className="eta-acts"><button className={'eta-like ' + (p.liked ? 'on' : '')} disabled={!p.canLike} title={p.mine ? '내 글에는 공감할 수 없어요' : !p.canWrite ? '내 지역 게시판에서만 공감할 수 있어요' : ''} onClick={like}>♥ 공감 {p.likes}</button><span className="small muted">💬 댓글 {cmts.length}</span><div style={{ flex: 1 }} />
        {p.mine ? <button className="btn sm red" onClick={delPost}>내 글 삭제</button> : <button className="btn sm" onClick={() => (p.myReported ? toast('이미 신고했어요. 운영진이 확인할게요') : report('post', p.id))}>{p.myReported ? '🚨 신고함' : '🚨 신고'}</button>}</div></div>
    <h3 style={{ margin: '18px 0 6px' }}>댓글 {cmts.length}</h3><div className="eta-cmts">{cm.length ? cm : <div className="empty small">첫 댓글을 남겨보세요</div>}</div>
    <div className="eta-cform">{p.canWrite
      ? <><textarea className="in" maxLength={500} placeholder="댓글을 남겨주세요 (익명으로 올라가요)" value={cbody} onChange={(e) => setCbody(e.target.value)} />
        <div className="row between" style={{ marginTop: 8, gap: 8 }}><div className="row small" style={{ gap: 10 }}>{em.badge && <label className="row" style={{ gap: 5, cursor: 'pointer' }}><input type="checkbox" checked={cbadge} onChange={(e) => setCbadge(e.target.checked)} style={{ accentColor: 'var(--pri)' }} /> {em.badge} 표시</label>}<span className="tiny muted">연락처·학생 실명은 쓰지 말아주세요</span></div>
          <button className="btn pri sm" disabled={busy} onClick={addCmt}>댓글 등록</button></div></>
      : notMine ? <span className="small muted">👀 내 지역({em.myRegion || '미설정'}) 글이 아니라서 둘러보기만 할 수 있어요. 작성자와 이야기하고 싶으면 「1:1 대화」를 이용하세요.</span>
        : <span className="small muted">지금은 댓글을 쓸 수 없어요.</span>}</div></>
}
