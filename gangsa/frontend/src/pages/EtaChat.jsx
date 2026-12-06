// 에타 1:1 대화 — 같은 직군끼리 익명 대화. 화면이 열려 있고 탭이 보일 때만 5초마다 새 메시지를 확인한다.
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api.js'
import { Loading, closeModal, errToast, openModal, toast, useApp, useLoad } from '../ui.jsx'
import { ETA_NAME, EtaIntro, EtaStatus, EtaTabs, etaAgo, etaPre, useIntroOnce } from './Eta.jsx'

const POLL_MS = 5000
const DM_WHY = ['욕설·괴롭힘', '부적절한 요구', '광고·영업', '개인정보 요구', '기타']
const ell = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }

function RevealForm({ tid, me, onDone }) {
  const [mail, setMail] = useState(false)
  const [busy, setBusy] = useState(false)
  const info = me.role === 'teacher' ? '선생님 · ' + (me.teacher?.school || '') : '강사 · 프로필에 등록한 분야(최대 3개)'
  const go = async () => {
    setBusy(true)
    try { await api.post(`/api/eta/dm/${tid}/reveal`, { email: mail }); closeModal(); toast('내 정보를 공개했어요'); onDone && onDone() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <><h3>🙋 이 대화에 내 정보를 공개할까요?</h3><p className="small muted">이 대화 상대에게만 보여요. 공개하면 되돌릴 수 없어요.</p>
    <div className="rev"><b>{me.name}</b> <span className="small muted">{info}</span></div>
    <label className="row small" style={{ gap: 8, margin: '8px 0 14px', cursor: 'pointer' }}><input type="checkbox" checked={mail} onChange={(e) => setMail(e.target.checked)} style={{ accentColor: 'var(--pri)' }} /> 이메일({me.email})도 함께 공개</label>
    <div className="row"><button className="btn" onClick={closeModal}>취소</button><button className="btn pri" disabled={busy} onClick={go}>공개하기</button></div></>
}

function DmReportForm({ tid, onDone }) {
  const [why, setWhy] = useState(DM_WHY[0])
  const [blk, setBlk] = useState(true)
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try { await api.post(`/api/eta/dm/${tid}/report`, { why, block: blk }); closeModal(); toast('신고했어요. 운영진이 확인할게요'); onDone && onDone() } catch (e) { errToast(e) } finally { setBusy(false) }
  }
  return <><h3>대화 신고</h3><p className="small muted">운영진이 이 대화를 확인해요. 신고하면 상대를 함께 차단할 수 있어요.</p>
    <div className="checks" style={{ margin: '10px 0' }}>{DM_WHY.map((r) => <label key={r} className={'ck ' + (why === r ? 'on' : '')}><input type="radio" name="dm-rep" checked={why === r} onChange={() => setWhy(r)} /> {r}</label>)}</div>
    <label className="row small" style={{ gap: 8, marginBottom: 14, cursor: 'pointer' }}><input type="checkbox" checked={blk} onChange={(e) => setBlk(e.target.checked)} style={{ accentColor: 'var(--pri)' }} /> 상대도 차단하기</label>
    <div className="row"><button className="btn" onClick={closeModal}>취소</button><button className="btn red" disabled={busy} onClick={go}>신고하기</button></div></>
}

// 새로 받은 최근 메시지와 이미 받아 둔 이전 메시지를 합친다
function merge(prev, d) {
  if (!prev || prev.id !== d.id || !d.messages.length) return d
  const first = d.messages[0].id
  const older = prev.messages.filter((m) => m.id < first)
  return older.length ? { ...d, messages: [...older, ...d.messages], hasMore: prev.hasMore } : d
}

export default function EtaChat() {
  const { me, refreshMe } = useApp()
  const { tid } = useParams()
  const nav = useNavigate()
  const [em, , emErr] = useLoad('/api/eta/me')
  useIntroOnce(em)
  const [showBlk, setShowBlk] = useState(false)
  const [list, setList] = useState(null)
  const [listErr, setListErr] = useState(null)
  const [th, setTh] = useState(null)
  const [thErr, setThErr] = useState(null)
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const chatRef = useRef(null)
  const stick = useRef(true)
  const meRef = useRef(me); meRef.current = me
  const tidRef = useRef(tid); tidRef.current = tid

  const loadList = useCallback(async () => {
    try {
      const d = await api.get('/api/eta/dm' + (showBlk ? '?blocked=1' : ''))
      setList(d); setListErr(null)
      const key = meRef.current?.role === 'instructor' ? 'i-eta' : 't-eta'
      if ((d.unread || 0) !== (meRef.current?.badges?.[key] || 0)) refreshMe() // 왼쪽 메뉴 숫자 맞추기
    } catch (e) { setListErr(e) }
  }, [showBlk, refreshMe])
  const loadThread = useCallback(async () => {
    if (!tid) return
    try { const d = await api.get(`/api/eta/dm/${tid}`); if (tidRef.current === tid) { setTh((p) => merge(p, d)); setThErr(null) } } catch (e) { if (tidRef.current === tid) setThErr(e) }
  }, [tid])

  useEffect(() => { setTh(null); setThErr(null); setText(''); stick.current = true }, [tid])

  // 화면이 열려 있고 탭이 보일 때만 5초마다 확인, 탭이 가려지거나 화면을 떠나면 멈춤
  useEffect(() => {
    let timer = null, busy = false, alive = true
    const tick = async () => { if (busy || !alive) return; busy = true; try { await loadThread(); await loadList() } finally { busy = false } }
    const start = () => { if (!timer && document.visibilityState === 'visible') timer = setInterval(tick, POLL_MS) }
    const stop = () => { if (timer) { clearInterval(timer); timer = null } }
    const onVis = () => { if (document.visibilityState === 'visible') { tick(); start() } else stop() }
    tick(); start()
    document.addEventListener('visibilitychange', onVis)
    return () => { alive = false; stop(); document.removeEventListener('visibilitychange', onVis) }
  }, [loadList, loadThread])

  const nMsg = th?.messages?.length || 0
  const lastId = nMsg ? th.messages[nMsg - 1].id : 0
  useLayoutEffect(() => { const c = chatRef.current; if (c && stick.current) c.scrollTop = c.scrollHeight }, [lastId, th?.peerReveal, th?.myReveal])

  if (!em) return <Loading err={emErr} />
  const board = em.board, base = etaPre(board) + 'dm'
  const reloadAll = async () => { await loadThread(); await loadList() }

  const loadOlder = async () => {
    if (!th?.messages?.length) return
    stick.current = false
    const c = chatRef.current, h0 = c ? c.scrollHeight : 0
    try {
      const d = await api.get(`/api/eta/dm/${th.id}?before=${th.messages[0].id}`)
      setTh((p) => (p && p.id === th.id ? { ...p, messages: [...d.messages, ...p.messages], hasMore: d.hasMore } : p))
      requestAnimationFrame(() => { if (c) c.scrollTop = c.scrollHeight - h0 })
    } catch (e) { errToast(e) }
  }
  const send = async () => {
    const body = text.trim(); if (!body || !th || sending) return
    setSending(true)
    try { const r = await api.post(`/api/eta/dm/${th.id}/messages`, { body }); setText(''); stick.current = true; setTh((p) => (p && p.id === th.id ? { ...p, messages: [...p.messages, r.message] } : p)); loadList() } catch (e) { errToast(e) } finally { setSending(false) }
  }
  const block = async () => {
    const on = !th.iBlocked
    try { await api.post(`/api/eta/dm/${th.id}/block`, { on }); toast(on ? '차단했어요. 이 사람의 메시지가 더 이상 보이지 않아요' : '차단을 풀었어요'); reloadAll() } catch (e) { errToast(e) }
  }

  const head = <><EtaTabs board={board} act="dm" />
    <p className="small muted" style={{ margin: '0 0 12px' }}>{ETA_NAME[board]} 글·댓글 작성자와 익명으로 나눈 대화예요. 같은 직군끼리만 대화할 수 있고, 이름은 내가 「내 정보 공개」를 누를 때만 보여요. <a href="#" onClick={(e) => { e.preventDefault(); openModal(<EtaIntro board={board} rules={em.rules} />) }}>{ETA_NAME[board]}가 뭐예요?</a></p></>

  const items = list?.items || []
  const listHtml = !list ? <div className="empty small" style={{ border: 0 }}>{listErr ? listErr.message : '불러오는 중이에요…'}</div>
    : <>{items.length ? items.map((t) => <div key={t.id} className={'dm-item ' + (String(t.id) === String(tid) ? 'on' : '')} onClick={() => nav(`${base}/${t.id}`)}><span className="eta-av">{t.peerRevealed ? '🙂' : '🎭'}</span>
      <div style={{ flex: 1, minWidth: 0 }}><div className="row between" style={{ flexWrap: 'nowrap', gap: 6 }}><b className="small" style={ell}>{t.peer}{t.iBlocked ? ' · 차단함' : ''}</b><span className="tiny muted nw">{etaAgo(t.last?.at)}</span></div>
        <div className="tiny muted" style={ell}>📄 {t.context || '게시판 글'}</div><div className="small" style={ell}>{t.last ? (t.last.mine ? '나: ' : '') + t.last.body : ''}</div></div>
      {t.unread > 0 && !t.iBlocked && <span className="dm-dot">{t.unread}</span>}</div>)
      : <div className="empty small" style={{ border: 0 }}>아직 대화가 없어요.<br />게시판 글·댓글의 「✉️ 1:1 대화」로 시작해요.</div>}
      {list.blockedCount > 0 && <div style={{ padding: '10px 12px' }}><button className="eta-x" onClick={() => setShowBlk((v) => !v)}>{showBlk ? '차단한 대화 숨기기' : `차단한 대화 ${list.blockedCount}개 보기`}</button></div>}</>

  let pane
  if (!tid) pane = <div className="empty" style={{ margin: 'auto', border: 0 }}>왼쪽에서 대화를 고르세요.<br /><span className="tiny">게시판 글·댓글의 「✉️ 1:1 대화」로 새 대화를 시작할 수 있어요.</span></div>
  else if (!th) pane = <><div className="dm-head"><a href="#" className="small" onClick={(e) => { e.preventDefault(); nav(base) }}>← 대화 목록</a></div>
    <div className="dm-chat"><div className="empty small" style={{ border: 0 }}>{thErr ? (thErr.status === 404 ? '대화를 찾을 수 없어요' : thErr.message) : '불러오는 중이에요…'}</div></div></>
  else {
    const rv = (r, mine) => r ? <div className="dm-reveal">🙋 {mine ? '내가' : '상대가'} 정보를 공개했어요 — <b>{String(r.name || '').slice(0, 20)}</b> {String(r.info || '').slice(0, 80)}{r.email ? ` · ${String(r.email).slice(0, 60)}` : ''}</div> : null
    pane = <>
      <div className="dm-head"><div className="row between" style={{ gap: 8 }}><div style={{ minWidth: 0 }}><a href="#" className="small dm-back" onClick={(e) => { e.preventDefault(); nav(base) }}>← 목록</a> <b>{th.peer}</b>{th.peerReveal?.info && <> <span className="tiny muted">{String(th.peerReveal.info).slice(0, 60)}</span></>}<div className="tiny muted" style={ell}>📄 {th.context || '게시판 글'}</div></div>
        <div className="row" style={{ gap: 6 }}>{th.myReveal ? <span className="badge ok">내 정보 공개함</span> : <button className="btn sm" onClick={() => openModal(<RevealForm tid={th.id} me={me} onDone={reloadAll} />)}>🙋 내 정보 공개</button>}
          <button className="btn sm" onClick={block}>{th.iBlocked ? '차단 해제' : '🚫 차단'}</button>
          <button className="btn sm red" onClick={() => (th.reported ? toast('이미 신고한 대화예요') : openModal(<DmReportForm tid={th.id} onDone={reloadAll} />))}>{th.reported ? '신고함' : '🚨 신고'}</button></div></div></div>
      <div className="dm-chat" ref={chatRef} onScroll={(e) => { const c = e.currentTarget; stick.current = c.scrollHeight - c.scrollTop - c.clientHeight < 60 }}>
        {th.hasMore && <div style={{ alignSelf: 'center' }}><button className="eta-x" onClick={loadOlder}>이전 메시지 더 보기</button></div>}
        <div className="dm-reveal">🔒 익명 대화예요. 서로 「내 정보 공개」를 누르기 전에는 이름이 보이지 않아요. {em.rules}</div>
        {th.messages.map((m) => <React.Fragment key={m.id}><div className={'dm-msg ' + (m.mine ? 'me' : '')}>{m.body}</div><div className={'dm-time ' + (m.mine ? 'me' : '')}>{etaAgo(m.at)}</div></React.Fragment>)}
        {rv(th.peerReveal, false)}{rv(th.myReveal, true)}
        {th.closed && <div className="dm-reveal">상대방이 탈퇴했거나 지금은 대화할 수 없는 상태예요.</div>}
        {th.blockedMe && <div className="dm-reveal">상대방이 더 이상 대화를 받지 않아요.</div>}
        {th.iBlocked && <div className="dm-reveal">내가 차단한 상대예요. 차단을 풀어야 메시지를 보낼 수 있어요.</div>}
      </div>
      <div className="dm-input"><textarea className="in" maxLength={1000} disabled={!th.canSend} placeholder="메시지 입력 (연락처는 「내 정보 공개」로)" value={text} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() } }} />
        <button className="btn pri" disabled={!th.canSend || sending} onClick={send}>보내기</button></div></>
  }
  return <>{head}<EtaStatus em={em} />
    <div className={'dm-wrap ' + (tid ? 'has-t' : '')}><div className="dm-list">{listHtml}</div><div className="dm-pane">{pane}</div></div></>
}
