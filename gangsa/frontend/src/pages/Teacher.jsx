import React, { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, openFile, qs } from '../api.js'
import {
  Avatar, CertBadge, CertMark, Chk, Empty, Field, Icon, Loading, MarkBadge, MarkHelpBody, MarkQ, Pro, Stars, TRACKS, TRACK_ICON, TrBadge, closeModal, copyText, dlabel, errToast,
  openModal, pbar, progBadge, toast, useApp, useBusy, useLoad,
} from '../ui.jsx'
import { RevCard, openProfile } from './Profile.jsx'

const useT = () => { const a = useApp(); return { ...a, t: a.me.teacher, tr: a.me.teacher.track, verified: a.me.teacher.verify === 'approved' } }
const trFields = (fields, tr) => fields.filter((f) => f.tr === tr)

export function VerifyBanner() {
  const { t } = useT()
  if (t.verify === 'approved') return null
  return <div className="banner wait"><b>교사 인증 {t.verify === 'rejected' ? '반려' : '대기 중'}</b> — {t.verify === 'rejected' ? <>교사인증코드 발급을 신청해주세요.{t.rejectReason ? ` (사유: ${t.rejectReason})` : ''} <Link to="/teacher-code">발급 신청하기</Link> ·</> : '관리자가 인증을 확인하고 있어요.'} 인증 전에는 평점·후기·연락처 열람과 공고 등록이 제한돼요. <Link to="/t/me">내 정보에서 확인</Link></div>
}

// 인증 방법 이름. 모르는 값이 와도 화면이 깨지지 않게 '-'
export const VERIFY_METHOD = { code: '교사인증코드', email: '교육청 메일 인증 (이전 방식)', doc: '서류 인증 (이전 방식)' }
export const methodName = (m) => VERIFY_METHOD[m] || '-'

export function NoticeBar({ list }) {
  return (list || []).map((n) => <div key={n.id} className="notice"><span className="notice-tag">📢 공지</span><div style={{ flex: 1 }}><b>{n.title}</b> <span className="small" style={{ whiteSpace: 'pre-wrap' }}>{n.body}</span></div><span className="tiny muted">{n.date}</span></div>)
}

export function PressNote() {
  return <div className="press"><div className="press-ic">📰</div><div><b className="press-h">강의 끝나고 강사님께 딱 한마디만 건네주세요.</b>
    <div className="press-q">“강사님~ 오늘 수업 내용이랑 사진을 '강사잇다' 사이트의 <u>특성화고신문 기사 신청</u>에 올려주시면 감사드리겠습니다.”</div>
    <p className="small" style={{ marginTop: 10 }}>🙏 강사님께 <b>의무는 아니에요.</b> 그래서 더더욱 기분 좋은 한마디가 통해요. <b>"오늘 수업 정말 좋았어요!"</b>로 시작하시면 성공률 200% 😉</p>
    <p className="small" style={{ marginTop: 6 }}>강사님이 장소·주제·대상·시간·현장 사진만 간단히 올려주시면, <span className="hl">한 달에 12만 명이 찾아보는 특성화고신문</span>에 우리 학교 교육활동이 기사로 실려요. 보도자료 쓰느라 야근하실 필요 없이, 학교 홍보도 실적 자료도 한 번에 챙기세요.</p>
    <div className="photo-tip"><b>📸 선생님, 사진 한 장만 부탁드려도 될까요?</b>
      <p>기사에는 현장 사진이 꼭 들어가는데, 강사님은 수업하느라 셀카가 불가능하거든요 😅 수업 중에 <b>선생님이 한 컷 찍어서 강사님께 전달</b>하며 부탁하시면 기사가 훨씬 빨리, 예쁘게 나와요.</p>
      <div className="pt-grid"><div><span>🙅</span><b>학생 얼굴은 NO</b><em>뒷모습만 나오게 찍어주세요</em></div><div><span>🏫</span><b>교실 뒤에서 넓게</b><em>강사님과 학생들이 한 화면에 담기게</em></div>
        <div><svg width="30" height="20" viewBox="0 0 30 20" style={{ display: 'block', margin: '2px 0 3px' }}><rect x="1" y="1" width="28" height="18" rx="4" fill="#2b3442" /><rect x="5" y="3.5" width="20" height="13" rx="1.5" fill="#bfe3d6" /><circle cx="27" cy="10" r="1" fill="#8a94a3" /><path d="M7 15l5-6 4 4 3-3 4 5z" fill="#146b54" /><circle cx="20" cy="7" r="1.6" fill="#f2a93b" /></svg><b>가로로 한 컷</b><em>수업 분위기가 보이는 전체 모습이면 충분해요</em></div></div></div></div></div>
}

function TrustCard({ tr }) {
  const { settings } = useApp(); const r = settings.rule, T_ = TRACKS[tr]
  const item = (ic, title, body) => <div><div className="trust-ih"><span className="trust-ic"><Icon name={ic} size={18} /></span><b>{title}</b></div><p>{body}</p></div>
  return <div className="trust"><div className="trust-h"><span className="trust-hic"><Icon name="shield" size={20} /></span><span>강사잇다는 <b>현장 선생님들이 직접 검증한 강사님들</b>이 모인 곳이에요</span></div>
    <p className="trust-p">강사잇다의 강사님은 광고나 자기소개만으로 추천되지 않아요. 학교에서 강의를 맡겨 본 <b>현직 선생님들의 눈</b>을 거쳐요. 그래서 처음 보는 강사님도 믿고 모실 수 있어요.</p>
    <div className="trust-g">
      {item('video', '10분 시강 검증', <>교사 인증을 마친 {T_} 선생님 {r.target}명이 강사의 10분 시강을 보고 점수를 매겨요. 평균 {r.pass}점 이상이어야 '{T_} 인증강사'가 돼요.</>)}
      {item('star', '실제 수업 후기', '강사를 모셨던 학교 선생님만 후기와 평점을 남길 수 있어요. 홍보 글이 아니라 수업을 직접 본 선생님의 평가예요.')}
      {item(TRACK_ICON[tr] || 'school', '우리 학교급 맞춤', <>{T_} 선생님께는 {T_} 분야 강사만 보여요. {tr === 'mid' ? '중학생 눈높이' : '취업·현장실습 현장'}에 맞는 강사를 바로 찾을 수 있어요.</>)}
    </div></div>
}

export function BestBlock({ admin }) {
  const { fields, me } = useApp()
  const tr = admin ? '' : me.teacher.track
  const [field, setField] = useState('')
  const [d] = useLoad((admin ? '/api/admin/best' : '/api/teacher/best') + qs({ field }), [field])
  const sc = admin || me.teacher.verify === 'approved'
  const opts = tr ? trFields(fields, tr) : fields
  const opt = (f) => <option key={f.id} value={f.id}>{f.name}{d?.counts?.[f.id] ? ` (${d.counts[f.id]}명)` : ''}</option>
  return <div className="card"><div className="row between"><h3 style={{ margin: 0 }}>분야별 베스트 강사 TOP 5</h3><span className="tiny muted">{d && d.minReviews > 1 ? `후기 ${d.minReviews}건 이상 받은 강사만 집계` : '후기 1건부터 집계 · 평점 높은 순'}</span></div>
    <div className="row" style={{ margin: '12px 0 4px' }}><span className="small muted">분야</span>
      <select className="in" style={{ width: 'auto', minWidth: 220 }} value={d?.field || ''} onChange={(e) => setField(e.target.value)}>
        {tr ? opts.map(opt) : ['mid', 'voc'].map((x) => <optgroup key={x} label={TRACKS[x]}>{trFields(fields, x).map(opt)}</optgroup>)}</select></div>
    {!d ? <Loading /> : d.items.length ? d.items.map((x, k) => <div key={x.id} className="rank" onClick={() => openProfile(x.id, admin ? 'admin' : 'teacher')}><span className="n">{k + 1}</span><Avatar p={x} size={38} />
      <div style={{ flex: 1 }}><b>{x.name}</b> <Pro on={x.pro} />{x.lightMark && <> <MarkBadge mark={x.lightMark} track={tr || 'voc'} /> <MarkQ track={tr || 'voc'} /></>}{x.cert && <> <span className="cert-mark">✔ 인증</span></>}<div className="tiny muted">경력 {x.career} · {x.region}</div></div>
      {sc && x.score && <div style={{ textAlign: 'right' }}><b>{x.score.avg.toFixed(2)}</b><div className="tiny muted">{x.score.n}건</div></div>}</div>)
      : <div className="empty small">이 분야에는 아직 후기를 받은 강사가 없어요</div>}
    {!sc && <p className="tiny muted" style={{ margin: '8px 0 0' }}>점수는 인증 교사에게만 보여요.</p>}</div>
}

