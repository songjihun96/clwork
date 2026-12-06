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
