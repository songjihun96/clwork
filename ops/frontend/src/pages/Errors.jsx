import { useState } from 'react'
import { ago, api, BarChart, Link, n, navigate, Status, toast, Top, useData, useRoute, when } from '../lib.jsx'

const TABS = [['open', '열림'], ['resolved', '해결'], ['muted', '무시'], ['all', '전체']]
const PLATS = [['', '전체'], ['udj', 'UDJ'], ['diary', '기록해'], ['readyhae', '준비해'], ['udlms', 'udlms'], ['gangsa', '강사잇다'],
]

export default function Errors() {
  const route = useRoute()
  const qs = new URLSearchParams(route.split('?')[1] || '')
  const status = qs.get('status') || 'open'
  const platform = qs.get('platform') || ''
  const set = (k, v) => {
    const p = new URLSearchParams({ status, platform, [k]: v })
    navigate(`/errors?${p.toString()}`, { replace: true })
  }
  const { data, error } = useData(`/errors?status=${status}&platform=${platform}`, { every: 60 })
  const s5 = data ? Object.entries(data.s5xx_24h || {}).filter(([, v]) => v) : []

  return (
    <>
      <Top title="오류" sub="서버 기록(Traceback·[ERROR])을 종류별로 묶었습니다" />
      <div className="page">
        <div className="chips">{TABS.map(([k, l]) => <button key={k} className={`chip ${status === k ? 'on' : ''}`} onClick={() => set('status', k)}>{l}</button>)}</div>
        <div className="chips">{PLATS.map(([k, l]) => <button key={k} className={`chip ${platform === k ? 'on' : ''}`} onClick={() => set('platform', k)}>{l}</button>)}</div>
        {s5.length > 0 && <div className="notice warn small" style={{ marginBottom: 10 }}>
          지난 24시간 500 응답: {s5.map(([p, v]) => `${p} ${v}건`).join(' · ')}
        </div>}
        {error && <div className="notice bad">{error}</div>}
        <div className="card list">
          {data && data.items.length === 0 && <div className="empty">{status === 'open' ? '열린 오류가 없습니다' : '없습니다'}</div>}
          {data && data.items.map((e) => (
            <Link key={e.sig} to={`/errors/${e.sig}`}>
              <div className="grow">
                <div className="tiny muted">{e.platform_name}{e.unit ? ` · ${e.unit}` : ''}</div>
                <div className="title ellipsis">{e.title}</div>
                <div className="tiny muted ellipsis">
                  24시간 {n(e.n24)}번 · 모두 {n(e.count)}번 · 마지막 {ago(e.last_at)}{e.where_ ? ` · ${e.where_}` : ''}
                </div>
              </div>
              <span className="chev">›</span>
            </Link>
          ))}
        </div>
      </div>
    </>
  )
}

export function ErrorDetail({ sig }) {
  const { data, error, reload } = useData(`/errors/${sig}`)
  const [busy, setBusy] = useState(false)
  if (error) return <><Top title="오류" backTo="/errors" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!data) return <Top title="불러오는 중…" backTo="/errors" />
  const e = data.error
  const setStatus = async (st) => {
    setBusy(true)
    try {
      await api(`/errors/${sig}`, { method: 'POST', body: { status: st } })
      toast(st === 'resolved' ? '해결로 표시했습니다. 다시 나면 다시 열립니다' : st === 'muted' ? '무시합니다. 급증 계산에서도 뺍니다' : '다시 열었습니다')
      reload()
      window.dispatchEvent(new Event('ops-refresh-badges'))
    } finally { setBusy(false) }
  }
  // 72시간 시간별
  const hours = []
  const now = Date.now()
  for (let i = 71; i >= 0; i--) hours.push(new Date(now - i * 3600e3).toISOString().slice(0, 13))
  const map = Object.fromEntries(data.hits.map((h) => [h.h, h.n]))
  return (
    <>
      <Top title="오류" sub={e.platform_name} backTo="/errors" right={<Status level={e.status === 'open' ? 'down' : e.status === 'resolved' ? 'ok' : 'unknown'} text={{ open: '열림', resolved: '해결', muted: '무시' }[e.status]} />} />
      <div className="page">
        <div className="card card-pad">
          <div className="title" style={{ fontWeight: 700, fontSize: 16 }}>{e.title}</div>
          <dl className="kv" style={{ marginTop: 10 }}>
            <dt>어디서</dt><dd>{e.where_ || '-'}</dd>
            <dt>서비스</dt><dd>{e.unit} · 서버 {e.server}</dd>
            <dt>횟수</dt><dd>{n(e.count)}번</dd>
            <dt>처음</dt><dd>{when(e.first_at)}</dd>
            <dt>마지막</dt><dd>{when(e.last_at)} ({ago(e.last_at)})</dd>
            {e.status_by && <><dt>표시</dt><dd>{e.status_by} · {when(e.status_at)}</dd></>}
          </dl>
          <div className="btns" style={{ marginTop: 12 }}>
            {e.status !== 'resolved' && <button className="btn sm primary" disabled={busy} onClick={() => setStatus('resolved')}>해결했음</button>}
            {e.status !== 'muted' && <button className="btn sm" disabled={busy} onClick={() => setStatus('muted')}>무시</button>}
            {e.status !== 'open' && <button className="btn sm" disabled={busy} onClick={() => setStatus('open')}>다시 열기</button>}
          </div>
        </div>
        <div className="section-title">72시간 동안</div>
        <div className="card card-pad">
          <BarChart labels={hours} fmt={(h) => new Date(h + ':00:00Z').toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: 'numeric', hour12: false })} values={hours.map((h) => map[h] || 0)} name="발생" unit="번" color="var(--bad)" height={90} />
        </div>
        <div className="section-title">마지막 기록 <span className="tiny muted" style={{ fontWeight: 400 }}>(토큰·비밀번호는 가림)</span></div>
        <pre className="code">{e.sample}</pre>
      </div>
    </>
  )
}
