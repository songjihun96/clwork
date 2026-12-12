import { useState } from 'react'
import { ago, Icon, navigate, Top, useData } from '../lib.jsx'

function Group({ title, rows }) {
  const byP = {}
  for (const r of rows) (byP[r.platform_name] = byP[r.platform_name] || []).push(r)
  return (
    <>
      <div className="section-title">{title} <span className="muted">{rows.length}</span></div>
      {rows.length === 0 && <div className="card empty">없습니다</div>}
      {Object.entries(byP).map(([pn, list]) => (
        <div key={pn} className="card" style={{ marginBottom: 8 }}>
          <div className="card-pad" style={{ paddingBottom: 4, fontWeight: 700 }}>{pn}</div>
          <div className="list">
            {list.map((t) => (
              <a key={`${t.kind}-${t.ext_id}`} href={t.inapp ? `/inquiry/${t.platform}/${t.ext_id}` : (t.link || '#')}
                target={t.inapp ? undefined : '_blank'} rel="noreferrer" className="item"
                onClick={t.inapp ? (e) => { e.preventDefault(); navigate(`/inquiry/${t.platform}/${t.ext_id}`) } : undefined}>
                <div className="grow">
                  <div className="tiny muted">{t.label}</div>
                  <div className="title ellipsis">{t.title || '-'}</div>
                  {/* '문의하기'(2026-11-29)는 연락처·내용을 줄이지 않고 보여 준다 */}
                  {t.sub && (t.kind === 'contact'
                    ? <div className="tiny" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all', marginTop: 2 }}>{t.sub}</div>
                    : <div className="tiny muted ellipsis">{t.sub}</div>)}
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div className="tiny muted">{ago(t.created_at)}</div>
                  {t.inapp ? <span className="chev">›</span> : t.link && <Icon name="ext" width="15" height="15" style={{ color: 'var(--text-3)' }} />}
                </div>
              </a>
            ))}
          </div>
        </div>
      ))}
    </>
  )
}

export default function Tasks() {
  const { data, error } = useData('/tasks', { every: 60 })
  const [showDone, setShowDone] = useState(false)
  return (
    <>
      <Top title="남은 일" sub="문의는 눌러서 바로 답하고 처리할 수 있습니다. 그 밖의 일은 관리 화면에서 처리하면 10분 안에 빠집니다" />
      <div className="page">
        {error && <div className="notice bad">{error}</div>}
        {data && <>
          <Group title="우리가 할 일" rows={data.items.filter((t) => t.alert)} />
          <Group title="학교·선생님이 답할 것(참고)" rows={data.items.filter((t) => !t.alert)} />
          <div className="section-title">
            최근 7일 처리됨 <button className="btn sm" style={{ marginLeft: 'auto' }} onClick={() => setShowDone(!showDone)}>{showDone ? '접기' : `펼치기 (${data.done.length})`}</button>
          </div>
          {showDone && <div className="card list">
            {data.done.map((t) => (
              <div key={`${t.platform}-${t.kind}-${t.ext_id}`} className="item">
                <div className="grow"><div className="tiny muted">{t.platform_name} · {t.label}</div><div className="ellipsis">{t.title}</div></div>
                <span className="tiny muted">{ago(t.closed_at)}</span>
              </div>
            ))}
          </div>}
        </>}
      </div>
    </>
  )
}