function StatList({ k }) {
  const [d] = useLoad('/api/teacher/statlist/' + k)
  const nav = useNavigate()
  const go = (p) => { closeModal(); nav(p) }
  if (!d) return <Loading />
  const L = d.items
  const titles = { 't-inst': `강사 ${L.length}명`, 't-open': `내 진행 중 공고 ${L.length}건`, 't-apps': `새 지원서 ${L.length}건`, 't-rev': `후기 대기 ${L.length}건` }
  let rows
  if (k === 't-inst') rows = L.map((p) => <div key={p.id} className="lrow" onClick={() => openProfile(p.id, 'teacher')}><Avatar p={p} size={40} /><div style={{ flex: 1, minWidth: 0 }}><b>{p.name}</b> <Pro on={p.pro} /><div className="tiny muted">경력 {p.career} · {p.region} · {p.fields.map((f) => f.name).join(', ') || '분야 미선택'}</div></div>{p.score && p.score.n > 0 && <span className="small"><span className="stars">★</span> <b>{p.score.avg.toFixed(2)}</b> <span className="muted">({p.score.n})</span></span>}</div>)
  if (k === 't-open') rows = L.map((p) => <div key={p.id} className="lrow" onClick={() => go('/t/post/' + p.id)}><span className="badge ok">모집 중</span><div style={{ flex: 1, minWidth: 0 }}><b>{p.title}</b><div className="tiny muted">{p.field} · {p.target} · {p.hours}시간 · 마감 {p.deadline}</div></div><span className="small">지원 <b>{p.apps}</b></span></div>)
  if (k === 't-apps') rows = L.map((a) => <div key={a.id} className="lrow" onClick={() => go('/t/post/' + a.postingId)}><Avatar p={a.instructor} size={40} /><div style={{ flex: 1, minWidth: 0 }}><b>{a.instructor.name}</b> <span className="tiny muted">→ {a.postingTitle}</span><div className="tiny muted">계획서: {a.title} · {a.date}{a.hasFile ? ' · 📎 첨부' : ''}</div></div><span className="btn sm">검토하기</span></div>)
  if (k === 't-rev') rows = L.map((a) => <div key={a.appId} className="lrow" onClick={() => go('/t/review/' + a.appId)}><Avatar p={a.instructor} size={40} /><div style={{ flex: 1 }}><b>{a.instructor.name}</b><div className="tiny muted">{a.title} · {a.date}</div></div><span className="btn sm acc">후기 남기기</span></div>)
  return <><h2>{titles[k]}</h2><div style={{ marginTop: 10 }}>{rows.length ? rows : <div className="empty small">항목이 없어요</div>}</div></>
}

/* ---------- 홈 ---------- */
export function THome() {
  const { t, tr, me } = useT()
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/teacher/home')
  if (!d) return <Loading err={err} />
  const card = (k, label, n) => <div className="stat click" onClick={() => openModal(<StatList k={k} />)}><span className="small muted">{label}</span><b>{n}</b></div>
  return <>
    <NoticeBar list={d.notices} /><VerifyBanner />
    <div className="page-title"><div><h1>{me.name} 선생님, 안녕하세요</h1><div className="muted small"><TrBadge tr={tr} /> {t.school} · {t.region}</div></div><button className="btn pri" onClick={() => nav('/t/hire')}>+ 특강 강사 구하기</button></div>
    <TrustCard tr={tr} />
    {tr === 'voc' && <div className="banner info small">💬 강사 이름 옆 ✨반딧불·💡가로등·🗼등대는 출근해에서 현장실습 학생들의 고민에 답해 채택받은 강사에게 붙는 학생상담인증마크예요. <a href="#" onClick={(e) => { e.preventDefault(); openModal(<MarkHelpBody track="voc" />) }}>마크 설명 보기</a></div>}
    <div className="grid g4" style={{ marginBottom: 16 }}>
      {card('t-inst', `${TRACKS[tr]} 강의 강사`, d.instCount)}{card('t-open', '내 진행 중 공고', d.openPosts)}{card('t-apps', '새 지원서', d.newApps)}{card('t-rev', '후기 대기', d.pendingReviews)}
    </div>
    {d.openCertCount > 0 && <div className="banner info"><b>새 강사 {d.openCertCount}명이 시강 추천을 기다리고 있어요.</b> 10분 영상을 보고 1~10점으로 추천해주세요. <Link to="/t/cert">추천하러 가기 →</Link></div>}
    {d.pressNew > 0 && <div className="banner info"><b>📰 강사님이 보도자료 초안 {d.pressNew}건을 보냈어요.</b> 학교 홈페이지·가정통신문에 바로 쓰실 수 있어요. <Link to="/t/posts">확인하러 가기 →</Link></div>}
    {tr !== 'mid' && <PressNote />}
    {d.pendingReviews > 0 && <div className="banner info"><b>강의가 끝났나요?</b> 섭외한 강사 {d.pendingReviews}명의 후기를 남겨주세요. <Link to="/t/review">후기 남기러 가기 →</Link></div>}
    <div className="grid g2" style={{ alignItems: 'start' }}><BestBlock />
      <div className="card"><h3>강사가 여러 명 필요하신가요?</h3><p className="small muted">캠프·진로주간처럼 강사가 여러 명 필요한데 <b>선생님이 직접 섭외하기 어렵고 번거로우시다면</b>, 저희 플랫폼에 신청만 해주세요. <b>저희가 강사를 직접 섭외</b>해 팀으로 구성해드리고, <b>계약은 학교와 저희 회사가 한 번에</b> 진행해요.</p><button className="btn acc" onClick={() => nav('/t/program')}>캠프 프로그램 의뢰하기</button>
        <div className="sec" style={{ marginTop: 16 }}><div className="row between"><h4 style={{ margin: 0 }}>최근 등록 강사 · 시강 추천</h4><Link className="small" to="/t/cert">전체 보기 →</Link></div>
          {d.openCerts.length ? d.openCerts.map((c) => <div key={c.id} className="rank" onClick={() => nav('/t/cert/' + c.id)}><Avatar p={c.instructor} size={34} /><div style={{ flex: 1, minWidth: 0 }}><b className="small">{c.instructor.name}</b><div className="tiny muted">{c.field} · {c.title}</div></div><span className="btn sm">10분 시강 추천</span></div>)
            : d.recent.map((p) => <div key={p.id} className="rank" onClick={() => openProfile(p.id, 'teacher')}><Avatar p={p} size={34} /><div><b className="small">{p.name}</b><div className="tiny muted">{p.fields.join(' · ') || '분야 미선택'}</div></div></div>)}</div></div>
    </div></>
}

/* ---------- 특강 강사 구하기 ---------- */
function HireTabs({ cur }) {
  const nav = useNavigate()
  return <div className="hire-tabs"><button className="ht-back" onClick={() => nav('/t/hire')}>← 구하는 방법</button>
    {[['/t/find', '🔍 직접 찾기'], ['/t/post-new', '📢 공고 올리고 지원받기'], ['/t/program', '👥 여러 명이면 캠프 의뢰']].map(([v, l]) => <button key={v} className={cur === v ? 'on' : ''} onClick={() => nav(v)}>{l}</button>)}</div>
}
function CampLine() {
  const { settings, me } = useApp()
  if (!settings.showCampCertLine) return null
  return <>✔ {TRACKS[me.teacher.track]} 선생님들에게 <b>평점 10점 만점에 {settings.rule.pass}점 이상</b>을 받은 <b>인증강사를 우선 섭외</b>해 교육을 진행해요.</>
}

