import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api } from './api.js'

export const Ctx = createContext(null)
export const useApp = () => useContext(Ctx)

export const TRACKS = { mid: '중학교', voc: '직업계고' }
export const TRACK_IC = { mid: '🏫', voc: '🏭' }
export const BANDS = [[9, 10, '매우 만족'], [7, 8, '만족'], [5, 6, '보통'], [3, 4, '불만족'], [1, 2, '매우 불만족']]
export const label10 = (s) => (BANDS.find((b) => s >= b[0] && s <= b[1]) || BANDS[4])[2]
export const won = (n) => Number(n || 0).toLocaleString('ko-KR') + '원'
export const perMonth = (pl) => Math.round(pl.total / pl.m / 100) * 100
const WD = ['일', '월', '화', '수', '목', '금', '토']
export const dlabel = (s) => { const d = new Date(s + 'T00:00:00'); return `${d.getMonth() + 1}/${d.getDate()}(${WD[d.getDay()]})` }
export const pad2 = (n) => String(n).padStart(2, '0')
export const ymd = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
export const todayL = () => ymd(new Date())
export const fsize = (b) => b >= 1048576 ? (b / 1048576).toFixed(1) + 'MB' : Math.max(1, Math.round(b / 1024)) + 'KB'
export const ytOk = (u) => /^https?:\/\/(www\.|m\.)?(youtube\.com|youtu\.be)\//i.test(u || '')

/* ---------- 토스트 ---------- */
let pushToast = () => {}
export const toast = (m) => pushToast(m)
export function Toasts() {
  const [list, setList] = useState([])
  useEffect(() => {
    pushToast = (m) => {
      const id = Math.random()
      setList((l) => [...l, { id, m }])
      setTimeout(() => setList((l) => l.filter((x) => x.id !== id)), 3000)
    }
  }, [])
  return <div id="toast">{list.map((x) => <div key={x.id}>{x.m}</div>)}</div>
}
export const errToast = (e) => toast(e?.message || '문제가 생겼어요')

