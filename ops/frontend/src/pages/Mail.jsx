import { useEffect, useState } from 'react'
import { ago, api, Icon, Link, navigate, toast, Top, useData, useRoute, when } from '../lib.jsx'

const FILTERS = [['inbox', '받은편지함'], ['unread', '안 읽음'], ['starred', '별표'], ['spam', '스팸']]

function who(from) {
  const m = /^\s*"?([^"<]+?)"?\s*<([^>]+)>/.exec(from || '')
  return m ? m[1] : (from || '').replace(/[<>]/g, '')
}

export default function Mail() {
  const route = useRoute()
  const qs = new URLSearchParams(route.split('?')[1] || '')
  const box = qs.get('box') || ''
  const filter = qs.get('filter') || 'inbox'
  const [search, setSearch] = useState(qs.get('q') || '')
  const [q, setQ] = useState(qs.get('q') || '')
  const set = (k, v) => navigate(`/mail?${new URLSearchParams({ box, filter, q, [k]: v }).toString()}`, { replace: true })
  const { data: boxes, reload: reloadBoxes } = useData('/mail/boxes', { every: 60 })
  const { data, error, reload } = useData(`/mails?box=${encodeURIComponent(box)}&filter=${filter}&search=${encodeURIComponent(q)}`, { every: 60 })

  const readAll = async () => {
    await api('/mail/read-all', { method: 'POST', body: { box } })
    toast('모두 읽음으로 표시했습니다')
    reload(); reloadBoxes(); window.dispatchEvent(new Event('ops-refresh-badges'))
  }
  const totalUnread = boxes ? boxes.boxes.reduce((a, b) => a + (b.unread || 0), 0) : 0

  return (
    <>
      <Top title="받은 메일" sub="서버 메일함을 읽기만 합니다 · 답장은 웹메일에서"
        right={<a className="btn sm" href={boxes?.webmail || 'https://webmail.udjschool.ggm.kr'} target="_blank" rel="noreferrer">웹메일</a>} />
      <div className="page">
        <div className="chips">
          <button className={`chip ${!box ? 'on' : ''}`} onClick={() => set('box', '')}>전체{totalUnread ? <span className="n">{totalUnread}</span> : null}</button>
          {boxes && boxes.boxes.map((b) => (
            <button key={b.box} className={`chip ${box === b.box ? 'on' : ''}`} onClick={() => set('box', b.box)}>
              {b.box.replace('.ggm.kr', '')}{b.unread ? <span className="n">{b.unread}</span> : null}
            </button>
          ))}
        </div>
        <div className="chips">
          {FILTERS.map(([k, l]) => <button key={k} className={`chip ${filter === k ? 'on' : ''}`} onClick={() => set('filter', k)}>{l}</button>)}
          <button className="chip" onClick={readAll}>모두 읽음</button>
        </div>
        <form onSubmit={(e) => { e.preventDefault(); setQ(search); set('q', search) }} style={{ marginBottom: 10 }}>
          <input className="input" style={{ fontSize: 15, padding: '9px 12px' }} placeholder="보낸 사람·제목·내용 찾기" value={search} onChange={(e) => setSearch(e.target.value)} />
        </form>
        {error && <div className="notice bad">{error}</div>}
        <div className="card list">
          {data && data.items.length === 0 && <div className="empty">메일이 없습니다</div>}
          {data && data.items.map((m) => (
            <Link key={m.uid} to={`/mail/${m.uid}`}>
              {!m.read && !m.spam ? <span className="unread-dot" aria-label="안 읽음" /> : <span style={{ width: 8 }} />}
              <div className="grow">
                <div className="row">
                  <span className={`grow ellipsis ${m.read ? '' : 'title'}`}>{who(m.from_)}</span>
                  <span className="tiny muted">{ago(m.received)}</span>
                </div>
                <div className={`ellipsis small ${m.read ? 'muted' : ''}`} style={{ fontWeight: m.read ? 400 : 600 }}>
                  {m.starred ? '★ ' : ''}{m.subject}{m.attachments.length ? ' 📎' : ''}
                </div>
                <div className="tiny muted ellipsis">{m.box} · {(m.preview || '').replace(/\s+/g, ' ')}</div>
              </div>
            </Link>
          ))}
        </div>
      </div>
    </>
  )
}

export function MailDetail({ uid }) {
  const { data, error, setData } = useData(`/mails/${uid}`)
  useEffect(() => { if (data) window.dispatchEvent(new Event('ops-refresh-badges')) }, [data])
  if (error) return <><Top title="메일" backTo="/mail" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!data) return <Top title="불러오는 중…" backTo="/mail" />
  const m = data.mail
  const edit = async (body) => {
    await api(`/mails/${uid}`, { method: 'POST', body })
    setData({ mail: { ...m, ...body } })
    window.dispatchEvent(new Event('ops-refresh-badges'))
  }
  return (
    <>
      <Top title={m.box} backTo="/mail" right={
        <button className="btn sm" aria-label="별표" onClick={() => edit({ starred: m.starred ? 0 : 1 })}
          style={{ color: m.starred ? '#e3a008' : undefined }}><Icon name="star" width="16" height="16" fill={m.starred ? 'currentColor' : 'none'} /></button>
      } />
      <div className="page">
        <div className="card card-pad">
          <div style={{ fontWeight: 700, fontSize: 17 }}>{m.subject}</div>
          <dl className="kv small" style={{ marginTop: 10 }}>
            <dt>보낸 사람</dt><dd style={{ wordBreak: 'break-all' }}>{m.from_}</dd>
            <dt>받는 사람</dt><dd style={{ wordBreak: 'break-all' }}>{m.to_}</dd>
            <dt>받은 때</dt><dd>{when(m.received, true)}</dd>
            {m.spam ? <><dt>스팸</dt><dd>스팸 필터가 걸렀습니다</dd></> : null}
            {m.attachments.length > 0 && <><dt>첨부</dt><dd>{m.attachments.join(', ')} (웹메일에서 열기)</dd></>}
          </dl>
          <div className="btns" style={{ marginTop: 12 }}>
            <a className="btn sm primary" href="https://webmail.udjschool.ggm.kr" target="_blank" rel="noreferrer">웹메일에서 답장</a>
            <button className="btn sm" onClick={() => { edit({ read: 0 }); toast('안 읽음으로 표시했습니다'); navigate('/mail') }}>안 읽음으로</button>
          </div>
        </div>
        <div className="card card-pad" style={{ marginTop: 10 }}>
          <div className="mailbody">{m.body || '(본문 없음)'}</div>
        </div>
        <p className="tiny muted">본문은 글자만 보여 줍니다(그림·링크 버튼은 웹메일에서). 이 화면에서 읽음 표시를 해도 웹메일 쪽 읽음 상태는 바뀌지 않습니다.</p>
      </div>
    </>
  )
}
