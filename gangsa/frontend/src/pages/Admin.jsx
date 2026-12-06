import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, openFile, teacherCode } from '../api.js'
import {
  Avatar, CertBadge, Chk, Field, Loading, Pro, TRACKS, TRACK_IC, TrBadge, closeModal, copyText, errToast, openModal, pbar,
  progBadge, toast, useApp, useBusy, useLoad, won,
} from '../ui.jsx'
import { RevCard, NewsLink, openProfile } from './Profile.jsx'
import { BestBlock, PostingInfo, methodName } from './Teacher.jsx'

const prof = (id) => openProfile(id, 'admin')
const act = async (fn, msg, reload) => { try { await fn(); if (msg) toast(msg); reload && reload() } catch (e) { errToast(e) } }

/* ---------- 대시보드 ---------- */
function StatListA({ k }) {
  const [d] = useLoad('/api/admin/statlist/' + k)
  const nav = useNavigate()
  const go = (p) => { closeModal(); nav(p) }
  if (!d) return <Loading />
  const L = d.items
  const T = { 'a-inst': `강사 ${L.length}명`, 'a-pro': `프로 회원 ${L.length}명 · 월 ${won(L.length * (d.proMonth || 0))}`, 'a-teach': `선생님 ${L.length}명`, 'a-open': `모집 중 공고 ${L.length}건`, 'a-rev': `누적 후기 ${L.length}건`, 'a-prog': `새 프로그램 의뢰 ${L.length}건`, 'a-art': `기사 게재 대기 ${L.length}건` }[k]
  let rows = []
  if (k === 'a-inst' || k === 'a-pro') rows = L.map((p) => <div key={p.id} className="lrow" onClick={() => prof(p.id)}><Avatar p={p} size={40} /><div style={{ flex: 1, minWidth: 0 }}><b>{p.name}</b> <Pro on={p.pro} /><div className="tiny muted">경력 {p.career} · {p.region} · {p.fields.join(', ') || '분야 미선택'}{p.proUntil ? ` · 프로 ~${p.proUntil}` : ''}</div></div>{p.score && <span className="small"><span className="stars">★</span> <b>{p.score.avg.toFixed(2)}</b> <span className="muted">({p.score.n})</span></span>}</div>)
  if (k === 'a-teach') rows = L.map((t) => <div key={t.id} className="lrow" onClick={() => go('/a/teachers')}><Avatar p={t} size={40} letter /><div style={{ flex: 1 }}><b>{t.name}</b><div className="tiny muted">{t.school} · {t.level} · {t.region} · {t.email}</div></div>{t.verify === 'approved' ? <span className="badge ok">인증</span> : t.verify === 'rejected' ? <span className="badge no">반려</span> : <span className="badge wait">대기</span>}</div>)
  if (k === 'a-open') rows = L.map((p) => <div key={p.id} className="lrow" onClick={() => go('/a/posts')}><span className="badge ok">모집 중</span><div style={{ flex: 1, minWidth: 0 }}><b>{p.title}</b><div className="tiny muted">{p.school} · {p.field} · {p.target} · 마감 {p.deadline}</div></div><span className="small">지원 <b>{p.apps}</b></span></div>)
  if (k === 'a-rev') rows = L.map((r) => <div key={r.id} className="lrow" onClick={() => prof(r.instructorId)}><div style={{ flex: 1, minWidth: 0 }}><b>{r.instructor}</b> ★{r.score}<div className="tiny muted">{r.topic} · {r.hours}시간 · {r.target} · {r.teacher} 선생님 · {r.date}</div></div></div>)
  if (k === 'a-prog') rows = L.map((g) => <div key={g.id} className="lrow" onClick={() => go('/a/programs')}><div style={{ flex: 1 }}><b>{g.name}</b><div className="tiny muted">{g.school} · {g.period} · 강사 {g.instructors}명</div></div>{progBadge(g.status)}</div>)
  if (k === 'a-art') rows = L.map((a) => <div key={a.id} className="lrow" onClick={() => go('/a/articles')}><div style={{ flex: 1 }}><b>{a.school} · {a.topic}</b><div className="tiny muted">{a.inst} 강사 · {a.date}</div></div><span className="badge wait">검토 대기</span></div>)
  return <><h2>{T}</h2><div style={{ marginTop: 10 }}>{rows.length ? rows : <div className="empty small">항목이 없어요</div>}</div></>
}

export function AHome() {
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/admin/home')
  if (!d) return <Loading err={err} />
  const tot = d.todo.reduce((a, x) => a + x.n, 0)
  const st = (k, label, n, sub) => <div className="stat click" onClick={() => openModal(<StatListA k={k} />)}><span className="small muted">{label}</span><b>{n}</b>{sub && <span className="tiny muted">{sub}</span>}</div>
  return <><div className="page-title"><div><h1>대시보드</h1><div className="small muted">{d.today} · 처리할 일 <b style={{ color: 'var(--red)' }}>{tot}건</b></div></div>
    <div className="row"><input className="in" placeholder="강사·선생님·학교·공고 통합 검색" style={{ width: 280 }} onKeyDown={(e) => { if (e.key === 'Enter') nav('/a/search?q=' + encodeURIComponent(e.target.value)) }} /><button className="btn sm" onClick={() => openModal(<NoticeForm />)}>+ 공지 쓰기</button></div></div>
    <div className="card" style={{ marginBottom: 16 }}><div className="row between"><h3 style={{ margin: 0 }}>✅ 오늘 할 일</h3><span className="tiny muted">누르면 해당 화면으로 바로 이동해요 · 매일 아침 요약 메일로도 보내드려요</span></div>
      <div className="todo-grid">{d.todo.map((x) => <div key={x.t} className={'todo ' + (x.n ? '' : 'done')} onClick={() => nav(x.go)}><span className={'todo-n ' + x.lv}>{x.n}</span><div><b>{x.t}</b><div className="tiny muted">{x.d}</div></div></div>)}</div></div>
    <div className="grid g4">{st('a-inst', '강사', d.inst, `프로 ${d.pro}명`)}{st('a-teach', '선생님', d.teachers, `코드 신청 대기 ${d.codeRequests || 0}${d.pendingTeachers ? ` · 서류 대기 ${d.pendingTeachers}` : ''}`)}{st('a-open', '모집 중 공고', d.openPosts, `지원서 ${d.apps}건`)}{st('a-pro', '예상 월 구독매출', won(d.mrr), `프로 × ${won(d.proMonth)}`)}</div>
    <div className="grid g3" style={{ marginTop: 14 }}>{st('a-rev', '누적 후기', d.reviews)}{st('a-prog', '새 프로그램 의뢰', d.newPrograms)}{st('a-art', '기사 게재 대기', d.articles)}</div>
    <div style={{ marginTop: 16 }}><BestBlock admin /></div></>
}

