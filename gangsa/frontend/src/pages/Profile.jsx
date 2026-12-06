import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, openFile } from '../api.js'
import { Avatar, CertMark, Field, MarkBadge, MarkHelpBody, Pager, Stars, TRACKS, TrBadge, closeModal, dlabel, errToast, fsize, label10, openModal, toast, useApp, useBusy } from '../ui.jsx'

export function openProfile(id, role) {
  const url = role === 'admin' ? `/api/admin/instructors/${id}` : role === 'instructor' ? '/api/instructor/preview' : `/api/teacher/instructors/${id}`
  openModal(<ProfileLoader url={url} />)
}

function ProfileLoader({ url }) {
  const [p, setP] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api.get(url).then(setP).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [url]) // eslint-disable-line
  if (err) return <div className="empty">{err}</div>
  if (!p) return <div className="empty small">불러오는 중…</div>
  return <ProfileView p={p} reload={load} />
}

export function RevCard({ r }) {
  return <div className="rev"><div className="row between"><div><Stars n={r.score} /> <b className="small">{label10(r.score)}</b></div><span className="tiny muted">{r.date} · {r.school}</span></div>
    <div className="tiny muted" style={{ margin: '4px 0' }}>주제: {r.topic} · {r.hours}시간 · 대상: {r.target}</div>
    {r.tags?.length > 0 && <div className="chips">{r.tags.map((x) => <span key={x} className={'chip ' + (NEG.has(x) ? 'gray' : '')}>{x}</span>)}</div>}
    {r.good && <div className="small"><b style={{ color: 'var(--pri)' }}>잘한 점</b> {r.good}</div>}{r.bad && <div className="small"><b style={{ color: 'var(--red)' }}>부족한 점</b> {r.bad}</div>}
    {r.comment && <div className="small" style={{ marginTop: 4 }}>{r.comment}</div>}</div>
}
const NEG = new Set(['그저 그래요', '조금 부족했어요', '학생들에게 조금 어려웠어요', '시간 배분이 아쉬웠어요', '사전 소통이 부족했어요', '자료 준비가 아쉬웠어요', '학생 집중을 잘 못 이끌었어요'])

export function NewsLink({ a }) {
  return <a className="news" href={a.url} target="_blank" rel="noopener noreferrer"><span className="news-ic">📰</span><span style={{ flex: 1, minWidth: 0 }}><b>{a.title}</b><br /><span className="tiny muted">특성화고신문 · {a.date} · {a.school}</span></span><span className="small" style={{ color: 'var(--pri)', whiteSpace: 'nowrap' }}>기사 보기 →</span></a>
}

function News({ list }) {
  const [pg, setPg] = useState(1)
  const per = 3, pages = Math.max(1, Math.ceil(list.length / per))
  return <><h4 style={{ marginTop: 20 }}>특성화고신문 게재 기사 <span className="muted small">{list.length}건</span></h4>
    {list.length ? <div className="grid" style={{ gap: 8 }}>{list.slice((pg - 1) * per, pg * per).map((a) => <NewsLink key={a.id} a={a} />)}</div> : <p className="muted small">아직 게재된 기사가 없어요</p>}
    <Pager page={pg} pages={pages} go={setPg} /></>
}

function Reviews({ st }) {
  if (!st.n) return <><h4 style={{ marginTop: 20 }}>선생님 후기</h4><p className="muted small">아직 후기가 없어요</p></>
  return <><h4 style={{ marginTop: 22 }}>강의 후 선생님 후기 <span className="muted small">({st.n}건 · 10점 만점 · 인증 교사 전용)</span></h4>
    <div className="grid g2"><div>{st.bands.map((b, i) => <div key={i} className="row" style={{ gap: 8, margin: '3px 0' }}><span className="tiny" style={{ width: 110 }}>{b[2]} ({b[0]}~{b[1]})</span><div className="bar"><i style={{ width: st.dist[i] / st.n * 100 + '%' }} /></div><span className="tiny muted" style={{ width: 20 }}>{st.dist[i]}</span></div>)}</div>
      <div className="chips">{st.topTags.map((x) => <span key={x.t} className={'chip ' + (x.neg ? 'gray' : '')}>{x.t} {x.c}</span>)}</div></div>
    <div style={{ marginTop: 12 }}>{st.recent.map((r) => <RevCard key={r.id} r={r} />)}{st.n > 6 && <p className="tiny muted">최근 6건만 표시</p>}</div></>
}

