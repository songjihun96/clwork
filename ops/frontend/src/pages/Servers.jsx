import { ago, n, PctLines, Status, Top, useData, when } from '../lib.jsx'

export default function Servers() {
  const { data, error } = useData('/servers', { every: 60 })
  return (
    <>
      <Top title="서버" backTo="/" />
      <div className="page">
        {error && <div className="notice bad">{error}</div>}
        {!data && !error && <div className="muted">불러오는 중…</div>}
        {data && data.servers.map((s) => <ServerCard key={s.id} s={s} />)}
      </div>
    </>
  )
}

function ServerCard({ s }) {
  const sn = s.snapshot || {}
  const sys = sn.system || {}
  const installed = !!sn.last_seen
  return (
    <>
      <div className="section-title">{s.name} · {s.ip}</div>
      <div className="card card-pad">
        <div className="row" style={{ marginBottom: 6 }}>
          <div className="grow small muted">{s.desc}</div>
          {!installed ? <Status level="unknown" text="수집기 없음" /> : sn.stale ? <Status level="down" text="연락 끊김" /> : <Status level="ok" />}
        </div>
        {installed && <>
          <div className="tiny muted" style={{ marginBottom: 10 }}>마지막 보고 {ago(sn.last_seen)} · 켜진 지 {sys.uptime_h ? `${Math.round(sys.uptime_h / 24)}일` : '-'} · 부하 {sys.load1 ?? '-'} / {sys.cores}코어</div>
          <PctLines times={s.samples.map((x) => x.ts)} series={[
            { name: 'CPU', color: 'var(--series-1)', values: s.samples.map((x) => x.cpu) },
            { name: '메모리', color: 'var(--series-2)', values: s.samples.map((x) => x.mem) },
          ]} />
          {(sys.disks || []).map((d) => (
            <div key={d.mount} style={{ marginTop: 12 }}>
              <div className="row small"><span className="grow">디스크 {d.mount}</span><span className="num">{d.pct}% · {d.free_gb}GB 남음</span></div>
              <div className={`bar ${d.pct >= 90 ? 'hot' : ''}`} style={{ marginTop: 4 }}><i style={{ width: `${d.pct}%` }} /></div>
            </div>
          ))}
          <div className="row small" style={{ marginTop: 10 }}>
            <span className="grow">스왑</span><span className="num">{sys.swap_pct ?? '-'}%</span>
          </div>
          {sn.mailq && <div className="row small" style={{ marginTop: 4 }}>
            <span className="grow">메일 대기열</span><span className="num">{n(sn.mailq.count)}통 (못 보냄 {n(sn.mailq.deferred)})</span>
          </div>}
        </>}
      </div>

      {installed && <>
        <div className="card list" style={{ marginTop: 8 }}>
          {(sn.units || []).map((u) => (
            <div key={u.unit} className="item">
              <Status level={u.ok ? 'ok' : 'down'} text={u.ok ? '켜짐' : u.state} />
              <div className="grow"><div className="title">{u.name}</div><div className="tiny muted">{u.unit}</div></div>
            </div>
          ))}
        </div>
        {(sn.certs || []).length > 0 && <div className="card list" style={{ marginTop: 8 }}>
          {sn.certs.map((c) => (
            <div key={c.name} className="item">
              <Status level={c.days_left > 14 ? 'ok' : c.days_left > 7 ? 'warn' : 'down'} text={`${Math.floor(c.days_left)}일`} />
              <div className="grow"><div className="title ellipsis">{c.name}</div><div className="tiny muted">https 인증서 · {when(c.expires, true)} 만료</div></div>
            </div>
          ))}
        </div>}
        {(sn.backups || []).length > 0 && <div className="card list" style={{ marginTop: 8 }}>
          {sn.backups.map((b) => (
            <div key={b.name} className="item">
              <Status level={b.ok ? 'ok' : 'warn'} text={b.ok ? '백업' : '확인'} />
              <div className="grow"><div className="title">{b.name}</div>
                <div className="tiny muted">{b.age_h === null ? '백업 파일 없음' : `${b.age_h}시간 전 · ${n(b.size_kb)}KB`}</div></div>
            </div>
          ))}
        </div>}
        {(sn.agent_problems || []).length > 0 && <div className="notice warn small" style={{ marginTop: 8 }}>수집기 문제: {sn.agent_problems.join(' / ')}</div>}
        {(sn.stats_problems || []).length > 0 && <div className="notice warn small" style={{ marginTop: 8 }}>
          통계 못 읽음: {sn.stats_problems.map((x) => `${x.platform} ${x.what}`).join(', ')}</div>}
      </>}
    </>
  )
}