/* ---------- 통합 검색 ---------- */
export function ASearch() {
  const [sp, setSp] = useSearchParams()
  const q = sp.get('q') || ''
  const [qi, setQi] = useState(q)
  const [d] = useLoad(q ? '/api/admin/search?q=' + encodeURIComponent(q) : null, [q])
  const nav = useNavigate()
  const grp = (t, list, row) => <><h3 style={{ marginTop: 20 }}>{t} <span className="muted small">{list.length}건</span></h3>{list.length ? <div className="card" style={{ padding: '6px 16px' }}>{list.map(row)}</div> : <div className="empty small">결과 없음</div>}</>
  return <><div className="page-title"><h1>통합 검색</h1></div>
    <div className="card"><div className="row" style={{ flexWrap: 'nowrap' }}><input className="in" value={qi} autoFocus placeholder="이름, 학교, 이메일, 전화번호, 분야, 메모… 무엇이든" onChange={(e) => setQi(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') setSp({ q: qi }) }} /><button className="btn pri" onClick={() => setSp({ q: qi })}>검색</button></div><div className="help">강사·선생님·공고·프로그램 의뢰를 한 번에 찾아요. 관리자 메모도 검색돼요.</div></div>
    {q && !d && <Loading />}
    {q && d && <>{grp('강사', d.inst, (p) => <div key={p.id} className="lrow" onClick={() => prof(p.id)}><Avatar p={p} size={34} /><div style={{ flex: 1 }}><b>{p.name}</b> <Pro on={p.pro} /><div className="tiny muted">{p.email} · {p.fields.join(', ')}{p.memo ? ` · 📝 ${p.memo}` : ''}</div></div></div>)}
      {grp('선생님', d.teach, (t) => <div key={t.id} className="lrow" onClick={() => nav('/a/teachers')}><Avatar p={t} size={34} letter /><div style={{ flex: 1 }}><b>{t.name}</b><div className="tiny muted">{t.school} · {t.email}</div></div></div>)}
      {grp('공고', d.posts, (p) => <div key={p.id} className="lrow" onClick={() => nav('/a/posts')}><div style={{ flex: 1 }}><b>{p.title}</b><div className="tiny muted">{p.school} · 마감 {p.deadline}</div></div></div>)}
      {grp('프로그램 의뢰', d.progs, (g) => <div key={g.id} className="lrow" onClick={() => nav('/a/programs')}><div style={{ flex: 1 }}><b>{g.name}</b><div className="tiny muted">{g.school} · {g.manager}</div></div>{progBadge(g.status)}</div>)}</>}</>
}

/* ---------- 인증강사 심사 ---------- */
const CTABS = [['screening', '영상 확인 대기'], ['reviewing', '선생님 추천 중'], ['ready', '대표 결정 대기'], ['certified', '인증 완료'], ['held', '보류'], ['returned', '영상 다시 요청']]
export function ACert() {
  const [sp, setSp] = useSearchParams()
  const tab = sp.get('tab') || 'ready'
  const [d, reload, err] = useLoad('/api/admin/certs?tab=' + tab, [tab])
  if (!d) return <Loading err={err} />
  const r = d.rule
  return <><div className="page-title"><div><h1>인증강사 심사</h1><div className="small muted">기준: 선생님 {r.target}명 · 평균 {r.pass}점 이상{r.trim ? ' · 최고·최저 10% 제외' : ''}{r.schoolCap ? ` · 학교당 ${r.schoolCap}명까지` : ''}{r.minYears ? ` · 업무 경력 ${r.minYears}년 이상` : ''} · <Link to="/a/settings">기준 바꾸기</Link></div></div><span className="small muted">추천할 수 있는 선생님 {d.evaluatorCount}명</span></div>
    {!d.isCeo && <div className="banner info small">인증 승인·보류는 <b>대표 권한</b>이 있는 관리자만 할 수 있어요.</div>}
    <div className="tabs">{CTABS.map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setSp({ tab: k })}>{l} {d.counts[k] || 0}</button>)}</div>
    {d.items.length ? d.items.map((c) => <CertCardA key={c.id} c={c} r={r} isCeo={d.isCeo} reload={reload} />) : <div className="empty">이 상태의 심사가 없어요</div>}
    <h3 style={{ marginTop: 26 }}>추천 선생님 성향 <span className="small muted" style={{ fontWeight: 400 }}>같은 강사를 본 다른 선생님 평균과 비교해요</span></h3>
    {d.evaluators.length ? <><div className="card tbl-wrap"><table className="t"><tbody><tr><th>선생님</th><th>학교</th><th>업무 경력</th><th>추천 수</th><th>평균 점수</th><th>다른 선생님 대비</th></tr>{d.evaluators.map((x, i) => <tr key={i}><td><b>{x.name}</b></td><td className="small">{x.school}</td><td className="small">{x.jobYears}년</td><td>{x.n}</td><td>{x.avg.toFixed(1)}</td><td className="nw">{x.dev >= 0 ? '+' : ''}{x.dev.toFixed(1)}점 {Math.abs(x.dev) >= 1.5 && x.n >= 2 && <span className="flag">{x.dev > 0 ? '후하게 주는 편' : '짜게 주는 편'}</span>}</td></tr>)}</tbody></table></div><p className="tiny muted">차이가 큰 순서로 12명까지 보여요. 한두 건이 아니라 여러 건에서 계속 치우치면 밀어주기나 깎아내리기를 의심해볼 수 있어요.</p></> : <div className="empty small">아직 추천이 없어요</div>}</>
}
function CertCardA({ c, r, isCeo, reload }) {
  const [why, setWhy] = useState('')
  const [note, setNote] = useState(c.note || '')
  const k = c.calc
  const i = c.instructor
  const decide = (st) => act(() => api.post(`/api/admin/certs/${c.id}/decide`, { status: st }), { certified: '인증했어요. 이 분야 검색에서 먼저 보여요', held: '보류했어요' }[st], reload)
  let actions = null
  if (c.status === 'screening') actions = <><button className="btn sm pri" onClick={() => act(() => api.post(`/api/admin/certs/${c.id}/screen`, { action: 'pass' }), '선생님들께 공개했어요 (추천 참여 선생님께 알림 메일)', reload)}>영상 확인 완료 · 선생님께 공개</button>
    <input className="in" placeholder="다시 요청할 이유 (예: 얼굴이 흐려요)" style={{ maxWidth: 280, padding: '6px 10px' }} value={why} onChange={(e) => setWhy(e.target.value)} /><button className="btn sm red" onClick={() => act(() => api.post(`/api/admin/certs/${c.id}/screen`, { action: 'return', why }), '강사에게 영상을 다시 요청했어요', reload)}>영상 다시 요청</button></>
  if (c.status === 'reviewing') actions = <><button className="btn sm" onClick={() => act(async () => { const x = await api.post(`/api/admin/certs/${c.id}/nudge`); toast(`선생님 ${x.n}명께 추천 요청 메일을 보냈어요`) }, '', reload)}>선생님께 추천 요청 알림</button>{c.nudgedAt && <span className="tiny muted">마지막 알림 {c.nudgedAt}</span>}{c.age > r.days ? <span className="flag">심사 {c.age}일째 · 기간({r.days}일) 지남</span> : <span className="tiny muted">심사 {c.age}일째 / {r.days}일</span>}</>
  if (c.status === 'ready') actions = <>{isCeo ? <><button className="btn sm pri" onClick={() => decide('certified')}>인증 승인</button><button className="btn sm red" onClick={() => decide('held')}>보류</button></> : <span className="tiny muted">대표 결정 대기</span>}<span className="small" style={{ color: k.pass ? 'var(--pri)' : 'var(--red)', fontWeight: 700 }}>{k.pass ? `기준 충족 · 후보 (${k.avg.toFixed(2)}점)` : `기준 미달 (${k.avg.toFixed(2)}점 / 기준 ${r.pass}점)`}</span></>
  if (c.status === 'certified') actions = <><span className="small muted">{c.decidedAt} 승인</span>{isCeo && <button className="btn sm red" onClick={() => decide('held')}>인증 취소</button>}</>
  if (c.status === 'held') actions = <><span className="small muted">{c.decidedAt} 보류</span>{isCeo && <button className="btn sm" onClick={() => decide('certified')}>인증으로 바꾸기</button>}</>
  if (c.status === 'returned') actions = <span className="small muted">요청 이유: {c.returnWhy || '-'}</span>
  return <div className="card" style={{ marginBottom: 12 }}><div className="row between" style={{ alignItems: 'flex-start' }}><div className="row" style={{ flexWrap: 'nowrap', alignItems: 'flex-start', minWidth: 0, flex: 1 }}><Avatar p={i} size={48} /><div style={{ minWidth: 0 }}><b style={{ cursor: 'pointer' }} onClick={() => prof(i.id)}>{i.name}</b> <CertBadge s={c.status} /> {i.pro ? <span className="badge pro">PRO</span> : <span className="badge no">무료 회원 · 프로 아니면 심사·인증 멈춤</span>} <TrBadge tr={c.tr} /><span className="chip">{c.field}</span>
    <div className="small" style={{ fontWeight: 700, marginTop: 2 }}>{c.title}</div><div className="tiny muted">{c.createdAt} 신청 · <a href={c.url} target="_blank" rel="noopener noreferrer">유튜브 영상 열기</a> · 강의경력 {i.career}</div></div></div>
    {k.n > 0 && <div className="scorebox" style={{ minWidth: 160 }}><span className="tiny" style={{ opacity: 0.7 }}>반영 평균{k.k ? ` (위아래 ${k.k}명씩 제외)` : ''}</span><b>{k.avg.toFixed(2)}</b><span className="tiny">{k.n}/{r.target}명 · 단순 평균 {k.raw.toFixed(2)}</span></div>}</div>
    {c.status === 'reviewing' && pbar(k.n, r.target)}
    <div className="row" style={{ marginTop: 12, gap: 8 }}>{actions}</div>
    <input className="in" style={{ marginTop: 10, padding: '6px 10px', fontSize: 13 }} value={note} placeholder="대표 메모 (관리자만 보여요)" onChange={(e) => setNote(e.target.value)} onBlur={() => note !== (c.note || '') && act(() => api.put(`/api/admin/certs/${c.id}/note`, { note }), '메모를 저장했어요')} />
    {c.recs.length > 0 && <details style={{ marginTop: 12 }} open={c.status === 'ready'}><summary className="small" style={{ cursor: 'pointer', fontWeight: 700 }}>선생님 추천 {c.recs.length}건 보기</summary><div className="tbl-wrap" style={{ marginTop: 8 }}><table className="t"><tbody><tr><th>선생님</th><th>경력</th><th>점수</th><th>반영</th><th>의견</th><th>날짜</th></tr>
      {c.recs.map((e, j) => <tr key={j}><td><b className="small">{e.name}</b><div className="tiny muted">{e.school}</div></td><td className="small nw">{e.jobYears}년</td><td className="nw"><b>{e.score}</b>{Math.abs(e.dev) >= 3 && <> <span className="flag">평균과 {Math.abs(e.dev).toFixed(1)}점 차이</span></>}</td><td className="small">{e.why ? <span className="badge">{e.why}</span> : <span className="badge ok">반영</span>}</td><td className="small" style={{ minWidth: 220 }}>{e.opinion}</td><td className="tiny muted nw">{e.date}</td></tr>)}</tbody></table></div></details>}</div>
}