export function THire() {
  const { tr } = useT()
  const nav = useNavigate()
  const [hq, setHq] = useState({ n: '', how: '' })
  const [d] = useLoad('/api/teacher/hire-stats')
  const rec = hq.n === 'many' ? '/t/program' : hq.how === 'pick' ? '/t/find' : hq.how === 'apply' ? '/t/post-new' : ''
  const q = (k, v, l) => <button className={hq[k] === v ? 'on' : ''} onClick={() => setHq((h) => ({ ...h, [k]: h[k] === v ? '' : v, ...(k === 'n' && v === 'many' ? { how: '' } : {}) }))}>{l}</button>
  const card = (v, icon, title, lead, fits, meta, cta) => <div className={'hire-card ' + (rec === v ? 'rec' : '')}>{rec === v && <span className="hire-rec">추천</span>}
    <div className="hire-ic">{icon}</div><h3>{title}</h3><p className="small muted" style={{ margin: '0 0 10px' }}>{lead}</p>
    <ul className="hire-fit">{fits.map((f) => <li key={f}>{f}</li>)}</ul>
    <div className="hire-meta">{meta.map(([k, v2]) => <div key={k}><span>{k}</span><b>{v2}</b></div>)}</div>
    <button className={'btn ' + (rec === v || !rec ? 'pri' : '')} style={{ width: '100%', marginTop: 'auto' }} onClick={() => nav(v)}>{cta}</button></div>
  const T_ = TRACKS[tr]
  return <><VerifyBanner />
    <div className="page-title"><div><h1>특강 강사 구하기</h1><div className="small muted">상황에 맞는 방법을 고르세요. 세 방법 모두 선생님은 무료예요.</div></div></div>
    {d && (d.myOpen > 0 || d.myPrograms.length > 0) && <div className="banner info small">진행 중: {d.myOpen > 0 && <Link to="/t/posts">내 공고 {d.myOpen}건{d.newApps ? ` · 새 지원서 ${d.newApps}개` : ''}</Link>}{d.myOpen > 0 && d.myPrograms.length > 0 && ' · '}{d.myPrograms.length > 0 && <Link to="/t/program">캠프 의뢰 {d.myPrograms.length}건 ({d.myPrograms.join(', ')})</Link>}</div>}
    <div className="card hire-q"><b>어떤 상황이세요?</b> <span className="tiny muted">고르면 맞는 방법을 추천해드려요</span>
      <div className="hire-qrow"><span>필요한 강사</span><div className="hseg">{q('n', 'one', '1명')}{q('n', 'many', '2명 이상 (캠프·진로주간)')}</div></div>
      {hq.n !== 'many' && <div className="hire-qrow"><span>고르는 방식</span><div className="hseg">{q('how', 'pick', '영상·평점 보고 직접 고를래요')}{q('how', 'apply', '조건 올리고 지원서를 받아 비교할래요')}</div></div>}
    </div>
    <div className="hire-grid">
      {card('/t/find', '🔍', '직접 찾기', '프로필·현장 영상·선생님 평점을 보고 마음에 드는 강사에게 바로 연락해요.',
        ['원하는 분야와 강사 스타일이 분명할 때', '이번 주 안에 빨리 정해야 할 때', '인증강사 중에서 고르고 싶을 때'],
        [[`${T_} 강의 강사`, (d?.instCount ?? '-') + '명'], [`${T_} 인증강사`, (d?.certCount ?? '-') + '명'], ['걸리는 시간', '바로 연락']], '강사 찾아보기')}
      {card('/t/post-new', '📢', '공고 올리고 지원받기', '날짜·대상·예산을 올리면 강사들이 강의계획서를 보내와요. 비교해서 고르면 돼요.',
        ['누가 좋을지 아직 모를 때', '강의 내용·강사료를 비교하고 싶을 때', '예산이 정해져 있을 때'],
        [['알림 메일 받는 강사', (d?.alertCount ?? '-') + '명'], ['공고당 평균 지원', (d?.appsPer ?? '-') + '명'], ['걸리는 시간', '보통 3~7일']], '공고 올리기')}
      {card('/t/program', '👥', '캠프 의뢰 (여러 명)', <>강사가 여러 명 필요하면 저희가 분야별로 대신 섭외하고, 계약도 학교 ↔ 회사 1건으로 끝내요.<span className="cert-line"><CampLine /></span></>,
        ['캠프·진로주간·특강 시리즈', '강사마다 따로 연락·계약하기 번거로울 때', '처음 운영하는 프로그램이라 구성이 막막할 때'],
        [['섭외', '담당자가 대신'], ['계약', '학교 ↔ 회사 1건'], ['연락', '1영업일 안에']], '캠프 의뢰하기')}
    </div>
    <div className="card" style={{ marginTop: 16 }}><h3 style={{ marginTop: 0 }}>한눈에 비교</h3><div className="tbl-wrap"><table className="t"><tbody>
      <tr><th></th><th>직접 찾기</th><th>공고 올리기</th><th>캠프 의뢰</th></tr>
      <tr><td className="muted">누가 연락하나요</td><td>선생님 → 강사</td><td>강사 → 선생님 (지원)</td><td>담당자가 대신</td></tr>
      <tr><td className="muted">비교 방법</td><td>프로필·영상·평점</td><td>강의계획서·강사료</td><td>담당자가 팀 구성안 제안</td></tr>
      <tr><td className="muted">계약·정산</td><td>학교 ↔ 강사</td><td>학교 ↔ 강사</td><td>학교 ↔ 회사 1건</td></tr>
      <tr><td className="muted">잘 맞는 강사 수</td><td>1명</td><td>1~2명</td><td>2명 이상</td></tr></tbody></table></div></div></>
}