export function ProfileView({ p, reload }) {
  const nav = useNavigate()
  const { me } = useApp()
  const myTrack = me?.role === 'teacher' ? me.teacher.track : ''
  const teacher = p.viewerRole === 'teacher'
  const markTrack = myTrack === 'mid' ? 'mid' : 'voc'
  const [markHelp, setMarkHelp] = useState(false) // 프로필은 모달 안이라 ? 설명은 펼치는 상자로
  return <>
    <div className="prof-head"><Avatar p={p} size={92} />
      <div className="meta"><h2 style={{ marginBottom: 2 }}>{p.name} {p.pro && <span className="badge pro">PRO</span>}</h2>
        {(p.lightMark || p.certFields.length > 0) && <div style={{ marginBottom: 4 }}>{p.lightMark && <><MarkBadge mark={p.lightMark} track={markTrack} /> <button type="button" className="btn sm" style={{ padding: '1px 7px', fontSize: 11.5 }} aria-label="마크 설명 보기" aria-expanded={markHelp} onClick={() => setMarkHelp(!markHelp)}>?</button> </>}{p.certFields.length > 0 && <CertMark fields={p.certFields} />}</div>}
        {p.lightMark && markHelp && <div className="sec small" style={{ marginBottom: 6 }}><MarkHelpBody track={markTrack} /></div>}
        <div className="muted small">강의경력 {p.career}{p.startYear ? ` (${p.startYear}년~)` : ''} · {p.biz === 'biz' ? '사업자' : '비사업자'}</div>
        <div className="chips">{p.fields.map((f) => <span key={f.id} className="chip">{!myTrack && p.viewerRole !== 'teacher' ? TRACKS[f.tr] + ' · ' : ''}{f.name}</span>)}
          {p.etc.map((x) => <span key={x.tr + x.name} className="chip etc" title="강사가 직접 입력한 분야">{myTrack ? '' : TRACKS[x.tr] + ' · '}{x.name}</span>)}
          {!p.fields.length && !p.etc.length && <span className="chip gray">전문분야 미선택</span>}</div>
        {p.appeal && <p className="appeal">“{p.appeal}”</p>}
      </div>
      {p.canScore && <div className="scorebox"><span className="tiny" style={{ opacity: 0.7 }}>강의 후 평균 평점 (10점 만점)</span><b>{p.reviews.n ? p.reviews.avg.toFixed(2) : '–'}</b><span className="tiny">{p.reviews.n}건 후기{p.reviews.n >= p.minReviews ? ' · 베스트 대상' : ''}</span></div>}
    </div>
    <div className="grid g2" style={{ marginTop: 20, alignItems: 'start' }}>
      <div><h4>강의 가능 지역</h4><p>{p.region}</p>
        <h4>강점</h4><p style={{ whiteSpace: 'pre-wrap' }}>{p.strengths || <span className="muted">미입력</span>}</p>
        <h4>연락처</h4><p>{p.email ? <>이메일: {p.email}</> : <span className="muted small">이메일은 교사 인증을 마친 선생님께 보여요</span>}<br />
          {p.phone ? <>전화: <b>{p.phone}</b>{p.hired && !p.pro ? <span className="tiny muted"> (섭외한 강사라 보여요)</span> : null}</> : <span className="muted small">전화번호는 프로 회원만 공개돼요</span>}</p></div>
      <div><h4>주요 경력</h4>{p.careers.length ? <ol className="careers">{p.careers.map((c, i) => <li key={i}>{c}</li>)}</ol> : <p className="muted">미입력</p>}</div>
    </div>
    {p.plans.length > 0 && <><h4 style={{ marginTop: 20 }}>분야별 교육계획서 <span className="muted small">{p.plans.length}개 · 강사가 직접 올린 차시별 계획</span></h4>
      {p.planLocked ? <div className="lock small">교육계획서는 <b>인증된 선생님</b>에게만 공개돼요. 교사 인증을 마치면 볼 수 있어요.</div>
        : <div className="grid g2" style={{ gap: 8 }}>{p.plans.map((x) => <div key={x.k} className="plan-row"><span className="plan-ic">📄</span><div style={{ flex: 1, minWidth: 0 }}>{!myTrack && <TrBadge tr={x.tr} />}<b className="small">{x.name}</b>
          <div className="tiny muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{x.file.name} · {fsize(x.file.size)} · {x.file.at}</div></div>
          <button className="btn sm pri" onClick={() => openFile(`/api/files/link/plan/${p.id}?key=${encodeURIComponent(x.k)}`).catch(errToast)}>받기</button></div>)}</div>}</>}
    <News list={p.news} />
    {!p.pro ? (p.self ? <><h4 style={{ marginTop: 18 }}>현장 강의 영상</h4><div className="lock small">🔒 현장 강의 영상은 <b>프로 회원</b>만 올릴 수 있어요. <a href="#" onClick={(e) => { e.preventDefault(); closeModal(); nav('/i/plan') }}>프로 보기</a></div></> : null)
      : <><h4 style={{ marginTop: 18 }}>현장 강의 영상</h4>
        {p.videos.length ? <div className="grid g2">{p.videos.map((u, i) => <a key={i} className="video" href={u} target="_blank" rel="noopener noreferrer"><span className="play">▶</span><span><b>현장 강의 영상{p.videos.length > 1 ? ' ' + (i + 1) : ''}</b><br /><span className="tiny muted">1분 영상 · 유튜브에서 보기</span></span></a>)}</div> : <p className="muted small">아직 등록된 영상이 없어요</p>}
        <p className="tiny muted" style={{ margin: '6px 0 0' }}>학교 내부망에서 유튜브가 막혀 있으면 영상이 열리지 않을 수 있어요. 휴대폰으로 열어보세요.</p></>}
    {p.certVideos.length > 0 && <><h4 style={{ marginTop: 18 }}>인증 시강 영상 <span className="muted small">강사잇다 회원 선생님 심사를 통과한 10분 시강</span></h4>
      <div className="grid g2">{p.certVideos.map((c, i) => <a key={i} className="video" href={c.url} target="_blank" rel="noopener noreferrer"><span className="play">▶</span><span><b>{c.title}</b><br /><span className="tiny muted">{c.field} · {c.date} 인증</span></span></a>)}</div></>}
    {p.pro && <><h4 style={{ marginTop: 20 }}>강의 가능 일정 <span className="muted small">강사가 직접 올린 일정이에요</span></h4>
      {p.slots.length ? <><div className="row" style={{ gap: 8 }}>{p.slots.map((s) => {
        const done = s.state === 'done'
        return <button key={s.id} className={'slotbtn ' + (done ? 'booked' : '')} disabled={done || !teacher} onClick={() => openBook(p, s, reload)}>{dlabel(s.date)} {s.part}{done ? ' · 마감' : ''}{s.mine ? ' · 신청함' : ''}{s.memo && <span className="tiny" style={{ display: 'block', fontWeight: 500, color: 'var(--sub)' }}>{s.memo}</span>}</button>
      })}</div>
        <p className="tiny muted" style={{ margin: '8px 0 0' }}>{teacher ? <>날짜를 누르면 신청서가 열려요. 신청하면 선생님 연락처와 학교 정보가 이 강사에게 전달되고, 강사가 직접 연락해서 조율해요. 신청한 일정의 진행 상태는 <a href="#" onClick={(e) => { e.preventDefault(); closeModal(); nav('/t/book') }}>강사 일정 신청 내역</a>에서 볼 수 있어요.</> : '선생님에게는 이 날짜들이 신청 버튼으로 보여요. 「마감」은 확정된 일정이에요.'}</p></>
        : <p className="muted small">지금은 올라온 일정이 없어요</p>}</>}
    {p.canScore ? <Reviews st={p.reviews} /> : p.viewerRole === 'instructor' ? <div className="banner info" style={{ marginTop: 18 }}>평점과 후기는 인증된 선생님에게만 공개돼요. 강사 본인에게는 보이지 않아요.</div>
      : teacher ? <div className="banner wait" style={{ marginTop: 18 }}>교사 인증이 끝나면 이 강사의 평점과 후기를 볼 수 있어요.</div> : null}
    {p.memo != null && <div className="sec small" style={{ marginTop: 16 }}><b>관리자 메모</b> {p.memo || '-'} · 로그인 메일 {p.loginEmail} · 프로 {p.proUntil ? `~${p.proUntil}` : '아님'}</div>}
  </>
}

