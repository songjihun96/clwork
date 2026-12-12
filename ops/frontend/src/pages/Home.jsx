import { ago, Icon, Link, n, Status, Top, useData, when } from '../lib.jsx'
import { PushCard } from './Push.jsx'

const SEV_LEVEL = { critical: 'down', warning: 'warn' }

export default function Home({ me }) {
  const { data: o, error } = useData('/overview', { every: 30 })
  const { data: meFull } = useData('/me')

  if (error && !o) return <><Top title="운영실" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!o) return <><Top title="운영실" /><div className="page muted">불러오는 중…</div></>

  const downCount = o.incidents.filter((i) => i.category === 'down').length
  const heroText = o.level === 'ok' ? '모두 정상입니다' : o.level === 'down' ? `멈춘 곳 ${downCount}곳` : `살펴볼 문제 ${o.incidents.length}건`

  return (
    <>
      <Top title="운영실" sub={`${me.name}님 · ${when(o.now)} 기준`} />
      <div className="page">
        <div className={`card hero ${o.level}`}>
          <Icon name={o.level === 'ok' ? 'check' : o.level === 'down' ? 'x' : 'alert'} className="hero-icon"
            style={{ color: o.level === 'ok' ? 'var(--good-text)' : o.level === 'down' ? 'var(--bad)' : 'var(--warn-text)' }} />
          <div className="grow">
            <div className="big">{heroText}</div>
            <div className="small muted">사이트 {o.platforms.length}곳 · 서버 {o.servers.length}대를 1분마다 확인합니다</div>
          </div>
        </div>

        {o.incidents.length > 0 && (
          <>
            <div className="section-title">지금 열린 문제 <Link className="more" to="/incidents">기록 ›</Link></div>
            <div className="card list">
              {o.incidents.map((i) => (
                <Link key={i.id} to={`/incidents/${i.id}`}>
                  <Status level={SEV_LEVEL[i.severity] || 'warn'} text={i.category === 'down' ? '멈춤' : i.severity === 'critical' ? '심각' : '주의'} />
                  <div className="grow">
                    <div className="title ellipsis">{i.title}</div>
                    <div className="tiny muted ellipsis">{i.detail} · {ago(i.opened_at)}{i.acked_by ? ` · ${i.acked_by} 확인` : ''}</div>
                  </div>
                  <span className="chev">›</span>
                </Link>
              ))}
            </div>
          </>
        )}

        <div className="section-title">오늘</div>
        <div className="tiles">
          <div className="card tile"><div className="k">방문자</div><div className="v">{n(o.visitors_today)}</div></div>
          <Link to="/accounts" className="card tile"><div className="k">새 가입</div><div className="v">{n(o.users_today)}</div></Link>
          <Link to="/tasks" className={`card tile ${o.tasks_open ? 'alert' : ''}`}><div className="k">남은 일</div><div className="v">{n(o.tasks_open)}</div></Link>
          <Link to="/mail" className="card tile"><div className="k">안 읽은 메일</div><div className="v">{n(o.mails_unread)}</div></Link>
          <Link to="/errors" className={`card tile ${o.errors_open ? 'alert' : ''}`}><div className="k">열린 오류</div><div className="v">{n(o.errors_open)}</div></Link>
        </div>

        {meFull && <div style={{ marginTop: 12 }}><PushCard pushKey={meFull.push_key} compact /></div>}
        {!o.sms_ready && <div className="notice warn small" style={{ marginTop: 12 }}>문자 발송 설정(SENS)이 없어 문자 알림이 나가지 않습니다.</div>}

        <div className="section-title">플랫폼</div>
        <div className="pgrid">
          {o.platforms.map((p) => (
            <Link key={p.id} to={`/p/${p.id}`} className={`card pcard ${p.level}`}>
              <div className="pname"><span className="swatch" style={{ background: p.color }} /><span className="ellipsis">{p.name}</span></div>
              <Status level={p.level} />
              <div className="stats">
                <span>방문 <b>{n(p.visitors)}</b></span>
                <span>가입 <b>{p.users_today === null || p.users_today === undefined ? '-' : n(p.users_today)}</b></span>
                <span>오류 <b>{n(p.errors_24h)}</b></span>
                <span>할 일 <b>{n(p.tasks)}</b></span>
              </div>
            </Link>
          ))}
        </div>

        <div className="section-title">서버 <Link className="more" to="/servers">자세히 ›</Link></div>
        <div className="card list">
          {o.servers.map((s) => (
            <Link key={s.id} to="/servers">
              <Icon name="server" width="22" height="22" style={{ color: 'var(--text-3)', flex: 'none' }} />
              <div className="grow">
                <div className="row">
                  <span className="title">{s.name}</span>
                  {!s.installed ? <Status level="unknown" text="수집기 없음" /> : s.stale ? <Status level="down" text="연락 끊김" /> :
                    s.units_down ? <Status level="down" text={`서비스 ${s.units_down}개 꺼짐`} /> : <Status level="ok" />}
                </div>
                {s.installed && (
                  <div className="tiny muted num" style={{ marginTop: 3 }}>
                    CPU {s.cpu ?? '-'}% · 메모리 {s.mem ?? '-'}% · 디스크 {s.disk ?? '-'}% · {ago(s.last_seen)}
                  </div>
                )}
              </div>
              <span className="chev">›</span>
            </Link>
          ))}
        </div>
      </div>
    </>
  )
}
