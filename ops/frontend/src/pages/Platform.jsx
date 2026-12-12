import { ago, BarChart, Icon, Link, n, Status, Top, useData, when } from '../lib.jsx'

const ERR_STATUS = { open: '열림', resolved: '해결', muted: '무시' }

export default function Platform({ id }) {
  const { data: d, error } = useData(`/platforms/${id}`, { every: 60 })
  if (error) return <><Top title="플랫폼" backTo="/" /><div className="page"><div className="notice bad">{error}</div></div></>
  if (!d) return <><Top title="불러오는 중…" backTo="/" /></>
  const p = d.platform
  const s = d.series
  const signups = s.metrics.users_today
  const ourTasks = d.tasks.filter((t) => t.alert)
  const schoolTasks = d.tasks.filter((t) => !t.alert)

  return (
    <>
      <Top title={p.name} sub={`${d.server?.name || ''} · ${p.url.replace('https://', '')}`} backTo="/"
        right={<Status level={d.level} />} />
      <div className="page">
        <div className="btns">
          <a className="btn sm" href={p.url} target="_blank" rel="noreferrer"><Icon name="ext" width="15" height="15" />사이트</a>
          {p.admin && p.admin !== p.url && <a className="btn sm" href={p.admin} target="_blank" rel="noreferrer"><Icon name="ext" width="15" height="15" />관리 화면</a>}
          {/* 회원 목록(2026-11-30): 이 플랫폼에서 가입한 계정 */}
          {p.id !== 'mail' && <Link className="btn sm" to={`/accounts?signup=${p.id}`}><Icon name="users" width="15" height="15" />가입 회원</Link>}
        </div>

        {d.server_stale && <div className="notice bad small" style={{ marginTop: 12 }}>이 플랫폼이 도는 서버의 수집기 보고가 끊겼습니다. 아래 서비스·통계는 마지막으로 받은 값입니다.</div>}

        <div className="section-title">응답 확인</div>
        <div className="card list">
          {d.probes.map((x) => (
            <div key={x.name} className="item">
              <Status level={x.ok ? 'ok' : 'down'} text={x.ok ? '응답' : '실패'} />
              <div className="grow">
                <div className="title">{x.name}</div>
                <div className="tiny muted ellipsis">{x.code || x.error || '-'} · {x.ms}ms · {ago(x.at)}{!x.ok && x.last_ok_at ? ` · 마지막 정상 ${when(x.last_ok_at)}` : ''}</div>
              </div>
            </div>
          ))}
          {d.local_probes.map((x) => (
            <div key={x.name} className="item">
              <Status level={x.ok ? 'ok' : 'down'} text={x.ok ? '응답' : '실패'} />
              <div className="grow"><div className="title">{x.name}</div><div className="tiny muted">서버 안 · {x.code || x.error} · {x.ms}ms</div></div>
            </div>
          ))}
          {d.units.map((u) => (
            <div key={u.unit} className="item">
              <Status level={u.ok ? 'ok' : 'down'} text={u.ok ? '켜짐' : u.state} />
              <div className="grow"><div className="title">{u.name}</div><div className="tiny muted">{u.unit}</div></div>
            </div>
          ))}
          {!d.probes.length && !d.units.length && <div className="empty">확인할 주소가 없습니다</div>}
        </div>

        {d.stats.length > 0 && <>
          <div className="section-title">통계 <span className="muted tiny" style={{ fontWeight: 400 }}>{d.stats_at ? `${ago(d.stats_at)} 집계` : ''}</span></div>
          <div className="tiles">
            {d.stats.map((x) => <div key={x.key} className="card tile"><div className="k">{x.label}</div><div className="v">{n(x.value)}</div></div>)}
          </div>
        </>}
        {d.stats_problems.length > 0 && <div className="notice warn small" style={{ marginTop: 8 }}>
          통계를 못 읽은 항목: {d.stats_problems.map((x) => `${x.what}(${x.error.slice(0, 80)})`).join(', ')}
        </div>}

        <div className="section-title">최근 14일</div>
        <div className="card card-pad">
          <BarChart labels={s.days} values={s.visitors} name="방문자" unit="명" />
        </div>
        {signups && <div className="card card-pad">
          <BarChart labels={s.days} values={signups} name="가입" unit="명" />
        </div>}
        {s.s5xx.some((v) => v) && <div className="card card-pad">
          <BarChart labels={s.days} values={s.s5xx} name="500 응답" unit="건" color="var(--bad)" />
        </div>}

        {(ourTasks.length > 0 || schoolTasks.length > 0) && <>
          <div className="section-title">남은 일 <Link className="more" to="/tasks">모두 ›</Link></div>
          <div className="card list">
            {[...ourTasks, ...schoolTasks].slice(0, 15).map((t) => (
              <div key={`${t.kind}-${t.ext_id}`} className="item">
                <div className="grow">
                  <div className="tiny muted">{t.label}</div>
                  <div className="title ellipsis">{t.title}</div>
                  {t.sub && <div className="tiny muted ellipsis">{t.sub}</div>}
                </div>
                <span className="tiny muted">{ago(t.created_at)}</span>
              </div>
            ))}
          </div>
        </>}

        <div className="section-title">오류(14일) <Link className="more" to={`/errors?platform=${id}`}>모두 ›</Link></div>
        <div className="card list">
          {d.errors.length === 0 && <div className="empty">오류 없음</div>}
          {d.errors.slice(0, 10).map((e) => (
            <Link key={e.sig} to={`/errors/${e.sig}`}>
              <div className="grow">
                <div className="title ellipsis">{e.title}</div>
                <div className="tiny muted ellipsis">{ERR_STATUS[e.status]} · {n(e.count)}번 · 마지막 {ago(e.last_at)}{e.where_ ? ` · ${e.where_}` : ''}</div>
              </div>
              <span className="chev">›</span>
            </Link>
          ))}
        </div>

        {d.backups.length > 0 && <>
          <div className="section-title">백업</div>
          <div className="card list">
            {d.backups.map((b) => (
              <div key={b.name} className="item">
                <Status level={b.ok ? 'ok' : 'warn'} text={b.ok ? '정상' : '확인'} />
                <div className="grow"><div className="title">{b.name}</div>
                  <div className="tiny muted">{b.age_h === null ? '백업 파일 없음' : `${b.age_h}시간 전 · ${n(b.size_kb)}KB · ${b.file}`}</div></div>
              </div>
            ))}
          </div>
        </>}

        {d.incidents.length > 0 && <>
          <div className="section-title">장애 기록</div>
          <div className="card list">
            {d.incidents.map((i) => (
              <Link key={i.id} to={`/incidents/${i.id}`}>
                <Status level={i.closed_at ? 'ok' : i.category === 'down' ? 'down' : 'warn'} text={i.closed_at ? '복구' : '열림'} />
                <div className="grow"><div className="title ellipsis">{i.title}</div><div className="tiny muted">{when(i.opened_at)}{i.closed_at ? ` → ${when(i.closed_at)}` : ''}</div></div>
              </Link>
            ))}
          </div>
        </>}
      </div>
    </>
  )
}