/* ---------- 모달 ---------- */
let setModalFn = () => {}
export const openModal = (node) => setModalFn(node)
export const closeModal = () => setModalFn(null)
export function ModalHost() {
  const [node, setNode] = useState(null)
  useEffect(() => { setModalFn = setNode }, [])
  useEffect(() => {
    const k = (e) => { if (e.key === 'Escape') setNode(null) }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [])
  if (!node) return null
  return (
    <div className="modal" onMouseDown={(e) => { if (e.target === e.currentTarget) setNode(null) }}>
      <div className="modal-box" role="dialog" aria-modal="true">
        <button className="modal-x" onClick={() => setNode(null)} aria-label="닫기">×</button>
        {node}
      </div>
    </div>
  )
}

/* ---------- 데이터 불러오기 ---------- */
export function useLoad(url, deps = []) {
  const [data, setData] = useState(null)
  const [err, setErr] = useState(null)
  const seq = useRef(0)
  const load = useCallback(async () => {
    if (!url) return
    const n = ++seq.current
    try { const d = await api.get(url); if (n === seq.current) { setData(d); setErr(null) } } catch (e) { if (n === seq.current) setErr(e) }
  }, [url])
  useEffect(() => { load() }, [load, ...deps])
  return [data, load, err, setData]
}

export function Loading({ err }) {
  if (err) return <div className="empty">{err.message}</div>
  return <div className="empty small muted">불러오는 중…</div>
}

/* ---------- 선 아이콘 (24×24, 선 굵기 1.8, 글자색을 따라감) ---------- */
const ICONS = {
  home: <><path d="M3 10.5 12 3l9 7.5" /><path d="M5 9.5V21h14V9.5" /><path d="M10 21v-6h4v6" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  video: <><rect x="3" y="6" width="13" height="12" rx="2" /><path d="m16 10 5-3v10l-5-3z" /></>,
  clipboard: <><rect x="5" y="4" width="14" height="17" rx="2" /><path d="M9 3h6v3H9z" /><path d="M9 11h6M9 15h4" /></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 10h18M8 3v4M16 3v4" /></>,
  star: <path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3l-5.6 2.9 1.1-6.2L3 9.6l6.2-.9z" />,
  message: <><path d="M4 5h16v11H9l-5 4z" /><path d="M8 9.5h8M8 12.5h5" /></>,
  chat: <><path d="M3 5h12v8H8l-4 3z" /><path d="M9 16v1h7l4 3V9h-3" /></>,
  help: <><path d="M4 5h16v11H9l-5 4z" /><path d="M10 9a2 2 0 1 1 2.5 1.9c-.4.1-.5.4-.5.8v.3M12 14.2v.1" /></>,
  flag: <><path d="M5 21V4" /><path d="M5 4h12l-2 4 2 4H5" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21c1-4 4.5-6 8-6s7 2 8 6" /></>,
  chart: <><path d="M4 20h16" /><path d="M7 16v-5M12 16V6M17 16v-8" /></>,
  award: <><circle cx="12" cy="9" r="6" /><path d="m8.5 13.5-1.5 7.5 5-3 5 3-1.5-7.5" /></>,
  megaphone: <><path d="M3 10v4h3l8 5V5l-8 5z" /><path d="M18 9a4 4 0 0 1 0 6" /></>,
  send: <><path d="M21 3 3 10.5l7 3 3 7.5z" /><path d="m10 13.5 4.5-4.5" /></>,
  newspaper: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M7 8h10M7 12h4M7 16h4M14 12h3v4h-3z" /></>,
  gem: <><path d="M6 4h12l3 5-9 11L3 9z" /><path d="M3 9h18" /><path d="m9 9 3 11 3-11" /></>,
  folder: <path d="M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z" />,
  trophy: <><path d="M8 4h8v5a4 4 0 0 1-8 0z" /><path d="M8 6H5v1a3 3 0 0 0 3 3M16 6h3v1a3 3 0 0 1-3 3M12 13v4M8 21h8M10 17h4v4h-4z" /></>,
  school: <><path d="M2 21h20M4 21V11h16v10" /><path d="M12 3 4 8.5h16z" /><path d="M10 21v-5h4v5" /></>,
  factory: <><path d="M3 21V11l5 3v-3l5 3V5h5v16z" /><path d="M2 21h20M7 18h2M12 18h2" /></>,
  mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6" /></>,
  graduation: <><path d="M2 9l10-5 10 5-10 5z" /><path d="M6 11v5c3 2.5 9 2.5 12 0v-5M22 9v6" /></>,
  coin: <><circle cx="12" cy="12" r="9" /><path d="M15 9.5c-.5-1-1.6-1.5-3-1.5-1.7 0-3 .9-3 2s1.3 1.7 3 2 3 .9 3 2-1.3 2-3 2c-1.4 0-2.5-.5-3-1.5M12 6.5V8M12 16v1.5" /></>,
  inbox: <><path d="M3 13l3-8h12l3 8v6H3z" /><path d="M3 13h5l1 2h6l1-2h5" /></>,
  bell: <><path d="M6 16v-5a6 6 0 0 1 12 0v5l2 2H4z" /><path d="M10 21h4" /></>,
  pulse: <path d="M3 12h4l2-5 4 10 2-5h6" />,
  settings: <><path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12" /><circle cx="16" cy="6" r="2" /><circle cx="10" cy="12" r="2" /><circle cx="18" cy="18" r="2" /></>,
  shield: <><path d="M12 3 4 6v6c0 4.5 3.4 8 8 9 4.6-1 8-4.5 8-9V6z" /><path d="m9 12 2 2 4-4" /></>,
}
// 학교급 선 아이콘 이름 (TRACK_IC 이모지는 다른 화면이 그대로 씀)
export const TRACK_ICON = { mid: 'school', voc: 'factory' }
export function Icon({ name, size = 18, className = '' }) {
  const p = ICONS[name]
  if (!p) return null
  return <svg className={('ic ' + className).trim()} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{p}</svg>
}

/* ---------- 작은 부품 ---------- */
const SILHOUETTE = 'data:image/svg+xml;utf8,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"><rect width="120" height="120" fill="#e9e7e0"/><circle cx="60" cy="50" r="22" fill="#bdb9ad"/><path d="M20 120c4-26 22-38 40-38s36 12 40 38z" fill="#bdb9ad"/></svg>')
const COLORS = ['#146b54', '#2f5bd0', '#c8463d', '#8a5cd0', '#d9822b', '#0e7c86', '#5d6675']
export function Avatar({ p, size = 48, letter }) {
  const st = { width: size, height: size }
  if (p?.photo) return <img className="av" src={p.photo} width={size} height={size} style={st} alt="" />
  if (letter) {
    const c = COLORS[(p?.name || '?').charCodeAt(0) % COLORS.length]
    return <span className="av" style={{ ...st, background: c, fontSize: size * 0.38 }}>{(p?.name || '?').slice(0, 1)}</span>
  }
  return <img className="av" src={SILHOUETTE} width={size} height={size} style={st} alt="사진 미등록" title="프로필 사진 미등록" />
}
export const Pro = ({ on }) => on ? <span className="badge pro">PRO</span> : null
export const TrBadge = ({ tr }) => <span className={`tr-badge ${tr}`}>{TRACK_IC[tr]} {TRACKS[tr]}</span>
export function Stars({ n }) {
  return <span className="sc10"><span className="stars">★</span> <b>{Number.isInteger(n) ? n : Number(n).toFixed(1)}</b><span className="muted small">/10</span></span>
}
export function CertMark({ fields, field, myTrack }) {
  // fields: [{id,name,tr}] — 서버가 이미 학교급으로 걸러서 준다
  if (!fields || !fields.length) return null
  const one = field != null && field !== '' ? fields.find((f) => String(f.id) === String(field)) : (fields.length === 1 ? fields[0] : null)
  const trs = [...new Set(fields.map((f) => f.tr))]
  const tl = one ? TRACKS[one.tr] : (trs.length === 1 ? TRACKS[trs[0]] : '')
  return <span className="cert-mark" title={`강사잇다에 가입한 ${tl ? tl + ' ' : ''}선생님들의 10분 시강 심사를 통과한 강사`}>✔ {tl ? tl + ' ' : ''}인증강사{one ? ' · ' + one.name : ` · ${fields.length}개 분야`}</span>
}
/* ---------- 학생상담인증마크(반딧불·가로등·등대, 2026-12-06) ----------
   mark(API 약속 lightMark·mark): {name:'반딧불'|'가로등'|'등대', level:1|2|3} | null. 새 색 없이 기존 badge 를 쓴다.
   track: 'voc'(직업계고·관리자·강사 본인) | 'mid'(중학교) — 중학교 문구에는 출근해·기록해 이름을 넣지 않는다. */