const FieldSel = ({ v, set }) => { const { fields } = useApp(); return <select className="in" style={{ maxWidth: 240 }} value={v} onChange={(e) => set(e.target.value)}><option value="">전체 분야</option>{['mid', 'voc'].map((tr) => <optgroup key={tr} label={TRACKS[tr]}>{fields.filter((f) => f.tr === tr).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</optgroup>)}</select> }

export function ACertList() {
  const [field, setField] = useState('')
  const [d] = useLoad('/api/admin/certlist?field=' + field, [field])
  if (!d) return <Loading />
  const on = d.items.filter((c) => c.pro), off = d.items.filter((c) => !c.pro)
  const groups = [...new Set(on.map((c) => c.field))].sort()
  const head = <tr><th>강사</th><th>시강 점수</th><th>강의 후 평점</th><th>인증일</th><th>프로 기간</th><th>연락처</th><th></th></tr>
  const row = (c, k) => <tr key={k}><td><div className="row" style={{ flexWrap: 'nowrap' }}><Avatar p={c.instructor} size={34} /><div><b className="small" style={{ cursor: 'pointer' }} onClick={() => prof(c.instructor.id)}>{c.instructor.name}</b> {c.pro && <span className="badge pro">PRO</span>}<div className="tiny muted">{c.instructor.region}</div></div></div></td>
    <td className="nw"><b>{c.n ? c.score.toFixed(2) : '-'}</b><div className="tiny muted">시강 {c.n}명 추천</div></td><td className="nw">{c.rev.n ? `★ ${c.rev.avg.toFixed(2)}` : '-'}<div className="tiny muted">강의 후 {c.rev.n}건</div></td>
    <td className="small nw">{c.decidedAt || '-'}</td><td className="small nw">{c.pro ? `~${c.proUntil}` : <span className="badge no">만료</span>}</td><td><span className="tiny nw">☎ {c.instructor.phone || '-'}</span><br /><span className="tiny muted nw">{c.instructor.email}</span></td><td><a className="small" href={c.url} target="_blank" rel="noopener noreferrer">시강 영상</a></td></tr>
  return <><div className="page-title"><div><h1>인증강사 모음</h1><div className="small muted">선생님 시강 추천 기준 이상으로 승인된 강사예요. 캠프 섭외 때 먼저 연락하세요.</div></div><FieldSel v={field} set={setField} /></div>
    <div className="grid g3" style={{ marginBottom: 16 }}><div className="stat"><span className="small muted">활동 중인 인증강사</span><b>{new Set(on.map((c) => c.instructor.id)).size}명</b><span className="tiny muted">인증 {on.length}건 (분야별)</span></div>
      <div className="stat"><span className="small muted">인증 분야</span><b>{groups.length}개</b></div>
      <div className="stat"><span className="small muted">프로 만료로 꺼짐</span><b>{new Set(off.map((c) => c.instructor.id)).size}명</b><span className="tiny muted">프로를 다시 시작하면 돌아와요</span></div></div>
    {groups.length ? groups.map((g) => { const l = on.filter((c) => c.field === g).sort((a, b) => b.score - a.score); return <div key={g} className="card" style={{ marginBottom: 14 }}><h3 style={{ marginTop: 0 }}>{g} <span className="small muted">{l.length}명</span></h3><div className="tbl-wrap"><table className="t"><tbody>{head}{l.map(row)}</tbody></table></div></div> }) : <div className="empty">아직 인증강사가 없어요</div>}
    {off.length > 0 && <><h3 style={{ marginTop: 22 }}>프로 만료로 인증이 꺼진 강사</h3><div className="card tbl-wrap"><table className="t"><tbody>{head}{off.map(row)}</tbody></table></div></>}</>
}

export function ATop9() {
  const [field, setField] = useState(''); const [min, setMin] = useState(1)
  const [d] = useLoad(`/api/admin/top9?field=${field}&min=${min}`, [field, min])
  if (!d) return <Loading />
  return <><div className="page-title"><div><h1>분야별 9점 이상 강사</h1><div className="small muted">강의가 끝난 뒤 선생님이 매긴 평점(10점 만점) 평균이 9점 이상인 강사를, 후기를 남긴 공고의 분야별로 모았어요.</div></div>
    <div className="row" style={{ gap: 8 }}><FieldSel v={field} set={setField} /><select className="in" style={{ maxWidth: 170 }} value={min} onChange={(e) => setMin(+e.target.value)}>{[1, 3, 5, 10].map((n) => <option key={n} value={n}>후기 {n}건 이상</option>)}</select></div></div>
    <div className="banner info small"><b>✔</b> 표시는 그 분야 인증강사예요. 후기 건수가 적으면 평균이 쉽게 높아지니 건수도 함께 보세요.</div>
    {d.groups.length ? <div className="grid g2" style={{ alignItems: 'start' }}>{d.groups.map((g) => <div key={g.fieldId} className="card"><div className="row between"><h3 style={{ margin: 0 }}>{g.field}</h3><span className="small muted">{g.items.length}명</span></div>
      {g.items.map((x) => <div key={x.id} className="rank" onClick={() => prof(x.id)}><Avatar p={x} size={34} /><div style={{ flex: 1, minWidth: 0 }}><b className="small">{x.name}</b> {x.cert && <span className="cert-mark">✔ 인증</span>} {x.pro ? <span className="badge pro">PRO</span> : <span className="badge">무료</span>}<div className="tiny muted">{x.region} · ☎ {x.phone || '-'}</div></div><div style={{ textAlign: 'right' }}><b>★ {x.avg.toFixed(2)}</b><div className="tiny muted">{x.n}건</div></div></div>)}</div>)}</div> : <div className="empty">조건에 맞는 강사가 없어요</div>}
    {d.groups.length > 0 && d.hidden > 0 && <p className="tiny muted" style={{ marginTop: 12 }}>9점 이상 강사가 없는 분야 {d.hidden}개는 숨겼어요.</p>}</>
}

/* ---------- 교사 인증 심사 ---------- */
// 교사인증코드 발급 신청: 대기 → 승인(코드 메일)/거절(사유 메일) → 가입하면 '가입 완료'
const CR_TABS = [['pending', '신청 대기'], ['approved', '코드 발급'], ['used', '가입 완료'], ['rejected', '거절'], ['all', '전체']]
// 서버 날짜(dts)는 한국 시간 'YYYY-MM-DD'(날짜만) — 오늘 한국 날짜와 글자 비교(기한 당일은 아직 유효로 본다)
const nowKst = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10)
const crBadge = (c) => {
  if (c.status === 'pending') return <span className="badge wait">신청 대기</span>
  if (c.status === 'used') return <span className="badge ok">가입 완료</span>
  if (c.status === 'rejected') return <span className="badge no" title={c.rejectReason}>거절</span>
  if (c.status === 'approved') {
    if ((c.attempts || 0) >= 5) return <span className="badge no">5번 틀려 잠김</span>
    if (c.codeExpiresAt && c.codeExpiresAt < nowKst()) return <span className="badge no">기간 지남</span>
    return <span className="badge blue">코드 발급</span>
  }
  return <span className="badge">{c.status || '-'}</span>
}
const devCodeNote = (r) => { if (r?.devCode) openModal(<><h3>개발용: 메일 대신 코드</h3><p className="small muted">메일 서버(SMTP)가 연결되지 않은 개발 환경이라 코드를 화면에 보여드려요.</p><p style={{ fontSize: 22, fontWeight: 800, letterSpacing: 4 }}>{r.devCode}</p></>) }

function CodeRequests() {
  const [st, setSt] = useState('pending')
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const load = () => { setErr(''); teacherCode.list(st).then(setD).catch((e) => { setD({ items: [] }); setErr(e.message) }) }
  useEffect(() => { setD(null); load() }, [st]) // eslint-disable-line
  const reissue = (c) => act(async () => { const r = await teacherCode.reissue(c.id); devCodeNote(r) }, `${c.name} 선생님께 새 코드를 보냈어요 (옛 코드는 못 써요)`, load)
  return <div className="card" style={{ marginBottom: 18 }}><div className="row between"><h3 style={{ margin: 0 }}>교사인증코드 발급 신청</h3><Link className="small" to="/teacher-code" target="_blank">신청 화면 보기 →</Link></div>
    <div className="tabs" style={{ marginTop: 10 }}>{CR_TABS.map(([k, l]) => <button key={k} className={st === k ? 'on' : ''} onClick={() => setSt(k)}>{l}</button>)}</div>
    {err && <div className="lg-err">{err}</div>}
    {!d ? <Loading /> : d.items.length ? <div className="tbl-wrap"><table className="t"><tbody><tr><th>이름</th><th>학교</th><th>연락처</th><th>남긴 말</th><th>상태</th><th></th></tr>
      {d.items.map((c) => <tr key={c.id}><td><b>{c.name}</b><div className="tiny muted">{c.createdAt} 신청</div></td>
        <td>{c.school}<div className="tiny muted"><TrBadge tr={c.track} /> {c.level} · {c.region}</div></td>
        <td className="small">{c.email}<div className="tiny muted">{c.phone || '휴대폰 없음'}</div></td>
        <td className="small" style={{ maxWidth: 220, whiteSpace: 'pre-wrap' }}>{c.memo || <span className="muted">-</span>}</td>
        <td>{crBadge(c)}<div className="tiny muted">{c.status === 'approved' && c.codeExpiresAt ? `~${c.codeExpiresAt} · 틀림 ${c.attempts || 0}/5` : ''}{c.status === 'rejected' && c.rejectReason ? `사유: ${c.rejectReason}` : ''}{c.decidedAt ? <span style={{ display: 'block' }}>{c.decidedAt} {c.decidedBy}</span> : ''}</div></td>
        <td><div className="row" style={{ gap: 6 }}>{c.status === 'pending' && <><button className="btn sm pri" onClick={() => openModal(<CodeApprove c={c} levels={d.levels} onDone={load} />)}>승인 · 코드 보내기</button><button className="btn sm red" onClick={() => openModal(<CodeReject c={c} onDone={load} />)}>거절</button></>}
          {c.status === 'approved' && <button className="btn sm" onClick={() => reissue(c)}>코드 다시 보내기</button>}</div></td></tr>)}</tbody></table></div>
      : <div className="empty small">{st === 'pending' ? '확인을 기다리는 신청이 없어요' : '해당하는 신청이 없어요'}</div>}</div>
}
function CodeApprove({ c, levels, onDone }) {
  const { regions, levels: lv0 } = useApp()
  const LV = levels || lv0
  const [f, setF] = useState({ track: c.track, level: c.level, school: c.school, region: c.region })
  const [busy, run] = useBusy()
  const changed = Object.fromEntries(Object.entries(f).filter(([k, v]) => v !== c[k]))
  return <><h2>{c.name} 선생님 승인</h2>
    <p className="small muted">학교 대표번호로 재직 여부를 확인했거나 신청 내용으로 판단해 승인해요. 승인하면 <b>{c.email}</b> 로 8자리 교사인증코드(7일 동안 한 번만 사용)가 가요. 학교급·학교 정보가 틀렸으면 고쳐서 승인하세요.</p>
    <div className="grid g2"><Field label="학교급(트랙)"><select className="in" value={f.track} onChange={(e) => setF({ ...f, track: e.target.value, level: (LV[e.target.value] || [])[0] || '' })}>{Object.keys(LV).map((k) => <option key={k} value={k}>{TRACKS[k]}</option>)}</select></Field>
      <Field label="학교 종류"><select className="in" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>{(LV[f.track] || []).map((x) => <option key={x}>{x}</option>)}</select></Field>
      <Field label="학교명"><input className="in" value={f.school} onChange={(e) => setF({ ...f, school: e.target.value })} /></Field>
      <Field label="시·도"><select className="in" value={f.region} onChange={(e) => setF({ ...f, region: e.target.value })}>{regions.map((r) => <option key={r}>{r}</option>)}</select></Field></div>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => { const r = await teacherCode.approve(c.id, changed); closeModal(); toast(r.mailed === false ? '승인했지만 메일을 보내지 못했어요. 「코드 다시 보내기」로 다시 보내주세요' : '승인했어요. 교사인증코드를 메일로 보냈어요'); devCodeNote(r); onDone() })}>승인하고 코드 보내기</button></>
}
function CodeReject({ c, onDone }) {
  const [reason, setReason] = useState('')
  const [busy, run] = useBusy()
  const ok = reason.trim().length > 0
  return <><h2>{c.name} 선생님 신청 거절</h2><p className="small muted">거절 사유는 <b>{c.email}</b> 로 메일이 가요. 같은 이메일로 다시 신청할 수 있어요.</p>
    <textarea className="in" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="예: 학교에 확인했지만 재직 중인 선생님을 찾지 못했어요. 학교명을 다시 확인해 신청해주세요." />
    <div className="help">{reason.length}/300자 · 사유를 적어야 거절할 수 있어요</div>
    <button className="btn red" style={{ marginTop: 10 }} disabled={busy || !ok} onClick={() => { if (!ok) return; run(async () => { await teacherCode.reject(c.id, reason.trim()); closeModal(); toast('거절했어요. 사유를 메일로 보냈어요'); onDone() }) }}>거절</button></>
}

