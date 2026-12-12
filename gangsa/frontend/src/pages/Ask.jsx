import React, { useState } from 'react'
import { api } from '../api.js'
import { Chk, Field, Loading, toast, useApp, useBusy, useLoad } from '../ui.jsx'

export default function AskView() {
  const { refreshMe } = useApp()
  const [d, reload, err] = useLoad('/api/inquiries')
  const [f, setF] = useState({ type: '개선사항', title: '', body: '' })
  const [busy, run] = useBusy()
  React.useEffect(() => { if (d) refreshMe() }, [d]) // eslint-disable-line
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>관리자에게 건의하기</h1></div>
    <div className="banner info small">플랫폼을 쓰면서 불편했던 점, 바랐던 기능, 궁금한 점을 남겨주세요. 총괄관리자가 확인하고 이 화면에서 답변드려요(답변이 오면 메일로도 알려드려요).</div>
    <div className="card"><div className="f"><span>유형 <em>*</em></span><div className="checks">{d.types.map((t) => <Chk key={t} type="radio" name="ask-type" on={f.type === t} onChange={() => setF({ ...f, type: t })}>{t}</Chk>)}</div></div>
      <Field label="제목" req><input className="in" maxLength={80} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
      <Field label="내용" req><textarea className="in" placeholder="어떤 화면에서, 무엇이 불편했는지 구체적으로 적어주시면 빠르게 반영할 수 있어요" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
      <button className="btn pri" disabled={busy} onClick={() => run(async () => { await api.post('/api/inquiries', f); setF({ type: '개선사항', title: '', body: '' }); toast('보냈어요. 답변이 오면 이 메뉴에 표시돼요'); reload() })}>보내기</button></div>
    <h3 style={{ marginTop: 24 }}>내가 보낸 글 {d.items.length}건</h3>
    {d.items.length ? d.items.map((q) => <div key={q.id} className="card" style={{ marginBottom: 10 }}><div className="row between"><div><span className={'badge ' + (q.type === '멤버십 신청' ? 'pro' : 'blue')}>{q.type}</span> <b>{q.title}</b> {q.new && <span className="badge no">새 답변</span>}</div>{q.status === '답변완료' ? <span className="badge ok">답변 완료</span> : q.status === '검토중' ? <span className="badge wait">검토 중</span> : <span className="badge">접수</span>}</div><div className="tiny muted">{q.date}</div><p className="small" style={{ whiteSpace: 'pre-wrap' }}>{q.body}</p>
      {q.reply && <div className="rev" style={{ background: 'var(--priL)', borderColor: '#bfdccf', margin: 0 }}><b className="small" style={{ color: 'var(--pri)' }}>관리자 답변</b><p className="small" style={{ whiteSpace: 'pre-wrap', margin: '4px 0 0' }}>{q.reply}</p></div>}</div>)
      : <div className="empty small">아직 보낸 글이 없어요</div>}</>
}