export const MARKS = [[1, '반딧불', 30, '✨', 'wait'], [2, '가로등', 60, '💡', 'blue'], [3, '등대', 100, '🗼', 'ok']]
const markOf = (mk) => MARKS.find((m) => m[0] === Number(mk.level)) || MARKS.find((m) => m[1] === mk.name)
const markTitle = (m, track) => track === 'mid'
  ? `직업계고 학생 고민 답변이 ${m[2]}회 이상 채택된 강사 — 학생상담인증마크`
  : `출근해에서 학생 고민 답변이 ${m[2]}회 이상 채택된 강사 — 학생상담인증마크`
export function MarkBadge({ mark, track = 'voc' }) {
  const m = mark && markOf(mark)
  if (!m) return null
  return <span className={'badge ' + m[4]} title={markTitle(m, track)}>{m[3]} {mark.name || m[1]}</span>
}
export function MarkHelpBody({ track = 'voc' }) {
  const mid = track === 'mid'
  return <><h2>학생상담인증마크란?</h2>
    <p className="small">{mid
      ? '강사잇다 강사님은 학생 고민 게시판에서 직업계고 학생들의 진로·현장실습 고민에 답하는 활동도 해요. 학생이 "이 답변이 도움이 됐어요"라고 고른 수(채택 수)로 마크를 받아요.'
      : '강사잇다 강사님은 출근해에서 직업계고 3학년~졸업 후 1년 학생들의 현장실습·취업 고민에 답해요. 학생이 "이 답변이 도움이 됐어요"라고 고른 수(채택 수)로 마크를 받아요. 기록해 고민 답변은 준비 중이에요.'}</p>
    <ul className="small" style={{ paddingLeft: 18 }}>{MARKS.map((m) => <li key={m[0]}><span className={'badge ' + m[4]}>{m[3]} {m[1]}</span> — 채택 {m[2]}회 이상</li>)}</ul>
    {mid ? <p className="tiny muted">같은 학생에게 받은 채택은 3회까지만 세요. 학생들의 고민을 직접 듣고 답해 본 강사인지 볼 때 참고하세요. 10분 시강으로 받는 '중학교 인증강사'와는 따로예요.</p>
      : <><p className="tiny muted">같은 학생에게 받은 채택은 3회까지만 세고, 담당 선생님이 추천한 답변도 1회로 세요. 강사 답변에는 학생 이름·학교·회사가 보이지 않아요.</p>
        <p className="tiny muted" style={{ marginBottom: 0 }}>현장실습 학생의 고민을 많이 들어 본 강사인지 볼 때 참고하세요. 10분 시강으로 받는 '직업계고 인증강사'와는 따로예요.</p></>}</>
}
export function MarkQ({ track = 'voc' }) {
  return <button type="button" className="btn sm" style={{ padding: '1px 7px', fontSize: 11.5 }} aria-label="마크 설명 보기"
    onClick={(e) => { e.stopPropagation(); openModal(<MarkHelpBody track={track} />) }}>?</button>
}
export const Empty = ({ children, small }) => <div className={'empty' + (small ? ' small' : '')}>{children}</div>
export function Chk({ on, onChange, children, type = 'checkbox', name, disabled, cls = '' }) {
  return <label className={`ck ${on ? 'on' : ''} ${disabled ? 'dis' : ''} ${cls}`}><input type={type} name={name} checked={!!on} disabled={disabled} onChange={(e) => onChange && onChange(e.target.checked)} /> {children}</label>
}
export function Field({ label, req, children, help, cls = '', id }) {
  return <label id={id} className={'f ' + cls}><span>{label} {req && <em>*</em>}</span>{children}{help && <div className="help">{help}</div>}</label>
}
export function copyText(s) {
  try { navigator.clipboard.writeText(s).then(() => toast('복사했어요')).catch(() => toast('복사가 안 되면 글을 길게 눌러 선택해주세요')) } catch (e) { toast('복사가 안 되면 글을 길게 눌러 선택해주세요') }
}
export function Pager({ page, pages, go }) {
  if (pages <= 1) return null
  return <div className="pager"><button className="btn sm" disabled={page <= 1} onClick={() => go(page - 1)}>‹ 이전</button>
    {Array.from({ length: pages }, (_, k) => <button key={k} className={'pg ' + (k + 1 === page ? 'on' : '')} onClick={() => go(k + 1)}>{k + 1}</button>)}
    <button className="btn sm" disabled={page >= pages} onClick={() => go(page + 1)}>다음 ›</button></div>
}
export function useBusy() {
  const [busy, setBusy] = useState(false)
  const run = useCallback(async (fn) => { if (busy) return; setBusy(true); try { return await fn() } catch (e) { errToast(e) } finally { setBusy(false) } }, [busy])
  return [busy, run]
}
export const progBadge = (s) => <span className={'badge ' + ({ '접수': 'wait', '검토중': 'blue', '확정': 'ok', '완료': '' }[s] || '')}>{s}</span>
export const CERT_ST = { screening: ['영상 확인 중', 'wait'], reviewing: ['선생님 추천 중', 'blue'], ready: ['추천 완료 · 결과 대기', 'pro'], certified: ['인증 완료', 'ok'], held: ['보류', 'no'], returned: ['영상 다시 요청', 'no'] }
export const CertBadge = ({ s }) => <span className={'badge ' + CERT_ST[s][1]}>{CERT_ST[s][0]}</span>
export const pbar = (n, t) => <div className="row" style={{ marginTop: 10, gap: 8, flexWrap: 'nowrap' }}><div className="pbar" style={{ flex: 1 }}><i style={{ width: Math.min(100, n / t * 100) + '%' }} /></div><span className="tiny muted nw">{n}/{t}명 추천</span></div>