function openBook(p, s, reload) {
  openModal(<BookForm p={p} s={s} />)
}

function BookForm({ p, s }) {
  const { me } = useApp()
  const t = me.teacher
  const [f, setF] = useState({ school: t.school, name: me.name, phone: t.phone || '', addr: '', target: '', topic: '', hours: '', memo: '', consent: false })
  const [busy, run] = useBusy()
  if (t.verify !== 'approved') return <div className="banner wait">교사 인증이 끝나면 일정을 신청할 수 있어요.</div>
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  return <><h2>{p.name} 강사님께 일정 신청</h2><p className="small muted">{dlabel(s.date)} {s.part}{s.memo ? ' · ' + s.memo : ''}</p>
    <div className="grid g2"><Field label="학교명" req><input className="in" value={f.school} onChange={set('school')} /></Field><Field label="담당 선생님" req><input className="in" value={f.name} onChange={set('name')} /></Field></div>
    <div className="grid g2"><Field label="연락받을 전화번호" req><input className="in" placeholder="010-0000-0000 또는 교무실 번호" value={f.phone} onChange={set('phone')} /></Field><Field label="학교 주소 · 교무실 번호"><input className="in" placeholder="예: 경기도 ○○시 · 031-000-0000" value={f.addr} onChange={set('addr')} /></Field></div>
    <div className="grid g3"><Field label="강의 대상" req><input className="in" placeholder="예: 고3 60명" value={f.target} onChange={set('target')} /></Field><Field label="주제" req><input className="in" placeholder="예: 모의면접" value={f.topic} onChange={set('topic')} /></Field><Field label="강의 시간" req><input className="in" type="number" min="1" placeholder="시간" value={f.hours} onChange={set('hours')} /></Field></div>
    <Field label="요청사항"><textarea className="in" style={{ minHeight: 70 }} placeholder="운영 방식, 강사료, 장소 등" value={f.memo} onChange={set('memo')} /></Field>
    <label className="row small" style={{ gap: 8, alignItems: 'flex-start', marginBottom: 14, cursor: 'pointer', flexWrap: 'nowrap' }}><input type="checkbox" checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} style={{ accentColor: 'var(--pri)', marginTop: 3 }} /> <span>위 전화번호와 학교 정보를 <b>{p.name} 강사님에게만</b> 공유하는 데 동의해요. 강사님이 직접 연락해서 일정을 조율해요.</span></label>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => {
      if (!f.consent) { toast('연락처 공유에 동의해주세요'); return }
      await api.post('/api/teacher/bookings', { slotId: s.id, ...f, hours: +f.hours || 0 })
      closeModal(); toast('신청했어요. 강사님이 직접 연락드려요')
    })}>일정 신청하기</button></>
}
