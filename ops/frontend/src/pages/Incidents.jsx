import { useState } from 'react'
import { ago, api, CATEGORY_NAME, Link, Status, toast, Top, useData, when } from '../lib.jsx'

function level(i) {
  if (i.closed_at) return 'ok'
  return i.category === 'down' || i.severity === 'critical' ? 'down' : 'warn'
}

export default function Incidents() {
  const { data, error } = useData('/incidents', { every: 30 })
  return (
    <>
      <Top title="장애 기록" sub="최근 14일 · 열림/복구" backTo="/" />
      <div className="page">
        {error && <div className="notice bad">{error}</div>}
        <div className="card list">
          {data && data.items.length === 0 && <div className="empty">14일 동안 장애가 없었습니다</div>}
          {data && data.items.map((i) => (
            <Link key={i.id} to={`/incidents/${i.id}`}>
              <Status level={level(i)} text={i.closed_at ? '복구' : '열림'} />
              <div className="grow">
                <div className="title ellipsis">{i.platform_name ? `[${i.platform_name}] ` : ''}{i.title}</div>
                <div className="tiny muted">{CATEGORY_NAME[i.category]} · {when(i.opened_at)}{i.closed_at ? ` → ${when(i.closed_at)}` : ` · ${ago(i.opened_at)}부터`}</div>
              </div>
              <span className="chev">›</span>
            </Link>
          ))}
        </div>
      </div>
    </>
  )
}

const SENT = { sent: '보냄', grouped: '묶어 보냄', failed: '실패', skipped: '건너뜀', queued: '대기' }

export function IncidentDetail({ id }) {
  const { data, error, reload } = useData(`/incidents/${id}`)
  const [busy, setBusy] = useState(false)
  if (error) return <><Top title="장애" backTo="/incidents" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!data) return <Top title="불러오는 중…" backTo="/incidents" />
  const i = data.incident
  const ack = async () => {
    setBusy(true)
    try { await api(`/incidents/${id}/ack`, { method: 'POST' }); toast('확인했다고 표시했습니다'); reload() } finally { setBusy(false) }
  }
  return (
    <>
      <Top title="장애" sub={i.platform_name || '서버'} backTo="/incidents" right={<Status level={level(i)} text={i.closed_at ? '복구' : '열림'} />} />
      <div className="page">
        <div className="card card-pad">
          <div style={{ fontWeight: 700, fontSize: 16 }}>{i.title}</div>
          <p className="small" style={{ margin: '8px 0 0' }}>{i.detail}</p>
          <dl className="kv" style={{ marginTop: 12 }}>
            <dt>종류</dt><dd>{CATEGORY_NAME[i.category]}</dd>
            <dt>시작</dt><dd>{when(i.opened_at)}</dd>
            <dt>{i.closed_at ? '복구' : '마지막 확인'}</dt><dd>{when(i.closed_at || i.last_seen)}</dd>
            <dt>확인한 사람</dt><dd>{i.acked_by ? `${i.acked_by} · ${when(i.acked_at)}` : '-'}</dd>
          </dl>
          {!i.closed_at && !i.acked_by && <button className="btn primary sm" style={{ marginTop: 12 }} disabled={busy} onClick={ack}>내가 보고 있어요</button>}
        </div>
        <div className="section-title">보낸 알림</div>
        <div className="card list">
          {data.sent.length === 0 && <div className="empty">보낸 알림이 없습니다(알림 설정이 꺼져 있었거나 아직 대기)</div>}
          {data.sent.map((s, k) => (
            <div key={k} className="item small">
              <span className="grow">{s.name || '-'} · {s.channel === 'sms' ? '문자' : '앱 알림'}</span>
              <span className="muted">{SENT[s.status] || s.status} {s.sent_at ? when(s.sent_at) : ''}</span>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