export function ATeachers() {
  const [d, reload, err] = useLoad('/api/admin/teachers')
  const [sel, setSel] = useState([])
  const [f, setF] = useState('approved')
  if (!d) return <Loading err={err} />
  const list = f === 'all' ? d.items : d.items.filter((t) => t.verify === f)
  const pend = d.items.filter((t) => t.verify === 'pending')
  const verify = (ids, v) => {
    if (!ids.length) { toast('선택된 선생님이 없어요'); return }
    if (v === 'rejected') { openModal(<RejectForm ids={ids} onDone={() => { setSel([]); reload() }} />); return }
    act(() => api.post('/api/admin/teachers/verify', { ids, verify: v }), `${ids.length}명 승인했어요`, () => { setSel([]); reload() })
  }
  const row = (t) => <tr key={t.id}><td>{t.verify === 'pending' && <input type="checkbox" checked={sel.includes(t.id)} onChange={(e) => setSel(e.target.checked ? [...sel, t.id] : sel.filter((x) => x !== t.id))} />}</td><td><b>{t.name}</b>{t.suspended && <span className="badge no">정지</span>}<div className="tiny muted">{t.createdAt} 가입</div></td><td>{t.school}<div className="tiny muted"><TrBadge tr={t.track} /> {t.level} · {t.region}</div></td><td className="small">{t.email}<div className="tiny muted">{t.phone}</div></td><td className="small">{methodName(t.method)}</td>
    <td className="small">{t.hasDoc ? <button className="btn sm" onClick={() => openFile('/api/files/link/doc/' + t.id).catch(errToast)}>📎 {t.docName}</button> : (t.docName ? <span className="tiny muted">{t.docName} (지움)</span> : '-')}</td>
    <td>{t.verify === 'approved' ? <span className="badge ok">승인</span> : t.verify === 'rejected' ? <span className="badge no" title={t.rejectReason}>반려</span> : <span className="badge wait">대기</span>}</td>
    <td><div className="row" style={{ gap: 6 }}>{t.verify !== 'approved' && <button className="btn sm pri" onClick={() => verify([t.id], 'approved')}>승인</button>}{t.verify !== 'rejected' && <button className="btn sm red" onClick={() => verify([t.id], 'rejected')}>반려</button>}<button className="btn sm" onClick={() => openModal(<TeacherEdit t={t} levels={d.levels} onDone={reload} />)}>학교급·정보</button><button className="btn sm" onClick={() => act(() => api.post(`/api/admin/users/${t.id}/suspend`, { on: !t.suspended }), t.suspended ? '정지를 풀었어요' : '이용을 정지했어요', reload)}>{t.suspended ? '정지 해제' : '정지'}</button></div></td></tr>
  const head = <tr><th></th><th>이름</th><th>학교</th><th>이메일</th><th>방법</th><th>서류</th><th>상태</th><th></th></tr>
  return <><div className="page-title"><h1>교사 인증 심사</h1></div>
    <div className="banner info small"><b>인증 기준</b> 교사인증코드 발급 신청을 보고 <b>학교 대표번호로 재직 여부를 확인하거나, 신청 내용으로 판단해 승인</b>해요. 승인하면 신청한 이메일로 8자리 코드가 가고(7일 동안 한 번만, 5번 틀리면 잠김), 그 코드로 가입하면 바로 인증 교사가 돼요. 서류는 받지 않아요.</div>
    <CodeRequests />
    {pend.length > 0 && <div className="card" style={{ marginBottom: 18 }}><div className="row between"><div><h3 style={{ margin: 0 }}>이전 방식 서류 심사 대기 {pend.length}명</h3><div className="tiny muted">서류 인증을 없애기 전에 들어온 대기 건이에요. 승인·반려로 마무리해주세요. 반려하면 교사인증코드 발급 신청 안내 메일이 가요.</div></div>
      <div className="row"><label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={sel.length === pend.length} onChange={(e) => setSel(e.target.checked ? pend.map((t) => t.id) : [])} /> 대기 전체 선택</label><button className="btn sm pri" onClick={() => verify(sel, 'approved')}>선택 일괄 승인</button><button className="btn sm red" onClick={() => verify(sel, 'rejected')}>선택 일괄 반려</button></div></div>
      <div className="tbl-wrap" style={{ marginTop: 10 }}><table className="t"><tbody>{head}{pend.map(row)}</tbody></table></div></div>}
    <h3>가입한 선생님</h3>
    <div className="tabs">{[['approved', '승인'], ['rejected', '반려'], ['all', '전체']].map(([k, l]) => <button key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{l} {k === 'all' ? d.items.length : d.items.filter((t) => t.verify === k).length}</button>)}</div>
    {list.length ? <div className="card tbl-wrap"><table className="t"><tbody>{head}{list.map(row)}</tbody></table></div> : <div className="empty">해당하는 선생님이 없어요</div>}</>
}
function RejectForm({ ids, onDone }) {
  const [reason, setReason] = useState('')
  const ok = reason.trim().length > 0
  return <><h2>반려 사유</h2><p className="small muted">선생님께 메일로 보내져요. 반려 메일에는 교사인증코드 발급 신청 안내가 함께 가요.</p><textarea className="in" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="예: 제출하신 서류로 재직 여부를 확인하지 못했어요. 교사인증코드 발급을 신청해주세요." />
    <button className="btn red" style={{ marginTop: 10 }} disabled={!ok} onClick={() => ok && act(async () => { await api.post('/api/admin/teachers/verify', { ids, verify: 'rejected', reason: reason.trim() }); closeModal(); onDone() }, `${ids.length}명 반려했어요`)}>반려</button></>
}
function TeacherEdit({ t, levels, onDone }) {
  const { regions } = useApp()
  const [f, setF] = useState({ track: t.track, level: t.level, school: t.school, region: t.region })
  return <><h2>{t.name} 선생님 정보</h2><p className="small muted">학교급은 선생님 본인이 못 바꾸고 관리자만 바꿔요. 바꾸면 보이는 강사·분야가 달라져요.</p>
    <div className="grid g2"><Field label="학교급(트랙)"><select className="in" value={f.track} onChange={(e) => setF({ ...f, track: e.target.value, level: levels[e.target.value][0] })}>{Object.keys(levels).map((k) => <option key={k} value={k}>{TRACKS[k]}</option>)}</select></Field>
      <Field label="학교 종류"><select className="in" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>{levels[f.track].map((x) => <option key={x}>{x}</option>)}</select></Field>
      <Field label="학교명"><input className="in" value={f.school} onChange={(e) => setF({ ...f, school: e.target.value })} /></Field>
      <Field label="시·도"><select className="in" value={f.region} onChange={(e) => setF({ ...f, region: e.target.value })}>{regions.map((r) => <option key={r}>{r}</option>)}</select></Field></div>
    <button className="btn pri" onClick={() => act(async () => { await api.put('/api/admin/teachers/' + t.id, f); closeModal(); onDone() }, '바꿨어요')}>저장</button></>
}

/* ---------- 강사 관리 ---------- */
export function AInst() {
  const [d, reload, err] = useLoad('/api/admin/instructors')
  const [q, setQ] = useState('')
  if (!d) return <Loading err={err} />
  const list = q ? d.items.filter((p) => (p.name + p.email + p.memo + p.fields.join()).includes(q)) : d.items
  return <><div className="page-title"><h1>강사 관리</h1><div className="row"><input className="in" style={{ width: 200 }} placeholder="이름·메일·분야로 거르기" value={q} onChange={(e) => setQ(e.target.value)} /><a className="btn sm" href="/api/admin/instructors.csv">⬇ 강사 목록 엑셀(CSV)</a></div></div>
    <div className="banner info small">결제 연결 전에는 여기서 <b>프로 기간을 직접 넣어요</b>(출시 프로모션: 가입 강사 1년 무료). 프로가 끝나면 자동으로 무료가 되고, 자료는 지우지 않고 숨기기만 해요.</div>
    <div className="card tbl-wrap"><table className="t"><tbody><tr><th>강사</th><th>분야</th><th>경력</th><th>지역</th><th>평점</th><th>플랜</th><th>관리자 메모 <span className="tiny muted">(관리자만 보임)</span></th><th></th></tr>
      {list.map((p) => <tr key={p.id}><td><div className="row" style={{ flexWrap: 'nowrap' }}><Avatar p={p} size={32} /><div><b>{p.name}</b>{p.cert && <> <span className="cert-mark">✔ 인증</span></>}{p.suspended && <span className="badge no">정지</span>}{!p.verified && <span className="badge wait">메일 미확인</span>}<div className="tiny muted">{p.biz === 'biz' ? '사업자' : '비사업자'} · {p.createdAt} 가입</div></div></div></td><td className="small">{p.fields.join(', ')}</td><td className="small">{p.career}</td><td className="small">{p.region}</td><td className="small">{p.score ? `${p.score.avg.toFixed(2)} (${p.score.n})` : '-'}</td>
        <td>{p.pro ? <><span className="badge pro">PRO</span><div className="tiny muted">~{p.proUntil}</div></> : <span className="badge">무료</span>}</td>
        <td><MemoIn p={p} /></td>
        <td><div className="row" style={{ gap: 6 }}><button className="btn sm" onClick={() => prof(p.id)}>보기</button><button className="btn sm" onClick={() => openModal(<ProForm p={p} onDone={reload} />)}>프로 기간</button><button className="btn sm" onClick={() => act(() => api.post(`/api/admin/users/${p.id}/suspend`, { on: !p.suspended }), p.suspended ? '정지를 풀었어요' : '이용을 정지했어요', reload)}>{p.suspended ? '정지 해제' : '정지'}</button></div></td></tr>)}</tbody></table></div></>
}
function MemoIn({ p }) {
  const [v, setV] = useState(p.memo)
  return <input className="in" style={{ minWidth: 160, padding: '6px 9px', fontSize: 13 }} value={v} placeholder="예: 캠프 섭외 1순위" onChange={(e) => setV(e.target.value)} onBlur={() => v !== p.memo && act(() => api.put(`/api/admin/instructors/${p.id}/memo`, { memo: v }), '메모 저장')} />
}
function ProForm({ p, onDone }) {
  const [months, setMonths] = useState(12); const [until, setUntil] = useState(''); const [source, setSource] = useState('promotion'); const [memo, setMemo] = useState('')
  const done = () => { closeModal(); onDone() }
  return <><h2>{p.name} · 프로 기간</h2><p className="small muted">지금: {p.pro ? `프로 ~${p.proUntil}` : '무료'}. 개월 수로 넣으면 남은 기간 뒤에 이어 붙어요.</p>
    <div className="grid g3"><Field label="개월"><select className="in" value={months} onChange={(e) => setMonths(+e.target.value)}>{[1, 3, 6, 12, 24].map((m) => <option key={m} value={m}>{m}개월</option>)}</select></Field>
      <Field label="또는 끝나는 날짜"><input className="in" type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></Field>
      <Field label="구분"><select className="in" value={source} onChange={(e) => setSource(e.target.value)}><option value="promotion">출시 프로모션</option><option value="admin">운영진 부여</option><option value="payment">무통장 입금 확인</option></select></Field></div>
    <Field label="메모"><input className="in" value={memo} onChange={(e) => setMemo(e.target.value)} placeholder="예: 가입 강사 1년 무료" /></Field>
    <div className="row"><button className="btn pri" onClick={() => act(async () => { await api.post(`/api/admin/instructors/${p.id}/pro`, until ? { until, source, memo } : { months, source, memo }); done() }, '프로 기간을 넣었어요')}>프로 기간 넣기</button>
      {p.pro && <button className="btn red" onClick={() => act(async () => { await api.post(`/api/admin/instructors/${p.id}/pro`, { off: true }); done() }, '무료로 바꿨어요')}>지금 무료로 바꾸기</button>}</div></>
}