function InstCard({ p, field, tr }) {
  return <div className="card click" onClick={() => openProfile(p.id, 'teacher')}><div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><Avatar p={p} size={52} /><div style={{ minWidth: 0, flex: 1 }}>
    {(p.certFields.length > 0 || p.lightMark) && <div style={{ marginBottom: 3 }}>{p.certFields.length > 0 && <CertMark fields={p.certFields} field={field} />}{p.lightMark && <> <MarkBadge mark={p.lightMark} track={tr} /> <MarkQ track={tr} /></>}</div>}
    <div className="row between"><b>{p.name} <Pro on={p.pro} /></b>{p.score && p.score.n > 0 && <span className="small"><span className="stars">★</span> <b>{p.score.avg.toFixed(1)}</b> <span className="muted">({p.score.n})</span></span>}</div>
    <div className="tiny muted">경력 {p.career} · {p.region}</div>
    <div className="chips">{p.fields.map((f) => <span key={f.id} className="chip">{f.name}</span>)}{p.etc.map((x) => <span key={x.name} className="chip etc" title="강사가 직접 입력한 분야">{x.name}</span>)}{p.planCount > 0 && <span className="chip plan">📄 계획서 {p.planCount}</span>}</div>
    {p.appeal && <div className="small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>“{p.appeal}”</div>}
  </div></div></div>
}

export function TFind() {
  const { tr, verified, fields, regions } = useT()
  const nav = useNavigate()
  const loc = useLocation()
  const init = loc.state || {}
  const [F, setF] = useState({ field: init.field ?? '', region: init.region ?? '', q: '', sort: verified ? 'score' : 'career', cert: false })
  const [qIn, setQIn] = useState('')
  const [page, setPage] = useState(1)
  const [items, setItems] = useState([])
  const [d] = useLoad('/api/teacher/instructors' + qs({ ...F, page }), [F, page])
  useEffect(() => { if (d) setItems((old) => page === 1 ? d.items : [...old, ...d.items]) }, [d]) // eslint-disable-line
  const set = (k, v) => { setPage(1); setF((f) => ({ ...f, [k]: v })) }
  const fname = F.field !== '' ? fields.find((f) => String(f.id) === String(F.field))?.name : ''
  const total = d?.total ?? 0
  const few = <div className="bridge"><div><b>{total ? '마음에 드는 강사가 안 보이세요?' : '조건에 맞는 강사가 없어요'}</b><div className="small muted">지금 조건({fname || '전체 분야'} · {F.region || '전체 지역'})으로 공고를 올리면, 이 분야 강사들이 먼저 강의계획서를 보내와요.</div></div><button className="btn pri" onClick={() => nav('/t/post-new', { state: { field: F.field, region: F.region } })}>이 조건으로 공고 올리기</button></div>
  return <><VerifyBanner /><HireTabs cur="/t/find" />
    <div className="page-title"><h1>특강 강사 찾기</h1><span className="muted small"><TrBadge tr={tr} /> 분야 · {total}명</span></div>
    <div className="card" style={{ marginBottom: 16 }}><div className="grid g4">
      <select className="in" value={F.field} onChange={(e) => set('field', e.target.value)}><option value="">{TRACKS[tr]} 전체 분야</option>{trFields(fields, tr).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select>
      <select className="in" value={F.region} onChange={(e) => set('region', e.target.value)}><option value="">전체 지역</option>{regions.map((r) => <option key={r}>{r}</option>)}</select>
      <select className="in" value={F.sort} onChange={(e) => set('sort', e.target.value)}>{verified && <option value="score">평점 높은 순</option>}<option value="career">강의경력 순</option><option value="new">최신 등록 순</option></select>
      <input className="in" placeholder="이름·경력·강점·기타 분야 검색" value={qIn} onChange={(e) => setQIn(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') set('q', qIn) }} onBlur={() => qIn !== F.q && set('q', qIn)} />
    </div><div className="row" style={{ marginTop: 12 }}><Chk on={F.cert} onChange={(v) => set('cert', v)}>✔ {TRACKS[tr]} 인증강사만 보기</Chk><span className="tiny muted">인증강사는 어떤 정렬에서도 맨 위에 보여요{F.field !== '' ? ' · 고른 분야로 인증받은 강사 기준' : ''}</span></div>
      {tr === 'voc' && <div className="row tiny muted" style={{ marginTop: 8, gap: 6 }}><span>✨💡🗼 마크는 출근해 학생 고민 답변 채택 수(30·60·100회)로 받아요. 현장실습 학생을 잘 아는 강사를 찾을 때 참고하세요.</span><MarkQ track="voc" /></div>}</div>
    {!d && page === 1 ? <Loading /> : <>
      {total > 0 && total < 4 && few}
      {items.length ? <div className="grid g2">{items.map((p) => <InstCard key={p.id} p={p} field={F.field} tr={tr} />)}</div> : few}
      {d && items.length < total && <div style={{ textAlign: 'center', marginTop: 14 }}><button className="btn" onClick={() => setPage(page + 1)}>더 보기 ({items.length}/{total})</button></div>}
      {total >= 4 && <div style={{ marginTop: 18 }}>{few}</div>}</>}
  </>
}

/* ---------- 공고 올리기 ---------- */
export function TPostNew() {
  const { t, tr, verified, fields, regions } = useT()
  const nav = useNavigate()
  const loc = useLocation()
  const pf = loc.state || {}
  const mine = trFields(fields, tr)
  const [f, setF] = useState({ title: '', fieldId: pf.field !== undefined && pf.field !== '' ? String(pf.field) : String(mine[0]?.id || ''), target: '', hours: '', date: '', region: pf.region || t.region, headcount: 1, deadline: '', budget: '', desc: '' })
  const [hint, setHint] = useState(null)
  const [busy, run] = useBusy()
  useEffect(() => { if (f.fieldId) api.get('/api/teacher/field-hint?field=' + f.fieldId).then(setHint).catch(() => {}) }, [f.fieldId])
  if (!verified) return <><VerifyBanner /><HireTabs cur="/t/post-new" /><div className="empty">교사 인증이 끝나면 강사 모집 공고를 올릴 수 있어요.</div></>
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const toProgram = () => nav('/t/program', { state: { name: f.title.replace(/\s*강사\s*모집$/, ''), target: f.target, date: f.date, head: +f.headcount || 2, field: f.fieldId, budget: f.budget, memo: f.desc } })
  return <><HireTabs cur="/t/post-new" />
    <div className="page-title"><div><h1>강사 모집 공고 올리기</h1><div className="small muted">조건을 올리면 강사들이 강의계획서로 지원해요. 들어온 지원서를 비교해서 고르면 돼요.</div></div></div>
    {pf.field !== undefined && <div className="banner info small">찾기에서 고른 조건(분야·지역)을 그대로 가져왔어요.</div>}
    <div className="card">
      <Field label="공고 제목" req><input className="in" placeholder={tr === 'mid' ? '예: 2학년 진로의 날 직업체험 강사 모집' : '예: 3학년 취업역량 강화 캠프 강사 모집'} value={f.title} onChange={set('title')} /></Field>
      <div className="grid g3"><Field label="분야" req><select className="in" value={f.fieldId} onChange={set('fieldId')}>{mine.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
        <Field label="강의 대상과 인원" req><input className="in" placeholder={tr === 'mid' ? '예: 중2, 90명' : '예: 고1, 80명'} value={f.target} onChange={set('target')} /></Field>
        <Field label="총 강의 시간" req><input className="in" type="number" min="1" placeholder="시간" value={f.hours} onChange={set('hours')} /></Field></div>
      <div className="grid g4"><Field label="강의 날짜" req><input className="in" type="date" value={f.date} onChange={set('date')} /></Field>
        <Field label="지역" req><select className="in" value={f.region} onChange={set('region')}>{regions.map((r) => <option key={r}>{r}</option>)}</select></Field>
        <Field label="모집 인원" req><input className="in" type="number" min="1" value={f.headcount} onChange={set('headcount')} /></Field>
        <Field label="지원 마감일" req><input className="in" type="date" value={f.deadline} onChange={set('deadline')} /></Field></div>
      <Field label="강사료/예산" req><input className="in" placeholder="예: 시간당 10만원 / 총 60만원" value={f.budget} onChange={set('budget')} /></Field>
      <Field label="프로그램 설명" req><textarea className="in" placeholder="원하는 강의 내용, 운영 방식, 준비물 등을 적어주세요" value={f.desc} onChange={set('desc')} /></Field>
      {hint && <div className="field-tip small" style={{ margin: '4px 0 12px' }}>📣 이 분야 강사 <b>{hint.all}명</b>{hint.cert ? `(인증강사 ${hint.cert}명)` : ''}에게 공고가 알려져요{hint.alert ? <> · {hint.alert === hint.all ? '모두' : `프로 강사 ${hint.alert}명은`} <b>바로 알림 메일</b>로{hint.alert < hint.all ? ', 나머지는 주 1회 요약 메일로' : ''} 받아요</> : ' · 주간 이메일로 받아요'}. <a href="#" onClick={(e) => { e.preventDefault(); nav('/t/find', { state: { field: f.fieldId, region: f.region } }) }}>공고 없이 이 분야 강사 바로 보기 →</a></div>}
      {+f.headcount >= 3 && <div className="bridge" style={{ marginBottom: 12 }}><div><b>강사가 3명 이상 필요하신가요?</b><div className="small muted">캠프 의뢰로 바꾸면 저희가 분야별 강사를 대신 섭외하고, 계약도 학교 ↔ 회사 1건으로 끝나요. 지금 적은 내용은 그대로 옮겨드려요.</div></div><button className="btn acc" type="button" onClick={toProgram}>캠프 의뢰로 바꾸기</button></div>}
      <button className="btn pri" disabled={busy} onClick={() => run(async () => {
        const r = await api.post('/api/teacher/postings', { ...f, hours: +f.hours || 0, headcount: +f.headcount || 0 })
        toast('공고를 올렸어요. 강사들이 강의계획서로 지원할 수 있어요'); nav('/t/post/' + r.id)
      })}>공고 등록</button></div></>
}

/* ---------- 내 공고 ---------- */
function PressInbox({ list, reload }) {
  if (!list?.length) return null
  const PST = { new: 'no', read: 'blue', used: 'ok' }
  return <div className="card" style={{ marginBottom: 16 }}><div className="row between"><h3 style={{ margin: 0 }}>📰 강사님이 보낸 보도자료</h3><span className="tiny muted">학교 홈페이지·가정통신문에 바로 쓰세요</span></div>
    {list.map((s) => <div key={s.id} className="rank" onClick={() => openPress(s.id, reload)}><Avatar p={s.instructor} size={34} /><div style={{ flex: 1, minWidth: 0 }}><b className="small">{s.instructor.name} 강사 · {s.topic}</b><div className="tiny muted">{s.date}{s.version > 1 ? ' · 수정본' : ''}</div></div>
      {s.status === 'new' ? <span className="badge no">새로 옴</span> : <span className={'badge ' + PST[s.status]}>{s.status === 'used' ? '홍보에 사용' : '읽음'}</span>}</div>)}</div>
}
export function openPress(id, reload) { openModal(<PressView id={id} reload={reload} />) }
function PressView({ id, reload }) {
  const [s, setS] = useState(null)
  useEffect(() => { api.get('/api/teacher/press/' + id).then((x) => { setS(x); reload && reload() }).catch(errToast) }, [id]) // eslint-disable-line
  const [txt, setTxt] = useState('')
  useEffect(() => { if (s) setTxt(s.text) }, [s])
  if (!s) return <Loading />
  return <><h2>보도자료 초안</h2><p className="small muted">{s.instructor} 강사님이 보냈어요 · {s.date}. 교장 선생님 성함과 ○○○ 부분만 채워서 쓰시면 돼요.</p>
    <textarea className="in" style={{ minHeight: 320 }} value={txt} onChange={(e) => setTxt(e.target.value)} />
    <div className="row" style={{ marginTop: 10, gap: 8 }}><button className="btn pri" onClick={() => copyText(txt)}>복사하기</button>
      {s.status !== 'used' ? <button className="btn" onClick={async () => { try { await api.post(`/api/teacher/press/${id}/used`); closeModal(); toast('강사님께 알려드렸어요'); reload && reload() } catch (e) { errToast(e) } }}>학교 홍보에 썼어요</button> : <span className="badge ok">학교 홍보에 썼어요</span>}</div>
    <p className="tiny muted" style={{ marginTop: 10 }}>'학교 홍보에 썼어요'를 누르면 강사님께 알려드려요. 강사님께 큰 힘이 돼요.</p></>
}

export function TPosts() {
  const { verified } = useT()
  const nav = useNavigate()
  const [d, reload, err] = useLoad('/api/teacher/postings')
  if (!d) return <Loading err={err} />
  return <><VerifyBanner />
    <div className="page-title"><h1>내 공고 · 지원자</h1>{verified && <button className="btn pri" onClick={() => nav('/t/post-new')}>+ 새 공고</button>}</div>
    <PressInbox list={d.press} reload={reload} />
    {d.items.length ? <div className="grid">{d.items.map((p) => <div key={p.id} className="card click" onClick={() => nav('/t/post/' + p.id)}><div className="row between"><div><span className={'badge ' + (p.status === 'open' ? 'ok' : '')}>{p.status === 'open' ? '모집 중' : '마감'}</span> <b>{p.title}</b></div><span className="small">지원 <b>{p.apps}</b>명 {p.newApps > 0 && <span className="badge no">새 지원</span>}</span></div><div className="tiny muted" style={{ marginTop: 6 }}>{p.field} · {p.target} · {p.hours}시간 · 강의 {p.date} · 마감 {p.deadline}</div></div>)}</div>
      : <div className="empty">아직 올린 공고가 없어요</div>}</>
}

export function PostingInfo({ p }) {
  return <div className="card"><div className="chips"><span className="chip">{p.field}</span><span className="chip gray">{p.region}</span><span className={'badge ' + (p.status === 'open' ? 'ok' : '')}>{p.status === 'open' ? '모집 중' : '마감'}</span></div>
    <div className="grid g4 small" style={{ margin: '10px 0' }}><div><span className="muted tiny">대상</span><br />{p.target}</div><div><span className="muted tiny">시간</span><br />{p.hours}시간</div><div><span className="muted tiny">강의일</span><br />{p.date || '협의'}</div><div><span className="muted tiny">마감</span><br />{p.deadline}</div><div><span className="muted tiny">모집 인원</span><br />{p.headcount || 1}명</div><div><span className="muted tiny">강사료</span><br />{p.budget || '협의'}</div><div><span className="muted tiny">학교</span><br />{p.school}</div></div>
    <p className="small" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{p.desc}</p></div>
}

function SelectConfirm({ a, onDone }) {
  const { me } = useApp()
  const [ok, setOk] = useState(false)
  const [busy, run] = useBusy()
  return <><h2>{a.instructor.name} 강사님을 섭외할까요?</h2>
    <p className="small">섭외를 확정하면 강사님께 선생님 연락처가 메일로 가고, 선생님께는 강사님 이메일·전화번호가 보여요. 정산 목록에도 올라가요.</p>
    <div className="sec small">강사님께 알려드리는 정보: <b>{me.name}</b> 선생님 · {me.teacher.school} · 전화 {me.teacher.phone || '(없음 — 내 정보에서 넣을 수 있어요)'} · {me.email}</div>
    <label className="row small" style={{ gap: 8, margin: '12px 0', flexWrap: 'nowrap' }}><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} /> 위 연락처를 이 강사님께만 알려드리는 데 동의해요.</label>
    <button className="btn pri" disabled={busy || !ok} onClick={() => run(async () => { await api.post(`/api/teacher/applications/${a.id}/decide`, { status: 'selected', consent: true }); closeModal(); toast('섭외 확정! 강의가 끝나면 후기를 남겨주세요'); onDone() })}>섭외 확정</button></>
}

export function TPost() {
  const { id } = useParams()
  const { tr, verified } = useT()
  const nav = useNavigate()
  const [d, reload, err] = useLoad('/api/teacher/postings/' + id)
  if (!d) return <Loading err={err} />
  const p = d.posting
  const toggle = async () => { try { const r = await api.post(`/api/teacher/postings/${id}/toggle`); if (r.msg) toast(r.msg); reload() } catch (e) { errToast(e) } }
  const reject = async (a) => { try { await api.post(`/api/teacher/applications/${a.id}/decide`, { status: 'rejected' }); toast('미선정 처리했어요'); reload() } catch (e) { errToast(e) } }
  return <><div className="page-title"><div><Link to="/t/posts" className="small">← 내 공고</Link><h1>{p.title}</h1></div>
    {verified && <div className="row"><button className="btn" onClick={toggle}>{p.status === 'open' ? '모집 마감' : '다시 모집'}</button></div>}</div>
    <PostingInfo p={p} />
    <h3 style={{ marginTop: 22 }}>지원한 강사 {d.apps.length}명</h3>{d.apps.some((a) => a.status === 'selected') && tr !== 'mid' && <PressNote />}
    {d.apps.length ? d.apps.map((a) => {
      const i = a.instructor
      return <div key={a.id} className="card" style={{ marginBottom: 12 }}>
        <div className="row between" style={{ alignItems: 'flex-start' }}><div className="row" style={{ flexWrap: 'nowrap' }}><Avatar p={i} size={48} /><div><b>{i.name}</b> <Pro on={i.pro} /> {a.status === 'selected' ? <span className="badge ok">섭외 확정</span> : a.status === 'rejected' ? <span className="badge">미선정</span> : <span className="badge wait">검토 대기</span>}
          <div className="tiny muted">경력 {i.career} · {i.fields.join(', ')}</div></div></div>
          {i.score && i.score.n > 0 && <div className="small"><span className="stars">★</span> <b>{i.score.avg.toFixed(2)}</b> <span className="muted">({i.score.n}건)</span></div>}</div>
        <div className="sec" style={{ marginTop: 12 }}><b className="small">강의계획서 · {a.title}</b><p className="small" style={{ whiteSpace: 'pre-wrap', margin: '6px 0' }}>{a.plan}</p>
          {a.file ? <button className="btn sm" onClick={() => openFile('/api/files/link/app/' + a.id).catch(errToast)}>📎 {a.file.name} 받기</button> : <span className="tiny muted">첨부 파일 없음</span>}</div>
        {a.contact && <div className="banner info small" style={{ margin: '10px 0 0' }}>📞 강사 연락처 · 이메일 {a.contact.email}{a.contact.phone ? ` · 전화 ${a.contact.phone}` : ''}</div>}
        <div className="row" style={{ marginTop: 12 }}><button className="btn sm" onClick={() => openProfile(i.id, 'teacher')}>강사 프로필 보기</button>
          {verified && a.status !== 'selected' && <button className="btn sm pri" onClick={() => openModal(<SelectConfirm a={a} onDone={reload} />)}>이 강사 섭외</button>}
          {verified && a.status === 'submitted' && <button className="btn sm" onClick={() => reject(a)}>미선정</button>}
          {a.status === 'selected' && (a.review ? <span className="badge ok">후기 완료 {a.review.score}/10점</span> : d.lectureDone ? <button className="btn sm acc" onClick={() => nav('/t/review/' + a.id)}>강의 끝! 후기 남기기</button> : <span className="tiny muted">강의일({p.date})이 지나면 후기를 남길 수 있어요</span>)}
          {a.press && <button className="btn sm" onClick={() => openPress(a.press.id, reload)}>📰 받은 보도자료 보기{a.press.status === 'new' && <> <span className="badge no">새로 옴</span></>}</button>}</div>
      </div>
    }) : <div className="empty">아직 지원한 강사가 없어요. 마감일까지 기다려주세요.</div>}</>
}

/* ---------- 후기 ---------- */
export function TReview() {
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/teacher/reviews')
  if (!d) return <Loading err={err} />
  return <><VerifyBanner />
    <div className="page-title"><div><h1>강의 후기 남기기</h1><div className="small muted">섭외한 강사의 강의가 끝나면 10점 만점으로 후기를 남겨주세요. 강사 본인에게는 공개되지 않아요.</div></div></div>
    <h3>후기 대기 {d.pending.length}건</h3>
    {d.pending.length ? <div className="grid g2">{d.pending.map((a) => <div key={a.appId} className="card"><div className="row"><Avatar p={a.instructor} size={42} /><div style={{ flex: 1 }}><b>{a.instructor.name}</b><div className="tiny muted">{a.title} · {a.date}</div></div><button className="btn sm acc" onClick={() => nav('/t/review/' + a.appId)}>후기 남기기</button></div></div>)}</div>
      : <div className="empty small">강의가 끝난 섭외 확정 강사 중 후기를 남길 강의가 없어요</div>}
    <h3 style={{ marginTop: 24 }}>내가 남긴 후기 {d.done.length}건</h3>{d.done.length ? d.done.map((r) => <div key={r.id}><div className="small" style={{ marginBottom: 4 }}><b>{r.instructor}</b>{r.hidden && <span className="badge">관리자가 숨김</span>}</div><RevCard r={r} /></div>) : <div className="empty small">아직 없어요</div>}</>
}

export function TReviewForm() {
  const { appId } = useParams()
  const { tr } = useT()
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/teacher/reviews/app/' + appId)
  const [f, setF] = useState(null)
  const [busy, run] = useBusy()
  useEffect(() => { if (d) setF({ topic: d.title.replace(/ ?강사 모집$/, ''), hours: d.hours || '', target: d.target, score: 0, tags: [], good: '', bad: '', comment: '' }) }, [d])
  if (!d || !f) return <><div className="page-title"><div><Link to="/t/review" className="small">← 후기 목록</Link><h1>강의 후기</h1></div></div><Loading err={err} /></>
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const tog = (t) => setF({ ...f, tags: f.tags.includes(t) ? f.tags.filter((x) => x !== t) : [...f.tags, t] })
  return <><div className="page-title"><div><Link to="/t/review" className="small">← 후기 목록</Link><h1>강의 후기</h1></div></div>
    <div className="card"><div className="row" style={{ marginBottom: 14 }}><Avatar p={d.instructor} size={48} /><div><b>{d.instructor.name}</b><div className="tiny muted">{d.title}</div></div></div>
      {tr !== 'mid' && <PressNote />}<div className="banner info small" style={{ marginBottom: 16 }}>후기는 강사 본인에게 공개되지 않고, 인증된 선생님들만 볼 수 있어요.</div>
      <div className="grid g3"><Field label="강의 주제" req><input className="in" value={f.topic} onChange={set('topic')} /></Field>
        <Field label="강의 시간" req><input className="in" type="number" min="1" value={f.hours} onChange={set('hours')} placeholder="시간" /></Field>
        <Field label="강의 대상" req><input className="in" value={f.target} onChange={set('target')} /></Field></div>
      <div className="f"><span>전체 만족도 <em>*</em> <span className="muted" style={{ fontWeight: 400 }}>(10점이 가장 높아요)</span></span>
        <div className="s10">{[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((s) => <label key={s}><input type="radio" name="rv-score" checked={f.score === s} onChange={() => setF({ ...f, score: s })} />{s}</label>)}</div>
        <div className="s10-guide"><span>1~2 매우 불만족</span><span>3~4 불만족</span><span>5~6 보통</span><span>7~8 만족</span><span>9~10 매우 만족</span></div></div>
      <div className="f"><span>이런 점이 좋았어요 / 아쉬웠어요 <span className="muted" style={{ fontWeight: 400 }}>(여러 개 선택)</span></span>
        <div className="tagpick">{d.posTags.map((t) => <button type="button" key={t} className={f.tags.includes(t) ? 'on' : ''} onClick={() => tog(t)}>{t}</button>)}</div>
        <div className="tagpick" style={{ marginTop: 8 }}>{d.negTags.map((t) => <button type="button" key={t} className={'neg ' + (f.tags.includes(t) ? 'on' : '')} onClick={() => tog(t)}>{t}</button>)}</div></div>
      <div className="grid g2"><Field label="잘한 점"><textarea className="in" value={f.good} onChange={set('good')} /></Field><Field label="부족한 점"><textarea className="in" value={f.bad} onChange={set('bad')} /></Field></div>
      <Field label="강사에 대한 종합 의견"><textarea className="in" placeholder="다른 선생님들께 도움이 되도록 자유롭게 적어주세요" value={f.comment} onChange={set('comment')} /></Field>
      <button className="btn pri" disabled={busy} onClick={() => run(async () => {
        if (!f.score) { toast('만족도(1~10점)를 선택해주세요'); return }
        const r = await api.post('/api/teacher/reviews', { appId: +appId, ...f, hours: +f.hours || 0 })
        toast(`후기 등록 완료! ${r.name} 강사 평균 ${r.avg.toFixed(2)}점/10 (${r.n}건)`); nav('/t/review')
      })}>후기 등록</button></div></>
}

/* ---------- 캠프 의뢰 ---------- */
export function TProgram() {
  const { me, t, tr, fields, settings } = useT()
  const loc = useLocation()
  const pf = loc.state || null
  const [f, setF] = useState({ school: t.school, manager: me.name, contact: t.phone || '', name: pf?.name || '', type: '캠프', period: pf?.date || '', target: pf?.target || '', students: '', instructors: Math.max(2, pf?.head || 2), fields: pf?.field ? [+pf.field] : [], budget: pf?.budget || '', memo: pf?.memo || '' })
  const [d, reload] = useLoad('/api/teacher/programs')
  const [busy, run] = useBusy()
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  return <><HireTabs cur="/t/program" /><div className="page-title"><h1>캠프 프로그램 의뢰</h1></div>
    {pf && <div className="banner info small">공고에 적던 내용을 옮겨왔어요. 학생 수와 희망 분야만 확인해주세요.</div>}
    <div className="card" style={{ marginBottom: 16, background: 'var(--priL)', borderColor: '#bfdccf' }}><h3 style={{ color: 'var(--pri2)' }}>여러 명의 강사를 한 번에 섭외하기 어려우시죠? 저희가 대신 섭외해드립니다</h3>
      <p className="small" style={{ margin: '0 0 10px' }}>강사가 여러 명 필요한 캠프·진로주간·특강 시리즈를 <b>선생님이 직접 섭외하기 어렵고 번거로우실 경우</b>, 아래 신청서만 남겨주세요. 플랫폼에 쌓인 선생님 후기와 추천을 바탕으로 <b>분야별 강사를 저희가 직접 섭외</b>해 드립니다.</p>
      {settings.showCampCertLine && <p className="small" style={{ margin: '0 0 10px' }}><CampLine /></p>}
      <div className="grid g3 small"><div>① <b>신청</b><br /><span className="muted">일정·대상·필요 강사 수만 적어주세요</span></div><div>② <b>섭외·구성</b><br /><span className="muted">담당자가 상담 후 강사 팀을 꾸려 제안</span></div><div>③ <b>계약은 저희 회사와 한 번에</b><br /><span className="muted">강사마다 따로 계약할 필요 없이 학교 ↔ 회사 1건 계약 · 강사 정산도 저희가 처리</span></div></div></div>
    <div className="card"><div className="grid g3"><Field label="학교명" req><input className="in" value={f.school} onChange={set('school')} /></Field><Field label="담당 선생님" req><input className="in" value={f.manager} onChange={set('manager')} /></Field><Field label="연락처" req><input className="in" value={f.contact} onChange={set('contact')} /></Field></div>
      <div className="grid g2"><Field label="프로그램명" req><input className="in" placeholder="예: 2학년 진로 집중 캠프(2일)" value={f.name} onChange={set('name')} /></Field><Field label="유형"><select className="in" value={f.type} onChange={set('type')}>{['캠프', '진로주간', '특강 시리즈', '방과후 프로그램', '기타'].map((x) => <option key={x}>{x}</option>)}</select></Field></div>
      <div className="grid g4"><Field label="희망 일정" req><input className="in" placeholder="예: 3월 둘째 주" value={f.period} onChange={set('period')} /></Field><Field label="대상" req><input className="in" placeholder={tr === 'mid' ? '예: 중2' : '예: 고2'} value={f.target} onChange={set('target')} /></Field><Field label="학생 수"><input className="in" type="number" value={f.students} onChange={set('students')} /></Field><Field label="필요 강사 수" req><input className="in" type="number" min="2" value={f.instructors} onChange={set('instructors')} /></Field></div>
      <div className="f"><span>희망 분야</span><div className="checks">{trFields(fields, tr).map((x) => <Chk key={x.id} on={f.fields.includes(x.id)} onChange={(v) => setF({ ...f, fields: v ? [...f.fields, x.id] : f.fields.filter((y) => y !== x.id) })}>{x.name}</Chk>)}</div></div>
      <Field label="예산"><input className="in" placeholder="예: 총 400만원 / 미정" value={f.budget} onChange={set('budget')} /></Field>
      <Field label="요청사항"><textarea className="in" placeholder="운영 방식, 장소, 꼭 필요한 조건 등" value={f.memo} onChange={set('memo')} /></Field>
      <div className="row" style={{ gap: 10, alignItems: 'center' }}><button className="btn pri" disabled={busy} onClick={() => run(async () => {
        await api.post('/api/teacher/programs', { ...f, instructors: +f.instructors || 0 })
        toast('의뢰가 접수됐어요. 담당자가 곧 연락드려요'); reload()
      })}>의뢰서 제출</button><span className="tiny muted">강사 1명만 필요하면 <Link to="/t/find">직접 찾기</Link>나 <Link to="/t/post-new">공고</Link>가 더 빨라요.</span></div></div>
    <h3 style={{ marginTop: 24 }}>내 의뢰 내역</h3>{d?.items.length ? <div className="card tbl-wrap"><table className="t"><tbody><tr><th>프로그램</th><th>일정</th><th>강사 수</th><th>상태</th></tr>{d.items.map((g) => <tr key={g.id}><td><b>{g.name}</b><div className="tiny muted">{g.target} · {g.students || '-'}명</div></td><td>{g.period}</td><td>{g.instructors}명</td><td>{progBadge(g.status)}</td></tr>)}</tbody></table></div> : <div className="empty small">아직 의뢰한 프로그램이 없어요</div>}</>
}

/* ---------- 내 정보 ---------- */
export function TMe() {
  const { me, t, refreshMe } = useT()
  const [jy, setJy] = useState(t.jobYears || 0)
  const [ev, setEv] = useState(t.evaluator)
  const [phone, setPhone] = useState(t.phone || '')
  const [busy, run] = useBusy()
  return <><div className="page-title"><h1>내 정보 · 교사 인증</h1></div><div className="card">
    <div className="grid g2 small"><div><span className="muted tiny">이름</span><br />{me.name}</div><div><span className="muted tiny">학교</span><br />{t.school} ({t.level}) <TrBadge tr={t.track} /></div><div><span className="muted tiny">이메일</span><br />{me.email}</div><div><span className="muted tiny">지역</span><br />{t.region}</div></div>
    <p className="tiny muted">학교급·학교·지역을 바꿔야 하면 <Link to="/t/ask">관리자에게 건의하기</Link>로 알려주세요.</p>
    <div className="sec" style={{ marginTop: 16 }}><b>인증 상태</b> {t.verify === 'approved' ? <span className="badge ok">인증 완료</span> : t.verify === 'rejected' ? <span className="badge no">반려</span> : <span className="badge wait">심사 중</span>}
      <p className="small muted">방법: {methodName(t.method)}{t.docName ? ` · 제출 서류: ${t.docName}` : ''}{t.rejectReason ? ` · 반려 사유: ${t.rejectReason}` : ''}</p>
      {t.verify === 'pending' && <p className="small">관리자가 인증을 확인하고 있어요. 끝나면 메일로 알려드려요.</p>}
      {t.verify === 'rejected' && <p className="small">서류 인증은 없어졌어요. <Link to="/teacher-code"><b>교사인증코드 발급 신청</b></Link>을 해주시면 관리자가 확인한 뒤 코드를 보내드려요. 잘 안 되면 <Link to="/t/ask">관리자에게 건의하기</Link>로 알려주세요.</p>}</div>
    <div className="sec" style={{ marginTop: 16 }}><b>연락처 · 시강 추천 참여</b><p className="small muted" style={{ margin: '4px 0 10px' }}>경력은 시강을 추천하실 때 운영진이 참고하는 정보예요. 다른 선생님이나 강사에게는 보이지 않아요.</p>
      <div className="grid g3"><Field label="학교 연락처" help="섭외를 확정한 강사에게만 보여요"><input className="in" value={phone} onChange={(e) => setPhone(e.target.value)} /></Field>
        <Field label={t.track === 'mid' ? '진로·학생 지도 업무 경력 (년)' : '취업·진로 업무 경력 (년)'} help="취업부·진로 담당·현장실습 지도를 맡은 기간을 합쳐서 적어주세요"><input className="in" type="number" min="0" max="45" value={jy} onChange={(e) => setJy(e.target.value)} /></Field>
        <div className="f"><b className="small" style={{ display: 'block', marginBottom: 6 }}>시강 추천 참여</b><Chk on={ev} onChange={setEv}>새 강사의 시강 추천에 참여할게요 (새 시강 알림 받기)</Chk></div></div>
      <button className="btn sm pri" disabled={busy} onClick={() => run(async () => { await api.put('/api/teacher/me', { jobYears: +jy || 0, evaluator: ev, phone }); toast('저장했어요'); refreshMe() })}>저장</button></div></div>
    <AccountBox /></>
}

export function AccountBox() {
  const { me, refreshMe, setMe } = useApp()
  const [o, setO] = useState(''); const [n, setN] = useState('')
  const [busy, run] = useBusy()
  return <div className="card" style={{ marginTop: 16 }}><h3 style={{ marginTop: 0 }}>계정</h3>
    <div className="grid g3"><Field label="지금 비밀번호"><input className="in" type="password" value={o} onChange={(e) => setO(e.target.value)} /></Field><Field label="새 비밀번호" help="8자 이상, 영문·숫자"><input className="in" type="password" value={n} onChange={(e) => setN(e.target.value)} /></Field>
      <div className="f" style={{ alignSelf: 'end' }}><button className="btn sm" disabled={busy} onClick={() => run(async () => { await api.post('/api/me/password', { old: o, new: n }); setO(''); setN(''); toast('비밀번호를 바꿨어요') })}>비밀번호 바꾸기</button></div></div>
    <div className="row" style={{ marginTop: 6 }}><Chk on={!me.unsubscribed} onChange={async (v) => { try { await api.post('/api/me/mail', { on: v }); refreshMe(); toast(v ? '알림 메일을 받아요' : '알림 메일을 끄었어요') } catch (e) { errToast(e) } }}>알림 메일 받기 (지원·선정·후기 요청 등)</Chk></div>
    <div className="row" style={{ marginTop: 14 }}><button className="btn sm red" onClick={() => openModal(<Withdraw onDone={() => { setMe(null); window.location.href = '/' }} />)}>회원 탈퇴</button></div></div>
}
function Withdraw({ onDone }) {
  const [pw, setPw] = useState('')
  const [busy, run] = useBusy()
  return <><h2>회원 탈퇴</h2><p className="small">탈퇴하면 이름·연락처·사진·서류 같은 개인정보는 지워지고 되돌릴 수 없어요. 이미 남긴 후기·글은 '탈퇴한 회원'으로 남아요.</p>
    <Field label="비밀번호 확인"><input className="in" type="password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
    <button className="btn red" disabled={busy} onClick={() => run(async () => { await api.post('/api/me/withdraw', { password: pw }); closeModal(); toast('탈퇴했어요'); onDone() })}>탈퇴하기</button></>
}

/* ---------- 시강 추천 ---------- */
function FairRules({ r, tr }) {
  const items = [
    ['강사잇다 회원 선생님이 추천해요', '강사가 강의할 학교의 선생님이 아니라, 강사잇다에 가입해 교사 인증을 마친 전국의 선생님들이 추천해요. 중학교 분야 시강은 중학교 선생님이, 직업계고 분야 시강은 직업계고 선생님이 맡고, 강사 계정과 이메일·전화번호가 같으면 추천할 수 없어요.'],
    ['강사마다 한 번만', '강사·분야마다 한 번만 추천하고, 제출하면 고칠 수 없어요.'],
    ['아는 강사는 건너뛰어요', '친분이 있거나 함께 일한 적이 있는 강사는 추천하지 않고 건너뛰어요. 불이익은 없어요.'],
    ['영상을 본 뒤에 점수를 줘요', `영상을 열고 끝까지 봤다고 확인해야 점수를 고를 수 있어요. 의견은 ${r.minOpinion}자 이상 써야 해요.`],
    ['다른 점수는 보이지 않아요', '다른 선생님의 점수를 모르는 상태에서 추천해요. 강사 본인에게는 점수·의견·추천한 선생님이 모두 비공개예요.'],
    ['치우친 점수는 빼고 계산해요', `${r.target}명이 모이면 ${r.trim ? '가장 높은 점수와 가장 낮은 점수를 10%씩 빼고 ' : ''}평균을 내요.${r.schoolCap ? ` 한 학교에서는 ${r.schoolCap}명까지만 반영해요.` : ''}`],
    ['기간 안에 모아요', `심사는 ${r.days}일 동안 열려요. 추천이 모자라면 운영진이 선생님들께 추천을 부탁드려요.`],
    [`${r.pass}점 이상이 기준이에요`, `평균 ${r.pass}점 이상(10점 만점)을 받은 강사만 그 분야의 ${TRACKS[tr]} 인증강사가 돼요.`],
  ]
  return <div className="grid g2" style={{ gap: 8 }}>{items.map(([a, b]) => <div key={a} className="rev" style={{ margin: 0 }}><b className="small">{a}</b><div className="tiny muted" style={{ marginTop: 2 }}>{b}</div></div>)}</div>
}

export function TCert() {
  const { tr, t } = useT()
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/teacher/certs')
  if (!d) return <Loading err={err} />
  const r = d.rule
  return <><VerifyBanner />
    <div className="page-title"><div><h1>최근 등록 강사 · 시강 추천</h1><div className="small muted">새로 등록한 강사의 10분 시강을 보고 1~10점으로 추천해주세요. {TRACKS[tr]} 분야 시강만 보여요. 평균 {r.pass}점 이상을 받은 강사만 '{TRACKS[tr]} 인증강사'가 돼요.</div></div></div>
    {d.block && t.verify === 'approved' && <div className="banner wait">{d.block}</div>}
    {!d.evaluator && !d.block && <div className="banner wait">시강 추천 참여가 꺼져 있어요. <Link to="/t/me">내 정보에서 켜기</Link></div>}
    <h3>추천을 기다리는 강사 {d.open.length}명</h3>
    {d.open.length ? <div className="grid g2">{d.open.map((c) => <div key={c.id} className="card"><div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><Avatar p={c.instructor} size={52} /><div style={{ flex: 1, minWidth: 0 }}><div className="row between"><b>{c.instructor.name}</b><span className="tiny muted">{c.createdAt} 등록</span></div>
      <div className="tiny muted">강의경력 {c.instructor.career} · {c.instructor.region}</div><div className="chips"><span className="chip">{c.field}</span></div>
      <div className="small" style={{ fontWeight: 700 }}>{c.title}</div>{pbar(c.n, c.target)}
      <button className="btn pri sm" style={{ marginTop: 10 }} onClick={() => nav('/t/cert/' + c.id)}>10분 시강 보고 추천하기</button></div></div></div>)}</div>
      : <div className="empty small">{d.block ? '지금은 추천할 수 없어요' : '지금은 추천할 강사가 없어요. 새 강사가 영상을 올리면 알려드릴게요.'}</div>}
    <h3 style={{ marginTop: 26 }}>공정한 심사를 위해 이렇게 운영해요</h3><FairRules r={r} tr={tr} />
    <h3 style={{ marginTop: 26 }}>내가 추천한 강사 {d.done.length}명</h3>
    {d.done.length ? <><div className="card tbl-wrap"><table className="t"><tbody><tr><th>강사</th><th>분야</th><th>내 점수</th><th>추천일</th><th>심사 결과</th></tr>{d.done.map((e, i) => <tr key={i}><td><b>{e.name}</b></td><td className="small">{e.field}</td><td><Stars n={e.score} /></td><td className="small">{e.date}</td><td>{['certified', 'held'].includes(e.status) ? <CertBadge s={e.status} /> : <span className="badge">심사 중</span>}</td></tr>)}</tbody></table></div><p className="tiny muted">다른 선생님의 점수는 공개되지 않아요. 내가 준 점수만 보여요.</p></> : <div className="empty small">아직 추천한 강사가 없어요</div>}
    {d.skipped.length > 0 && <p className="small muted" style={{ marginTop: 14 }}>아는 사이라 건너뛴 강사: {d.skipped.join(', ')}</p>}</>
}

export function TCertForm() {
  const { id } = useParams()
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/teacher/certs/' + id)
  const [conf, setConf] = useState('')
  const [opened, setOpened] = useState(false)
  const [watched, setWatched] = useState(false)
  const [score, setScore] = useState(0)
  const [op, setOp] = useState('')
  const [busy, run] = useBusy()
  const back = <Link to="/t/cert" className="small">← 최근 등록 강사</Link>
  if (!d) return <><div className="page-title"><div>{back}<h1>시강 추천</h1></div></div><Loading err={err} /></>
  const c = d.cert, r = d.rule
  if (d.state === 'done') return <><div className="page-title"><div>{back}<h1>이미 추천했어요</h1></div></div><div className="empty">{c.instructor.name} 강사는 이미 추천하셨어요. 추천은 한 번만 할 수 있어요.</div></>
  if (d.state === 'closed') return <><div className="page-title"><div>{back}<h1>추천이 마감됐어요</h1></div></div><div className="empty">선생님 {r.target}명의 추천이 모여 심사가 마감됐어요.</div></>
  if (d.block) return <><div className="page-title"><div>{back}<h1>시강 추천</h1></div></div><div className="banner wait">{d.block}</div></>
  if (d.state === 'track') return <><div className="page-title"><div>{back}<h1>시강 추천</h1></div></div><div className="empty">이 시강은 {d.trackName} 분야라서 {d.trackName} 선생님이 추천해요.</div></>
  const formOn = conf === 'none' && watched
  return <><div className="page-title"><div>{back}<h1>시강 추천</h1></div></div>
    <div className="card">
      <div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><Avatar p={c.instructor} size={64} /><div style={{ flex: 1, minWidth: 0 }}><h2 style={{ margin: 0 }}>{c.instructor.name}</h2><div className="small muted">강의경력 {c.instructor.career} · {c.instructor.region}</div><div className="chips"><span className="chip">심사 분야 · {c.field}</span></div><div style={{ fontWeight: 700 }}>{c.title}</div>{c.intro && <div className="small muted">{c.intro}</div>}</div></div>
      <div className="banner info small" style={{ margin: '16px 0' }}>이 추천은 <b>강사 본인에게 공개되지 않아요.</b> 점수와 의견은 운영진만 보고, 다른 선생님에게도 보이지 않아요.</div>
      <div className="gate"><b>① 이 강사와 아는 사이인가요?</b>
        <div className="checks" style={{ marginTop: 8 }}><Chk type="radio" name="ce-conf" on={conf === 'none'} onChange={() => setConf('none')}>개인적인 친분이나 함께 일한 적이 없어요</Chk><Chk type="radio" name="ce-conf" on={conf === 'yes'} onChange={() => setConf('yes')}>아는 사이예요</Chk></div>
        {conf === 'yes' && <div style={{ marginTop: 10 }}><p className="small" style={{ margin: '0 0 8px' }}>공정한 심사를 위해 아는 강사는 다른 선생님께 맡겨주세요. 건너뛰어도 불이익은 없어요.</p><button className="btn sm" onClick={() => run(async () => { await api.post(`/api/teacher/certs/${id}/skip`); toast('건너뛰었어요. 공정한 심사에 협조해주셔서 감사해요'); nav('/t/cert') })}>이 강사 건너뛰기</button></div>}</div>
      <div className="gate" style={{ marginTop: 10, opacity: conf === 'yes' ? 0.4 : 1 }}><b>② 10분 시강 영상 보기</b>
        <p className="small muted" style={{ margin: '4px 0 10px' }}>유튜브 일부 공개 영상이에요. 새 창에서 열려요. 학교 내부망에서 유튜브가 막혀 있으면 휴대폰으로 열어주세요.</p>
        <a className="video" href={c.url} target="_blank" rel="noopener noreferrer" onClick={() => setOpened(true)}><span className="play">▶</span><span><b>{c.title}</b><br /><span className="tiny muted">10분 시강 · 유튜브에서 보기</span></span></a>
        <label className="row small" style={{ gap: 6, marginTop: 10, cursor: 'pointer' }}><input type="checkbox" disabled={!opened} checked={watched} onChange={(e) => setWatched(e.target.checked)} style={{ accentColor: 'var(--pri)' }} /> 영상을 끝까지 시청했어요</label>
        <div className="tiny muted">{opened ? '끝까지 보셨으면 체크해주세요.' : '영상을 먼저 열어야 체크할 수 있어요.'}</div></div>
      <fieldset className="art-form" disabled={!formOn} style={{ marginTop: 16 }}>
        <div className="f"><span>③ 점수 <em>*</em> <span className="muted" style={{ fontWeight: 400 }}>(10점이 가장 높아요)</span></span>
          <div className="s10">{[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => <label key={n}><input type="radio" name="ce-score" checked={score === n} onChange={() => setScore(n)} />{n}</label>)}</div>
          <div className="s10-guide"><span>1~4 아쉬워요</span><span>5~6 보통</span><span>7~8 좋아요</span><span>9~10 우리 학교에 꼭 모시고 싶어요</span></div></div>
        <label className="f"><span>④ 선생님 의견 <em>*</em> <span className="muted" style={{ fontWeight: 400 }}>({r.minOpinion}자 이상)</span></span>
          <textarea className="in" placeholder="학생들 앞에 섰을 때 어떨지, 좋았던 점과 아쉬운 점을 자유롭게 적어주세요" value={op} onChange={(e) => setOp(e.target.value)} /><div className="help"><b>{op.trim().length}</b>자 · 심사할 때 가장 중요하게 읽는 부분이에요</div></label>
        <button className="btn pri" disabled={busy} onClick={() => run(async () => {
          if (!score) { toast('1~10점 중에서 점수를 골라주세요'); return }
          if (op.trim().length < r.minOpinion) { toast(`의견을 ${r.minOpinion}자 이상 적어주세요 (지금 ${op.trim().length}자)`); return }
          const x = await api.post(`/api/teacher/certs/${id}/recommend`, { score, opinion: op, watched: true, conflict: 'none' })
          toast(x.full ? `추천 감사해요! ${x.target}명이 모여 심사가 마감됐어요` : `추천 감사해요! (${x.n}/${x.target}명)`); nav('/t/cert')
        })}>추천 제출 (제출 후에는 고칠 수 없어요)</button>
      </fieldset></div></>
}

/* ---------- 일정 신청 내역 ---------- */
export function TBook() {
  const nav = useNavigate()
  const [d, , err] = useLoad('/api/teacher/bookings')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><div><h1>강사 일정 신청 내역</h1><div className="small muted">프로 강사가 올린 가능 일정에 신청한 내역이에요. 강사님이 남겨주신 번호로 직접 연락드려요.</div></div><button className="btn" onClick={() => nav('/t/find')}>특강 강사 찾기</button></div>
    <div className="cal-guide book-guide">
      <div className="cal-guide-key"><b>신청 후에는 강사님이 직접 연락드려요.</b> 신청서에 남긴 전화번호로 오는 연락을 확인해주세요.</div>
      <ol className="cal-steps"><li><b>신청</b> · 강사 프로필의 「강의 가능 일정」에서 날짜를 골라 신청해요. 연락처와 학교 정보는 그 강사님에게 전달돼요.</li>
        <li><b>강사님 연락</b> · 신청서에 남기신 번호로 강사님이 직접 연락해서 강의 내용·시간·강사료 등을 조율해요.</li>
        <li><b>확정</b> · 강사님이 일정을 확정하면 아래 상태가 「확정」으로 바뀌어요.</li></ol>
      <div className="book-legend small"><span className="tiny muted">상태 뜻</span>
        <span><span className="badge wait">강사 확인 중</span> 신청이 강사님께 전달됐어요</span>
        <span><span className="badge blue">연락 완료</span> 강사님이 연락했다고 표시했어요</span>
        <span><span className="badge ok">확정</span> 강의 일정이 정해졌어요</span>
        <span><span className="badge">일정 불가</span> 강사님이 어렵다고 했거나, 같은 날짜·시간대에 다른 신청이 먼저 확정됐어요</span></div></div>
    {d.items.length ? <div className="card tbl-wrap"><table className="t"><tbody><tr><th>강사</th><th>일정</th><th>주제 · 대상</th><th>내가 남긴 연락처</th><th>상태</th></tr>{d.items.map((b) => <tr key={b.id}><td><div className="row" style={{ flexWrap: 'nowrap' }}><Avatar p={b.instructor} size={32} /><b className="small" style={{ cursor: 'pointer' }} onClick={() => openProfile(b.instructor.id, 'teacher')}>{b.instructor.name}</b></div></td><td className="small nw">{dlabel(b.date)} {b.part}</td><td className="small">{b.topic} · {b.target} · {b.hours}시간</td><td className="small nw">{b.phone}</td><td><span className={'badge ' + (b.status === '확정' ? 'ok' : b.status === '불가' ? '' : b.status === '연락 완료' ? 'blue' : 'wait')}>{b.status === '신청' ? '강사 확인 중' : b.status === '불가' ? '일정 불가' : b.status}</span></td></tr>)}</tbody></table></div>
      : <div className="empty">아직 신청한 일정이 없어요. 프로 강사 프로필에서 가능한 날짜를 눌러 신청할 수 있어요.</div>}</>
}
