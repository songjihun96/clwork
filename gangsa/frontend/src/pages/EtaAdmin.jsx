// 관리자: 에타 신고함 — 신고된 글·댓글(숨기기 / 문제없음·블라인드 해제)과 1:1 대화 신고(대화 보기·처리 완료)
import React, { useState } from 'react'
import { api, qs } from '../api.js'
import { Loading, Pager, errToast, toast, useApp, useLoad } from '../ui.jsx'
import { ETA_NAME, etaAgo } from './Eta.jsx'

const BLIND_N = 3

function ItemCard({ x, reload }) {
  const { refreshMe } = useApp()
  const [busy, setBusy] = useState(false)
  const act = async (path, body, msg) => {
    setBusy(true)
    try { await api.post(`/api/admin/eta/${x.kind}/${x.id}/${path}`, body); toast(msg); reload(); refreshMe() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <div className="card" style={{ marginBottom: 10 }}>
    <div className="row between"><div><span className={'badge ' + (x.board === 'teach' ? 'ok' : 'pro')}>{ETA_NAME[x.board]}</span> <span className="badge">{x.kind === 'post' ? '글' : '댓글'}</span> {x.hidden ? <span className="badge no">숨김</span> : x.blind ? <span className="badge no">블라인드</span> : x.cleared ? <span className="badge ok">블라인드 해제됨</span> : null} <b className="small">{x.postTitle}</b></div>
      <span className="small">신고 <b>{x.reports}</b>건</span></div>
    <p className="small" style={{ whiteSpace: 'pre-wrap', margin: '8px 0' }}>{String(x.body || '').slice(0, 300)}</p>
    <div className="tiny muted">사유: {(x.why || []).join(', ') || '-'} · {etaAgo(x.at)}</div>
    <div className="row" style={{ marginTop: 8, gap: 6 }}>
      {x.hidden ? <button className="btn sm" disabled={busy} onClick={() => act('hide', { hidden: false }, '숨김을 풀었어요')}>숨김 풀기</button>
        : <button className="btn sm red" disabled={busy} onClick={() => act('hide', { hidden: true }, '숨겼어요')}>숨기기</button>}
      {x.reports > 0 && (x.cleared ? <button className="btn sm" disabled={busy} onClick={() => act('clear', { cleared: false }, '블라인드 해제를 취소했어요')}>블라인드 해제 취소</button>
        : <button className="btn sm" disabled={busy} onClick={() => act('clear', { cleared: true }, '블라인드를 풀었어요')}>문제없음 · 블라인드 해제</button>)}
    </div></div>
}

function DmCard({ r, reload }) {
  const { refreshMe } = useApp()
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(false)
  const [memo, setMemo] = useState(r.memo || '')
  const [busy, setBusy] = useState(false)
  const view = async () => {
    if (open) { setOpen(false); return }
    try { setD(await api.get(`/api/admin/eta/dm-reports/${r.id}`)); setOpen(true) } catch (e) { errToast(e) }
  }
  const done = async () => {
    setBusy(true)
    try { await api.post(`/api/admin/eta/dm-reports/${r.id}/done`, { memo: memo.trim() }); toast('처리 완료로 바꿨어요'); reload(); refreshMe() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <div className="card" style={{ marginBottom: 10 }}>
    <div className="row between"><div><span className={'badge ' + (r.board === 'teach' ? 'ok' : 'pro')}>{ETA_NAME[r.board]}</span> {r.status === 'done' ? <span className="badge ok">처리 완료</span> : <span className="badge wait">확인 전</span>} <b className="small">사유: {r.why || '-'}</b></div><span className="tiny muted">{etaAgo(r.at)}</span></div>
    <div style={{ marginTop: 6 }}><button className="eta-x" onClick={view}>{open ? '대화 접기' : `대화 ${r.messageCount}개 보기 (신고 확인용)`}</button> <span className="tiny muted">· 열어 볼 때마다 열람 기록이 남아요</span></div>
    {open && d && <div style={{ marginTop: 6 }}>{d.truncated && <div className="tiny muted">신고된 대화의 최근 20개만 보여요</div>}
      {d.messages.length ? d.messages.map((m, k) => <div key={k} className="small" style={{ marginTop: 6 }}><b>{m.from}</b>: <span style={{ whiteSpace: 'pre-wrap' }}>{m.body}</span> <span className="tiny muted">{etaAgo(m.at)}</span></div>) : <div className="tiny muted">남은 메시지가 없어요</div>}</div>}
    {r.status === 'done'
      ? (r.memo ? <div className="tiny muted" style={{ marginTop: 8 }}>처리 메모: {r.memo}</div> : null)
      : <div className="row" style={{ marginTop: 8, alignItems: 'flex-start', flexWrap: 'nowrap' }}><textarea className="in" style={{ minHeight: 44 }} maxLength={300} placeholder="처리 메모 (선택, 300자까지)" value={memo} onChange={(e) => setMemo(e.target.value)} /><button className="btn sm pri" disabled={busy} onClick={done}>처리 완료</button></div>}
  </div>
}

export default function AEta() {
  const [st, setSt] = useState('open')
  const [page, setPage] = useState(1)
  const [d, reload, err] = useLoad('/api/admin/eta/reports' + qs({ status: st, page }))
  const head = <div className="page-title"><div><h1>에타 신고함</h1><div className="small muted">강사에타·교사에타에서 신고된 글·댓글과 1:1 대화예요. 신고 {BLIND_N}건이면 자동으로 블라인드돼요.</div></div></div>
  const tabs = <div className="tabs">{[['open', '처리 안 된 것'], ['all', '전체']].map(([k, l]) => <button key={k} className={st === k ? 'on' : ''} onClick={() => { setSt(k); setPage(1) }}>{l}</button>)}</div>
  if (!d) return <>{head}{tabs}<Loading err={err} /></>
  return <>{head}{tabs}
    <h3>게시판 신고 {d.total}건</h3>{d.items.length ? d.items.map((x) => <ItemCard key={x.kind + x.id} x={x} reload={reload} />) : <div className="empty small">신고된 글·댓글이 없어요</div>}
    <Pager page={page} pages={Math.ceil((d.total || 0) / 50)} go={setPage} />
    <h3 style={{ marginTop: 22 }}>1:1 대화 신고 {d.dms.length}건</h3>{d.dms.length ? d.dms.map((r) => <DmCard key={r.id} r={r} reload={reload} />) : <div className="empty small">신고된 대화가 없어요</div>}</>
}