/* ---------- 공고 관리 ---------- */
export function APosts() {
  const [d, reload, err] = useLoad('/api/admin/postings')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>공고 관리</h1></div><div className="card tbl-wrap"><table className="t"><tbody><tr><th>공고</th><th>학교</th><th>분야</th><th>강의일</th><th>마감</th><th>지원</th><th>상태</th></tr>
    {d.items.map((p) => <tr key={p.id}><td><b style={{ cursor: 'pointer' }} onClick={() => openModal(<PostingInfo p={p} />)}>{p.title}</b><div className="tiny muted">{p.target} · {p.hours}시간 · {p.budget}</div></td><td className="small">{p.school}</td><td className="small"><TrBadge tr={p.tr} /> {p.field}</td><td className="small">{p.date}</td><td className="small">{p.deadline}</td><td>{p.apps}</td>
      <td><button className="btn sm" onClick={() => act(async () => { const r = await api.post(`/api/admin/postings/${p.id}/toggle`); if (r.msg) toast(r.msg) }, '', reload)}>{p.status === 'open' ? '모집 중 → 마감' : '마감 → 다시 모집'}</button></td></tr>)}</tbody></table></div></>
}

/* ---------- 프로그램 의뢰 ---------- */
export function APrograms() {
  const [d, reload, err] = useLoad('/api/admin/programs')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>교육프로그램 의뢰</h1><span className="small muted">여러 강사가 필요한 의뢰 — 플랫폼이 직접 섭외 · 확정·완료되면 정산 목록에 올라가요</span></div>
    {d.items.length ? d.items.map((g) => <div key={g.id} className="card" style={{ marginBottom: 12 }}><div className="row between"><div><b>{g.name}</b> {progBadge(g.status)}<div className="tiny muted">{g.school} · {g.manager} ({g.contact}) · 접수 {g.createdAt}</div></div>
      <select className="in" style={{ width: 'auto' }} value={g.status} onChange={(e) => act(() => api.post(`/api/admin/programs/${g.id}/status`, { status: e.target.value }), '상태를 바꿨어요', reload)}>{d.statuses.map((s) => <option key={s}>{s}</option>)}</select></div>
      <div className="grid g4 small" style={{ marginTop: 10 }}><div><span className="tiny muted">유형</span><br />{g.type}</div><div><span className="tiny muted">일정</span><br />{g.period}</div><div><span className="tiny muted">대상·인원</span><br />{g.target} {g.students || ''}명</div><div><span className="tiny muted">필요 강사</span><br /><b>{g.instructors}명</b></div></div>
      <div className="chips" style={{ marginTop: 8 }}>{g.fields.map((n) => <span key={n} className="chip">{n}</span>)}<span className="chip gray">예산 {g.budget || '미정'}</span></div>{g.memo && <p className="small" style={{ margin: '6px 0 0' }}>{g.memo}</p>}
      <div className="sec" style={{ marginTop: 12 }}><div className="row between"><b className="small">강사 배정 <span className={g.assigned >= g.instructors ? 'badge ok' : 'badge wait'}>{g.assigned}/{g.instructors}명</span></b><span className="tiny muted">추천: 같은 학교급 인증강사 먼저 · 분야·지역 일치 · 평점순</span></div>
        <div className="grid g2" style={{ marginTop: 8, gap: 8 }}>{g.recommend.length ? g.recommend.map((x) => <div key={x.id} className={'assign ' + (x.on ? 'on' : '')}><Avatar p={x} size={32} /><div style={{ flex: 1, minWidth: 0 }}><b className="small" style={{ cursor: 'pointer' }} onClick={() => prof(x.id)}>{x.name}</b> {x.cert && <span className="cert-mark">✔ 인증강사 · 우선 섭외</span>} <span className="tiny muted">★{x.n ? x.avg.toFixed(1) : '-'} · {x.phoneShown ? '☎ ' : ''}{x.contact}</span>{x.memo && <div className="tiny" style={{ color: '#8a5a00' }}>📝 {x.memo}</div>}</div>
          <button className={'btn sm ' + (x.on ? '' : 'pri')} onClick={() => act(() => api.post(`/api/admin/programs/${g.id}/assign`, { instructorId: x.id }), '', reload)}>{x.on ? '배정 해제' : '배정'}</button></div>) : <span className="tiny muted">추천 강사 없음</span>}</div></div></div>)
      : <div className="empty">의뢰가 없어요</div>}</>
}

/* ---------- 정산 ---------- */
export function ASettle() {
  const [d, reload, err] = useLoad('/api/admin/settle')
  const [f, setF] = useState('all')
  if (!d) return <Loading err={err} />
  const all = d.items, list = f === 'all' ? all : all.filter((x) => x.status === f)
  const sum = (fn) => all.reduce((a, x) => a + fn(x), 0)
  const set = (x, body) => act(() => api.put('/api/admin/settle/' + x.id, body), '', reload)
  return <><div className="page-title"><div><h1>정산 관리</h1><div className="small muted">수수료 {d.feeRate}% (최소 {won(d.feeMin)}, 강사료를 넘지 않음) · <Link to="/a/settings">설정에서 변경</Link> · 사이트는 기록만 하고 실제 입금·지급·원천징수는 회사 회계에서 처리해요</div></div><a className="btn sm" href="/api/admin/settle.csv">⬇ 정산 내역 엑셀(CSV)</a></div>
    <div className="grid g4" style={{ marginBottom: 14 }}><div className="stat"><span className="small muted">총 강사료(거래액)</span><b>{won(sum((x) => x.amount || 0))}</b></div><div className="stat"><span className="small muted">수수료 수익</span><b style={{ color: 'var(--pri)' }}>{won(sum((x) => x.fee))}</b></div><div className="stat"><span className="small muted">강사 지급 예정</span><b>{won(sum((x) => x.status !== '강사 지급 완료' ? (x.pay || 0) : 0))}</b></div><div className="stat"><span className="small muted">세금계산서 미발행</span><b style={{ color: 'var(--red)' }}>{all.filter((x) => x.amount && !x.invoice).length}건</b></div></div>
    <div className="tabs">{['all', ...d.statuses].map((k) => <button key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{k === 'all' ? '전체' : k} {k === 'all' ? all.length : all.filter((x) => x.status === k).length}</button>)}</div>
    {list.length ? <><div className="card tbl-wrap"><table className="t"><tbody><tr><th>구분</th><th>학교 · 강의</th><th>강사</th><th>강사료(원)</th><th>수수료</th><th>강사 지급액</th><th>세금계산서</th><th>상태</th><th>메모</th></tr>
      {list.map((x) => <tr key={x.id}><td><span className={'badge ' + (x.type === '공고' ? 'blue' : 'pro')}>{x.type}</span></td><td><b className="small">{x.school}</b><div className="tiny muted">{x.title} · {x.date}</div></td><td className="small">{x.who}{x.biz && <div className="tiny muted">{x.biz === 'biz' ? '사업자' : '비사업자'}</div>}</td>
        <td><input className="in" type="number" step="10000" style={{ width: 120, padding: '6px 8px' }} defaultValue={x.amount ?? ''} placeholder="0" onBlur={(e) => String(e.target.value) !== String(x.amount ?? '') && set(x, { amount: e.target.value })} /></td><td className="small nw">{x.amount ? won(x.fee) : '-'}</td><td className="small nw"><b>{x.amount ? won(x.pay) : '-'}</b></td>
        <td><input type="checkbox" checked={x.invoice} onChange={(e) => set(x, { invoice: e.target.checked })} style={{ accentColor: 'var(--pri)', width: 18, height: 18 }} /></td>
        <td><select className="in" style={{ width: 'auto', padding: '6px 8px', fontSize: 13 }} value={x.status} onChange={(e) => set(x, { status: e.target.value })}>{d.statuses.map((s) => <option key={s}>{s}</option>)}</select></td>
        <td><input className="in" style={{ minWidth: 120, padding: '6px 8px', fontSize: 13 }} defaultValue={x.memo} onBlur={(e) => e.target.value !== x.memo && set(x, { memo: e.target.value })} /></td></tr>)}</tbody></table></div>
      <p className="tiny muted">섭외 확정된 공고와 '확정·완료' 상태의 섭외 대행 의뢰가 자동으로 올라와요. 비사업자 강사의 원천징수에 필요한 정보는 세무 확인 뒤 정산 때 따로 받아요.</p></> : <div className="empty">정산할 건이 없어요</div>}</>
}

