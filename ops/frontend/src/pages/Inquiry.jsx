import { useState } from 'react'
import { ago, api, Icon, toast, Top, useData, when } from '../lib.jsx'

// 운영실에서 문의 처리(2026-11-30). 각 플랫폼의 관리자 답변·상태 변경을 그대로 부른다.
const STATUS_TONE = { new: 'warn', answered: 'ok', closed: 'unknown' }
const ACTION = {
  reply_mail: '메일로 답변', reply_memo: '처리 메모(메일 없음)', status_closed: '처리 완료', status_answered: '답변 완료로 표시',
  status_new: '다시 접수로',
}

function digits(p) { return (p || '').replace(/[^\d]/g, '') }

export default function Inquiry({ pid, id }) {
  const { data, error, setData } = useData(`/inquiries/${pid}/${id}`)
  const [reply, setReply] = useState('')
  const [busy, setBusy] = useState(false)
  if (error) return <><Top title="문의" backTo="/tasks" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!data) return <Top title="불러오는 중…" backTo="/tasks" />
  const q = data.inquiry
  const hasMail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(q.reply_email || '')
  const phone = q.phone || ''

  const run = async (fn, msg) => {
    setBusy(true)
    try {
      const d = await fn()
      setData(d)
      toast(msg)
      window.dispatchEvent(new Event('ops-refresh-badges'))
      return d
    } catch (e) { toast(e.message) } finally { setBusy(false) }
  }
  const send = async () => {
    if (!reply.trim()) { toast('답변을 적어 주세요'); return }
    if (!confirm(hasMail ? `${q.reply_email} 로 답변 메일을 보낼까요?` : '메일 주소가 없어 메일은 나가지 않고 처리 메모로만 남습니다. 남길까요?')) return
    const d = await run(() => api(`/inquiries/${pid}/${id}/reply`, { method: 'POST', body: { reply: reply.trim() } }),
      hasMail ? '답변 메일을 보냈습니다' : '처리 메모를 남겼습니다')
    if (d) setReply('')
  }
  const setStatus = (st, msg) => run(() => api(`/inquiries/${pid}/${id}/status`, { method: 'POST', body: { status: st } }), msg)
  const smsBody = encodeURIComponent(`[${data.platform_name}] 안녕하세요, 보내 주신 문의 관련 연락드립니다. `)

  return (
    <>
      <Top title={q.title || '문의'} sub={`${data.platform_name} · ${q.category_label || ''}`} backTo="/tasks"
        right={<span className={`status ${STATUS_TONE[q.status] || 'unknown'}`}>{q.status_label}</span>} />
      <div className="page">
        <div className="card card-pad">
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <b>{q.name || '(이름 없음)'}</b>
            <span className="tiny muted">{[q.role_label, q.school_name].filter(Boolean).join(' · ')}</span>
            <span className="tiny muted" style={{ marginLeft: 'auto' }}>{when(q.created_at)}</span>
          </div>
          <div className="mailbody" style={{ marginTop: 10 }}>{q.body}</div>
        </div>

        <div className="section-title">연락처</div>
        <div className="card list">
          {phone && <div className="item">
            <div className="grow"><div className="title">{phone}</div><div className="tiny muted">전화</div></div>
            <a className="btn sm" href={`tel:${digits(phone)}`}>전화</a>
            <a className="btn sm" href={`sms:${digits(phone)}?body=${smsBody}`}>문자</a>
          </div>}
          {q.reply_email && <div className="item">
            <div className="grow"><div className="title ellipsis">{q.reply_email}</div><div className="tiny muted">답변 받을 메일</div></div>
          </div>}
          {!phone && !q.reply_email && <div className="empty">남긴 연락처가 없습니다</div>}
        </div>

        {q.reply && <>
          <div className="section-title">보낸 답변 <span className="muted tiny" style={{ fontWeight: 400 }}>{q.replied_at ? when(q.replied_at) : ''}</span></div>
          <div className="card card-pad"><div className="mailbody small">{q.reply}</div>
            {q.reply_mail_status && <div className="tiny muted" style={{ marginTop: 6 }}>메일 {q.reply_mail_status === 'sent' ? '보냄' : q.reply_mail_status === 'failed' ? '실패' : q.reply_mail_status === 'skipped' ? '안 보냄(주소 없음)' : q.reply_mail_status}</div>}
          </div>
        </>}

        <div className="section-title">{q.reply ? '다시 답변' : '답변'}</div>
        <textarea className="input" rows={6} value={reply} onChange={(e) => setReply(e.target.value)} maxLength={5000}
          placeholder={hasMail ? `${q.reply_email} 로 보낼 답변` : '전화·문자로 처리했다면 메모를 남기세요(메일은 나가지 않음)'} aria-label="답변" />
        <div className="tiny muted" style={{ margin: '4px 0 10px' }}>
          {hasMail ? (q.mail_ready === false ? '이 플랫폼 메일 발송 설정이 꺼져 있어 메일이 실패할 수 있습니다.' : '보내면 상태가 답변 완료로 바뀌고 남은 일에서 빠집니다.')
            : '메일 주소가 없는 문의입니다. 연락한 뒤 메모를 남기면 답변 완료가 됩니다.'}
        </div>
        <button className="btn primary block" disabled={busy || !reply.trim()} onClick={send}>{hasMail ? '답변 메일 보내기' : '처리 메모 남기기'}</button>

        <div className="btns" style={{ marginTop: 10 }}>
          {q.status !== 'closed' && <button className="btn" disabled={busy} onClick={() => setStatus('closed', '처리 완료로 바꿨습니다')}>답변 없이 처리 완료</button>}
          {q.status !== 'new' && <button className="btn" disabled={busy} onClick={() => setStatus('new', '다시 접수로 돌렸습니다')}>다시 접수로</button>}
          {data.admin_link && <a className="btn" href={data.admin_link} target="_blank" rel="noreferrer"><Icon name="ext" width="15" height="15" />관리 화면</a>}
        </div>

        {data.log.length > 0 && <>
          <div className="section-title">운영실 처리 기록</div>
          <div className="card list">{data.log.map((l, i) => (
            <div key={i} className="item"><div className="grow"><div className="small">{l.by_name} · {ACTION[l.action] || l.action}</div>
              {l.text && <div className="tiny muted ellipsis">{l.text}</div>}</div><span className="tiny muted">{ago(l.at)}</span></div>
          ))}</div>
        </>}
      </div>
    </>
  )
}