/* ---------- 기사 ---------- */
export function AArticles() {
  const [d, reload, err] = useLoad('/api/admin/articles')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>기사 게재 요청</h1></div>
    {d.items.length ? d.items.map((a) => <ArtCard key={a.id} a={a} reload={reload} />) : <div className="empty">요청이 없어요</div>}</>
}
function ArtCard({ a, reload }) {
  const [t, setT] = useState(''); const [u, setU] = useState('')
  return <div className="card" style={{ marginBottom: 12 }}><div className="row between"><div><b>{a.school} · {a.topic}</b> {a.status === '게재완료' ? <span className="badge ok">게재 완료</span> : <span className="badge wait">검토 대기</span>} <div className="tiny muted">강사 {a.inst}{a.company ? ` (${a.company})` : ' (회사 없음)'} · {a.date} · {a.region} · {a.target} · {a.hours}시간{a.principal ? ` · 교장 ${a.principal}` : ''}</div></div></div>
    <p className="small" style={{ whiteSpace: 'pre-wrap' }}>{a.summary}</p>
    <div className="thumbs">{a.photos.map((s, i) => <a key={i} href={s} target="_blank" rel="noopener noreferrer" title={a.captions[i]}><img src={s} alt={a.captions[i] || ''} /></a>)}</div>
    {a.captions.length > 0 && <ol className="tiny muted" style={{ margin: '6px 0 0', paddingLeft: 18 }}>{a.captions.map((c, i) => <li key={i}>{c}</li>)}</ol>}
    {a.press && <details className="sec" style={{ marginTop: 12 }} open={a.status === '요청'}><summary className="small" style={{ cursor: 'pointer' }}><b>📰 강사가 보낸 학교 보도자료 초안</b> <span className="tiny muted">기사 작성에 바로 쓰세요</span></summary>
      <textarea className="in" style={{ minHeight: 240, marginTop: 8 }} readOnly value={a.press} /><button className="btn sm" style={{ marginTop: 6 }} onClick={() => copyText(a.press)}>보도자료 초안 복사</button></details>}
    {a.status === '요청' ? <div className="row" style={{ marginTop: 12 }}><input className="in" placeholder="게재된 기사 제목" style={{ maxWidth: 320 }} value={t} onChange={(e) => setT(e.target.value)} /><input className="in" placeholder="특성화고신문 기사 주소 (https://...)" style={{ maxWidth: 320 }} value={u} onChange={(e) => setU(e.target.value)} />
      <button className="btn sm pri" onClick={() => act(() => api.post(`/api/admin/articles/${a.id}/publish`, { title: t, url: u }), '게재 완료로 바꿨어요 (강사님께 메일)', reload)}>게재 완료 처리</button></div> : a.url && <NewsLink a={{ ...a, title: a.title }} />}</div>
}

/* ---------- 건의·문의 ---------- */
const REPLY_TPL = [['감사 인사', '소중한 의견 남겨주셔서 감사합니다! 꼼꼼히 확인하고 더 좋은 서비스로 보답하겠습니다.'], ['반영 예정', '좋은 의견 감사합니다. 말씀하신 내용은 다음 업데이트에 반영할 예정이에요. 반영되면 공지로 알려드릴게요.'], ['확인 중', '불편을 드려 죄송합니다. 현재 원인을 확인하고 있으며, 확인되는 대로 이 글에 다시 답변드리겠습니다.'], ['사용법 안내', '문의 주셔서 감사합니다. 해당 기능은 왼쪽 메뉴에서 이용하실 수 있어요. 추가로 궁금한 점은 언제든 남겨주세요.'], ['전화 상담', '자세한 안내를 위해 담당자가 등록된 연락처로 연락드리겠습니다. 조금만 기다려주세요.']]
export function AInquiries() {
  const [d, reload, err] = useLoad('/api/admin/inquiries')
  const [f, setF] = useState('all')
  if (!d) return <Loading err={err} />
  const list = f === 'all' ? d.items : d.items.filter((q) => q.role === f)
  return <><div className="page-title"><h1>건의·문의함</h1><span className="small muted">선생님·강사가 보낸 개선사항·건의사항·문의사항 · 답변하면 메일로도 알려드려요</span></div>
    <div className="tabs">{[['all', '전체'], ['teacher', '선생님'], ['instructor', '강사']].map(([k, l]) => <button key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{l}</button>)}</div>
    {list.length ? list.map((q) => <InqCard key={q.id} q={q} reload={reload} />) : <div className="empty">받은 글이 없어요</div>}</>
}
function InqCard({ q, reload }) {
  const [r, setR] = useState(q.reply)
  return <div className="card" style={{ marginBottom: 12 }}><div className="row between"><div><span className={'badge ' + (q.role === 'teacher' ? 'ok' : 'pro')}>{q.role === 'teacher' ? '선생님' : '강사'}</span> <span className={'badge ' + (q.type === '멤버십 신청' ? 'pro' : 'blue')}>{q.type}</span> <b>{q.title}</b><div className="tiny muted">{q.who} · {q.date}{q.type === '멤버십 신청' && <> · <Link to="/a/inst">강사 관리에서 프로 기간 넣기 →</Link></>}</div></div>
    <select className="in" style={{ width: 'auto' }} value={q.status} onChange={(e) => act(() => api.post('/api/admin/inquiries/' + q.id, { status: e.target.value }), '', reload)}>{['접수', '검토중', '답변완료'].map((s) => <option key={s}>{s}</option>)}</select></div>
    <p className="small" style={{ whiteSpace: 'pre-wrap' }}>{q.body}</p>
    <div className="chips" style={{ marginBottom: 6 }}>{REPLY_TPL.map((t) => <button key={t[0]} className="btn sm" style={{ padding: '3px 10px', fontSize: 12 }} onClick={() => setR((r ? r + '\n' : '') + t[1])}>{t[0]}</button>)}</div>
    <div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><textarea className="in" style={{ minHeight: 60 }} placeholder="답변을 입력하세요 (위 버튼으로 자주 쓰는 답변 넣기)" value={r} onChange={(e) => setR(e.target.value)} /><button className="btn sm pri" onClick={() => act(() => api.post('/api/admin/inquiries/' + q.id, { reply: r }), '답변을 등록했어요', reload)}>답변 등록</button></div></div>
}

/* ---------- 공지 ---------- */
const TGT = { all: '전체', teacher: '선생님', instructor: '강사' }
function NoticeForm({ onDone }) {
  const [f, setF] = useState({ target: 'all', title: '', body: '', pinned: false })
  return <><h2>새 공지</h2><Field label="보낼 대상"><select className="in" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })}><option value="all">전체</option><option value="teacher">선생님만</option><option value="instructor">강사만</option></select></Field>
    <Field label="제목" req><input className="in" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field><Field label="내용" req><textarea className="in" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
    <label className="row small" style={{ gap: 6, marginBottom: 14 }}><input type="checkbox" checked={f.pinned} onChange={(e) => setF({ ...f, pinned: e.target.checked })} /> 상단 고정</label>
    <button className="btn pri" onClick={() => act(async () => { await api.post('/api/admin/notices', f); closeModal(); onDone && onDone() }, `${TGT[f.target]} 대상으로 공지를 올렸어요`)}>게시</button></>
}
export function ANotice() {
  const [d, reload, err] = useLoad('/api/admin/notices')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>공지사항</h1><button className="btn pri" onClick={() => openModal(<NoticeForm onDone={reload} />)}>+ 새 공지</button></div>
    <div className="banner info small">여기서 쓴 공지는 선생님 홈·강사 프로필 화면 맨 위에 바로 떠요(최근·고정 2개). 대상(전체·선생님·강사)을 골라 보낼 수 있어요.</div>
    {d.items.length ? d.items.map((n) => <div key={n.id} className="card" style={{ marginBottom: 10 }}><div className="row between"><div><span className="badge blue">{TGT[n.target]}</span> {n.pinned && <span className="badge pro">상단 고정</span>} <b>{n.title}</b><div className="tiny muted">{n.date}</div></div>
      <div className="row" style={{ gap: 6 }}><button className="btn sm" onClick={() => act(() => api.post(`/api/admin/notices/${n.id}/pin`), '', reload)}>{n.pinned ? '고정 해제' : '상단 고정'}</button><button className="btn sm red" onClick={() => { if (window.confirm('이 공지를 지울까요? 되돌릴 수 없어요.')) act(() => api.del('/api/admin/notices/' + n.id), '삭제했어요', reload) }}>삭제</button></div></div><p className="small" style={{ margin: '8px 0 0', whiteSpace: 'pre-wrap' }}>{n.body}</p></div>) : <div className="empty">공지가 없어요</div>}</>
}

/* ---------- 후기 ---------- */
export function AReviews() {
  const [d, reload, err] = useLoad('/api/admin/reviews')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>후기 전체</h1><span className="small muted">{d.total}건 · 강사에게 비공개 · 최근 300건</span></div>
    {d.items.map((r) => <div key={r.id} style={{ opacity: r.hidden ? 0.55 : 1 }}><div className="row between small" style={{ marginBottom: 4 }}><span><b style={{ cursor: 'pointer' }} onClick={() => prof(r.instructorId)}>{r.instructor}</b> ← {r.teacher} 선생님 {r.hidden && <span className="badge no">숨김</span>}</span>
      <button className="btn sm" onClick={() => act(() => api.post(`/api/admin/reviews/${r.id}/hide`, { hidden: !r.hidden }), r.hidden ? '다시 보이게 했어요' : '숨겼어요 (평점 계산에서도 빠져요)', reload)}>{r.hidden ? '숨김 해제' : '부적절 후기 숨기기'}</button></div><RevCard r={r} /></div>)}</>
}

/* ---------- 설정 ---------- */
export function ASettings() {
  const { reload: reloadBoot, me } = useApp()
  const [d, reload, err] = useLoad('/api/admin/settings')
  const [v, setV] = useState(null)
  const [fl, setFl] = useState([])
  const [nf, setNf] = useState({ name: '', track: 'mid' })
  const [inv, setInv] = useState({ email: '', name: '', ceo: false })
  const [busy, run] = useBusy()
  const [audit] = useLoad('/api/admin/audit')
  useEffect(() => { if (d) { setV(JSON.parse(JSON.stringify(d.values))); setFl(d.fields.map((f) => ({ ...f }))) } }, [d])
  if (!d || !v) return <Loading err={err} />
  const R = v.cert_rule, L = v.limits, O = v.operator
  const setR = (k, x) => setV({ ...v, cert_rule: { ...R, [k]: x } })
  const setL = (k, x) => setV({ ...v, limits: { ...L, [k]: x } })
  const setO = (k, x) => setV({ ...v, operator: { ...O, [k]: x } })
  const num = (val, set, props = {}) => <input className="in" type="number" value={val} onChange={(e) => set(e.target.value)} {...props} />
  const save = () => run(async () => {
    const changed = fl.filter((f) => d.fields.find((o) => o.id === f.id)?.name !== f.name)
    const { edu_domains, ...values } = v // eslint-disable-line no-unused-vars -- 교육청 메일 자동 인증을 없애 더는 보내지 않는다
    await api.put('/api/admin/settings', { values, fields: changed })
    toast('저장했어요'); reload(); reloadBoot()
  })
  const OPF = [['company', '회사(운영자) 이름'], ['ceo', '대표자'], ['bizNo', '사업자등록번호'], ['mailOrderNo', '통신판매업 신고번호'], ['address', '주소'], ['phone', '고객 문의 전화'], ['email', '고객 문의 메일'], ['privacyOfficer', '개인정보 보호책임자'], ['privacyEmail', '보호책임자 연락처']]
  return <><div className="page-title"><h1>설정</h1><button className="btn pri" disabled={busy} onClick={save}>저장</button></div>
    <div className="card"><h3>전문분야 ({fl.length}개)</h3><p className="small muted">강사는 중학교·직업계고 탭마다 이 목록과 직접 입력한 기타 분야를 합쳐 최대 {L.maxFields}개를 골라요. 이름을 고치면 전체 화면에 바로 반영돼요. 이미 강사가 고른 분야가 있어서 삭제 대신 이름 변경·추가만 할 수 있어요.</p>
      {['mid', 'voc'].map((tr) => <div key={tr}><h4 style={{ margin: '14px 0 8px' }}>{TRACK_IC[tr]} {TRACKS[tr]}용 분야 ({fl.filter((f) => f.tr === tr).length}개)</h4><div className="grid g3">{fl.filter((f) => f.tr === tr).map((f) => <input key={f.id} className="in" value={f.name} onChange={(e) => setFl(fl.map((x) => x.id === f.id ? { ...x, name: e.target.value } : x))} />)}</div></div>)}
      <div className="row" style={{ margin: '10px 0' }}><select className="in" style={{ maxWidth: 130 }} value={nf.track} onChange={(e) => setNf({ ...nf, track: e.target.value })}><option value="mid">중학교용</option><option value="voc">직업계고용</option></select><input className="in" placeholder="새 분야 이름" style={{ maxWidth: 280 }} value={nf.name} onChange={(e) => setNf({ ...nf, name: e.target.value })} /><button className="btn sm" onClick={() => act(async () => { await api.post('/api/admin/fields', nf); setNf({ ...nf, name: '' }) }, '분야를 추가했어요', () => { reload(); reloadBoot() })}>+ 분야 추가</button></div>
      <div className="sec"><h4 style={{ margin: '0 0 4px' }}>✏️ 강사가 직접 입력한 분야 (기타) {d.etc.length}개</h4><p className="tiny muted" style={{ margin: '0 0 8px' }}>여러 강사가 쓰는 분야는 정식 분야로 추가하세요. 추가하면 그 강사들의 기타 분야·교육계획서가 정식 분야로 바뀌고, 선생님 분야 목록에도 나와요.</p>
        {d.etc.length ? <div className="tbl-wrap"><table className="t"><tbody><tr><th>학교급</th><th>분야 이름</th><th>쓰는 강사</th><th></th></tr>{d.etc.map((x) => <tr key={x.tr + x.name}><td><TrBadge tr={x.tr} /></td><td><b>{x.name}</b></td><td className="small">{x.people.length}명 · {x.people.join(', ')}</td><td><button className="btn sm" onClick={() => act(() => api.post('/api/admin/fields/promote', { track: x.tr, name: x.name }), `'${x.name}'을(를) 정식 분야로 추가했어요`, () => { reload(); reloadBoot() })}>정식 분야로 추가</button></td></tr>)}</tbody></table></div> : <div className="empty small">아직 없어요</div>}</div>

      <h3 className="sec" style={{ marginTop: 8 }}>인증강사 심사 기준</h3>
      <div className="grid g4"><Field label="추천 인원 (명)">{num(R.target, (x) => setR('target', x), { min: 3 })}</Field><Field label="인증 기준 점수 (10점 만점)">{num(R.pass, (x) => setR('pass', x), { min: 1, max: 10, step: 0.1 })}</Field>
        <Field label="한 학교 최대 반영 (명)" help="0이면 제한 없음">{num(R.schoolCap, (x) => setR('schoolCap', x), { min: 0 })}</Field><Field label="의견 최소 글자 수">{num(R.minOpinion, (x) => setR('minOpinion', x), { min: 0 })}</Field>
        <Field label="심사 기간 (일)">{num(R.days, (x) => setR('days', x), { min: 1 })}</Field><Field label="보류 후 재도전 (일)">{num(R.cooldown, (x) => setR('cooldown', x), { min: 0 })}</Field>
        <Field label="추천 선생님 최소 경력 (년)" help="업무 경력 · 0이면 인증 교사 누구나">{num(R.minYears, (x) => setR('minYears', x), { min: 0 })}</Field>
        <div className="f"><b className="small" style={{ display: 'block', marginBottom: 6 }}>점수 계산</b><Chk on={R.trim} onChange={(x) => setR('trim', x)}>최고·최저 10%씩 빼고 평균</Chk></div></div>
      <div className="row"><Chk on={v.show_camp_cert_line} onChange={(x) => setV({ ...v, show_camp_cert_line: x })}>캠프 의뢰 화면에 "{R.pass}점 이상 인증강사를 우선 섭외" 문구 보이기</Chk><span className="tiny muted">인증강사가 적은 초기에는 끄세요(11장 9번)</span></div>

      <h3 className="sec" style={{ marginTop: 14 }}>정산 수수료</h3><div className="row"><Field label="수수료율 (%)">{num(v.fee_rate, (x) => setV({ ...v, fee_rate: x }), { min: 0, max: 100, style: { maxWidth: 120 } })}</Field><Field label="최소 공제금액 (원)">{num(v.fee_min, (x) => setV({ ...v, fee_min: x }), { min: 0, step: 1000, style: { maxWidth: 160 } })}</Field></div>
      <div className="help" style={{ marginBottom: 14 }}>수수료 = max(강사료 × 수수료율, 최소 공제금액), 단 강사료를 넘지 않아요.</div>

      <h3 className="sec" style={{ marginTop: 8 }}>무료·프로 한도</h3>
      <div className="grid g4"><Field label="무료 강사 월 지원 수">{num(L.freeAppsPerMonth, (x) => setL('freeAppsPerMonth', x), { min: 0 })}</Field><Field label="프로 현장 영상 최대">{num(L.proVideos, (x) => setL('proVideos', x), { min: 1, max: 10 })}</Field>
        <Field label="기사 신청 월 한도 · 프로">{num(L.articlesPro, (x) => setL('articlesPro', x), { min: 0 })}</Field><Field label="기사 신청 월 한도 · 무료">{num(L.articlesFree, (x) => setL('articlesFree', x), { min: 0 })}</Field>
        <Field label="학교급마다 최대 분야 수">{num(L.maxFields, (x) => setL('maxFields', x), { min: 1, max: 10 })}</Field>
        <Field label="베스트 TOP 5 최소 후기 건수">{num(v.min_reviews, (x) => setV({ ...v, min_reviews: x }), { min: 1 })}</Field>
        <Field label="교사 서류 보관 (승인 후 일)">{num(v.doc_keep_days, (x) => setV({ ...v, doc_keep_days: x }), { min: 7 })}</Field></div>
      <Field label="멤버십 화면 프로모션 안내" help="비우면 안 보여요"><input className="in" value={v.promo_text || ''} onChange={(e) => setV({ ...v, promo_text: e.target.value })} /></Field>

      <h3 className="sec" style={{ marginTop: 14 }}>운영자 정보 <span className="tiny muted" style={{ fontWeight: 400 }}>바닥글·이용약관·개인정보처리방침에 보여요</span></h3>
      <div className="grid g3">{OPF.map(([k, l]) => <Field key={k} label={l}><input className="in" value={O[k] || ''} onChange={(e) => setO(k, e.target.value)} /></Field>)}</div>
      <div className="row" style={{ marginTop: 14 }}><button className="btn pri" disabled={busy} onClick={save}>저장</button></div></div>

    <div className="card" style={{ marginTop: 16 }}><h3 style={{ marginTop: 0 }}>관리자 계정</h3><p className="small muted">관리자 가입 화면은 없어요. 대표 권한 관리자가 초대하면, 초대받은 사람이 메일 링크에서 비밀번호와 2단계 인증(OTP)을 설정해요.</p>
      <div className="tbl-wrap"><table className="t"><tbody><tr><th>이름</th><th>이메일</th><th>권한</th><th>상태</th><th>마지막 접속</th><th></th></tr>{d.admins.map((a) => <tr key={a.id}><td>{a.name}</td><td className="small">{a.email}</td><td>{a.ceo ? <span className="badge pro">대표</span> : <span className="badge">관리자</span>}</td><td>{a.suspended ? <span className="badge no">정지</span> : a.active ? <span className="badge ok">사용 중</span> : <span className="badge wait">초대 대기</span>}</td><td className="tiny muted">{a.lastLogin}</td>
        <td>{d.isCeo && a.id !== me.id && <button className="btn sm" onClick={() => act(() => api.post(`/api/admin/admins/${a.id}/suspend`, { on: !a.suspended }), '', reload)}>{a.suspended ? '정지 해제' : '정지'}</button>}</td></tr>)}</tbody></table></div>
      {d.isCeo && <div className="row" style={{ marginTop: 10 }}><input className="in" style={{ maxWidth: 240 }} placeholder="초대할 이메일" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} /><input className="in" style={{ maxWidth: 160 }} placeholder="이름" value={inv.name} onChange={(e) => setInv({ ...inv, name: e.target.value })} /><Chk on={inv.ceo} onChange={(x) => setInv({ ...inv, ceo: x })}>대표 권한</Chk>
        <button className="btn sm pri" onClick={() => act(async () => { const r = await api.post('/api/admin/admins/invite', inv); setInv({ email: '', name: '', ceo: false }); if (r.link) openModal(<><h3>개발용 초대 링크</h3><a href={r.link}>{r.link}</a></>) }, '초대 메일을 보냈어요', reload)}>초대</button></div>}</div>

    <div className="card" style={{ marginTop: 16 }}><h3 style={{ marginTop: 0 }}>관리자 행동 기록 <span className="tiny muted" style={{ fontWeight: 400 }}>최근 200건 · 1년 보관</span></h3>
      {audit?.items.length ? <div className="tbl-wrap" style={{ maxHeight: 360, overflow: 'auto' }}><table className="t"><tbody><tr><th>때</th><th>누가</th><th>무엇을</th><th>대상</th></tr>{audit.items.map((x, i) => <tr key={i}><td className="tiny nw">{x.at}</td><td className="small">{x.who}</td><td className="small">{x.action}</td><td className="tiny muted">{x.target}</td></tr>)}</tbody></table></div> : <div className="empty small">아직 기록이 없어요</div>}</div></>
}

/* ---------- 운영 점검 (명세서 9장: 오류 알림·접속 통계·메일 도달·백업) ---------- */
const ROLE_KO = { teacher: '선생님', instructor: '강사', admin: '관리자', guest: '로그인 전' }
export function AOps() {
  const [d, reload, err] = useLoad('/api/admin/ops')
  const [to, setTo] = useState('')
  const [res, setRes] = useState(null)
  const [open, setOpen] = useState(null)
  const [busy, run] = useBusy()
  if (!d) return <Loading err={err} />
  const T = d.traffic, max = Math.max(1, ...T.days.map((x) => x.views))
  const sum = (k) => T.days.slice(-7).reduce((a, x) => a + x[k], 0)
  const openErr = d.errors.filter((e) => !e.resolved)
  return <><div className="page-title"><div><h1>운영 점검</h1><div className="small muted">접속 통계 · 서버 오류 · 메일 도달 · 백업 상태 ({d.env === 'production' ? '운영 서버' : d.env + ' 서버'})</div></div></div>
    <div className="grid g4" style={{ marginBottom: 14 }}>
      <div className="stat"><span className="small muted">최근 7일 방문자</span><b>{sum('visitors')}명</b><span className="tiny muted">하루 단위로 센 합</span></div>
      <div className="stat"><span className="small muted">최근 7일 화면 조회</span><b>{sum('views')}회</b></div>
      <div className="stat"><span className="small muted">최근 7일 가입</span><b>{sum('signups')}명</b></div>
      <div className="stat"><span className="small muted">해결 안 된 오류</span><b style={{ color: openErr.length ? 'var(--red)' : undefined }}>{openErr.length}건</b><span className="tiny muted">새 오류는 관리자 메일로 와요</span></div></div>
    <div className="card" style={{ marginBottom: 14 }}><div className="row between"><h3 style={{ margin: 0 }}>접속 통계 (최근 14일)</h3><span className="tiny muted">이름·IP 없이 브라우저마다 무작위 값으로만 세요</span></div>
      <div className="wchart" style={{ marginTop: 14 }}>{T.days.map((x, i) => <div key={x.day} className={'wcol ' + (i === T.days.length - 1 ? 'now' : '')} title={`${x.day}: 조회 ${x.views} · 방문자 ${x.visitors} · 가입 ${x.signups}`}><div className="wa"><span className="wv">{x.visitors}</span><i style={{ height: x.views / max * 80 + '%' }} /></div><span className="wl">{x.day.slice(5)}</span></div>)}</div>
      <div className="tiny muted" style={{ marginTop: 6 }}>막대 = 화면 조회 수, 숫자 = 방문자 수</div>
      <div className="grid g2" style={{ marginTop: 14, alignItems: 'start' }}>
        <div><b className="small">최근 7일 많이 본 화면</b>{T.top.length ? T.top.map((x) => <div key={x.path} className="hrow"><span className="nw" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{x.path}</span><div className="bar"><i style={{ width: x.views / T.top[0].views * 100 + '%' }} /></div><b>{x.views}</b></div>) : <p className="small muted">아직 기록이 없어요</p>}</div>
        <div><b className="small">최근 7일 방문자 (역할별)</b>{Object.keys(T.byRole).length ? Object.entries(T.byRole).map(([k, v]) => <div key={k} className="hrow"><span>{ROLE_KO[k] || k}</span><div className="bar"><i style={{ width: v / Math.max(...Object.values(T.byRole)) * 100 + '%' }} /></div><b>{v}</b></div>) : <p className="small muted">아직 기록이 없어요</p>}</div></div></div>

    <div className="card" style={{ marginBottom: 14 }}><h3 style={{ marginTop: 0 }}>서버·화면 오류</h3>
      {d.errors.length ? <div className="tbl-wrap"><table className="t"><tbody><tr><th>종류</th><th>어디서</th><th>내용</th><th>횟수</th><th>처음 · 마지막</th><th></th></tr>
        {d.errors.map((e) => <React.Fragment key={e.id}><tr style={{ opacity: e.resolved ? 0.5 : 1 }}><td><span className={'badge ' + (e.kind === 'server' ? 'no' : 'wait')}>{e.kind === 'server' ? '서버' : '화면'}</span></td><td className="small">{e.method} {e.path}</td><td className="small" style={{ maxWidth: 340, cursor: 'pointer' }} onClick={() => setOpen(open === e.id ? null : e.id)}>{e.message} <span className="tiny muted">{open === e.id ? '접기' : '자세히'}</span></td><td>{e.count}</td><td className="tiny muted nw">{e.first} · {e.last}</td>
          <td><button className="btn sm" onClick={() => act(() => api.post(`/api/admin/errors/${e.id}/resolve`), '', reload)}>{e.resolved ? '다시 열기' : '해결함'}</button></td></tr>
          {open === e.id && <tr><td colSpan={6}><pre className="tiny" style={{ whiteSpace: 'pre-wrap', margin: 0, maxHeight: 300, overflow: 'auto' }}>{e.trace || '(자세한 기록 없음)'}</pre></td></tr>}</React.Fragment>)}</tbody></table></div> : <div className="empty small">오류가 없어요</div>}</div>

    <div className="card" style={{ marginBottom: 14 }}><h3 style={{ marginTop: 0 }}>메일 도달 확인</h3>
      <p className="small muted" style={{ marginTop: -4 }}>보내는 주소 {d.mailFrom} · {d.smtp ? '메일 서버 연결됨' : '메일 서버 연결 안 됨'}. 교육청 메일(go.kr)은 스팸 차단이 엄격해요. 출시 전에 여러 교육청 메일로 시험 메일을 보내 <b>받은편지함에 오는지(스팸함 아닌지)</b> 확인해주세요(명세서 검수 기준: 3곳 이상).</p>
      <div className="row"><input className="in" style={{ maxWidth: 300 }} placeholder="받을 주소 (예: 선생님@goe.go.kr)" value={to} onChange={(e) => setTo(e.target.value)} />
        <button className="btn pri" disabled={busy} onClick={() => run(async () => { const r = await api.post('/api/admin/mail-test', { to }); setRes(r); reload() })}>시험 메일 보내기</button>
        {res && <span className={'small ' + (res.status === 'sent' ? '' : '')} style={{ color: res.status === 'sent' ? 'var(--pri)' : 'var(--red)' }}>{res.status === 'sent' ? '메일 서버가 받아서 보냈어요. 받은편지함·스팸함을 확인해주세요.' : `보내지 못했어요: ${res.error || res.status}`}</span>}</div>
      <details style={{ marginTop: 12 }}><summary className="small" style={{ cursor: 'pointer', fontWeight: 700 }}>최근 보낸 메일 {d.mails.length}건</summary>
        <div className="tbl-wrap" style={{ marginTop: 8, maxHeight: 360, overflow: 'auto' }}><table className="t"><tbody><tr><th>때</th><th>받는 사람</th><th>제목</th><th>결과</th></tr>
          {d.mails.map((m, i) => <tr key={i}><td className="tiny nw">{m.at}</td><td className="small">{m.to}</td><td className="small">{m.subject}</td><td className="small">{{ sent: '보냄', logged: '기록만', failed: '실패', skipped: '안 보냄(수신 거부)', queued: '보내는 중' }[m.status] || m.status}{m.error && <div className="tiny" style={{ color: 'var(--red)' }}>{m.error}</div>}</td></tr>)}</tbody></table></div>
        <p className="tiny muted">'보냄'은 우리 메일 서버가 받아 보냈다는 뜻이에요. 받는 쪽에서 반송되면 보낸 주소({d.mailFrom}) 메일함으로 반송 메일이 와요.</p></details></div>

    <div className="card"><h3 style={{ marginTop: 0 }}>DB 백업</h3>
      <p className="small" style={{ margin: 0 }}>매일 아침 7시 자동 백업 · 30일 보관 · 지금 {d.backup.count}개{d.backup.last ? ` · 마지막 ${d.backup.lastAt}` : ''}</p>
      <p className="small" style={{ margin: '4px 0 0' }}>서버 밖 사본(회사 메인 서버): {d.backup.offsiteAt ? <b style={{ color: 'var(--pri)' }}>{d.backup.offsiteAt} 복사됨</b> : <span style={{ color: 'var(--red)' }}>아직 없음</span>}</p></div></>
}
