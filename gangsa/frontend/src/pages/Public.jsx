import React, { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { api, teacherCode } from '../api.js'
import { Avatar, Field, TRACKS, TRACK_IC, errToast, toast, useApp, won, perMonth, useBusy, openModal, closeModal } from '../ui.jsx'

const HOME = { teacher: '/t/home', instructor: '/i/profile', admin: '/a/home' }

// 교사 인증 방식 개정(교사인증코드) 약관·개인정보 표 시행일. 한 곳에서만 바꾼다 — 배포 때 '공지일 + 7일'로 확정할 것.
export const CODE_TERMS_DATE = '2026-12-14'
const todayStr = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
const codeTermsOn = () => todayStr() >= CODE_TERMS_DATE
// 발급 신청서 보관 기간 안내(신청 화면·개인정보 표 같은 문구)
const CODE_REQ_KEEP = '가입하면 회원 정보로 옮겨 탈퇴할 때까지, 반려되거나 가입하지 않은 신청은 처리한 날부터 1년'

export function TopBar() {
  const nav = useNavigate()
  return <div className="top"><div className="top-in"><div className="logo" onClick={() => nav('/')}>강사<span>잇다</span></div>
    <span className="logo-tag">현직 교사가 검증한 강사님들</span><div style={{ flex: 1 }} />
    <button className="btn sm" onClick={() => nav('/login/teacher')}>선생님 로그인</button>
    <button className="btn sm" onClick={() => nav('/login/instructor')}>강사 로그인</button></div></div>
}

export function Footer() {
  const { settings } = useApp()
  const o = settings.operator || {}
  return <footer className="foot"><div className="foot-in">
    <div><b>강사잇다</b> · 현직 교사가 검증한 강사님들 · 중학교·직업계고</div>
    <div className="tiny muted">{[o.company && `운영: ${o.company}`, o.ceo && `대표 ${o.ceo}`, o.bizNo && `사업자등록번호 ${o.bizNo}`,
      o.mailOrderNo && `통신판매업 ${o.mailOrderNo}`, o.address, o.phone && `문의 ${o.phone}`, o.email].filter(Boolean).join(' · ')}</div>
    <div className="tiny"><Link to="/terms">이용약관</Link> · <Link to="/privacy"><b>개인정보처리방침</b></Link></div>
  </div></footer>
}

/* ---------- 사이트 소개 · 멤버십 카드 (첫 화면·멤버십 화면 공통) ---------- */
const certWho = <>중학교 분야는 <b>중학교 선생님</b>이, 직업계고 분야는 <b>직업계고 선생님</b>이</>
export const certPerks = () => [['🔝', '검색 맨 위 노출', '인증받은 학교급의 선생님이 강사를 찾을 때 인증강사가 항상 맨 위에 나와요. 인증강사끼리는 기본으로 평점 높은 순이에요'],
  ['🏕️', '학교 캠프 우선 섭외', '학교가 강사 여러 명을 한꺼번에 요청하는 캠프·진로주간은 저희가 대신 섭외하는데, 이때 인증강사님께 먼저 연락드려요'],
  ['✔', '인증 표시', '이름 옆 인증 표시와 인증 시강 영상이 프로필에 걸려요']]

export function PricingCards({ cur }) {
  const { settings, me } = useApp()
  const nav = useNavigate()
  const r = settings.rule, L = settings.limits, PR = settings.price
  const pickPlan = (pl) => {
    if (!me) { toast('강사로 가입·로그인한 뒤 신청할 수 있어요'); nav('/signup/instructor'); return }
    if (me.role !== 'instructor') { toast('프로 멤버십은 강사 계정에서 신청할 수 있어요'); return }
    openModal(<ProRequest pl={pl} />)
  }
  return <div className="grid g2">
    <div className="price"><div className="row between"><h3 style={{ margin: 0 }}>무료</h3>{cur === 'free' && <span className="badge ok">이용 중</span>}</div><div className="amt">0원</div><div className="small muted">누구나 프로필을 등록하고 노출될 수 있어요</div>
      <ul><li>프로필 등록 · 선생님 검색·베스트 노출</li><li>이메일 주소 공개 (인증된 선생님께)</li><li>공고 열람 · <b>한 달에 {L.freeAppsPerMonth}건 지원</b> (계획서는 글로 작성)</li><li>새 공고 주 1회 이메일 요약</li><li>이번 주 프로필 조회 수</li>
        <li>특성화고신문 기사 신청 월 {L.articlesFree}건 (직업계고 강의)</li>
        <li className="x">인증강사 도전 (중학교·직업계고) · 검색 맨 위 노출 · 캠프 우선 섭외</li><li className="x">공고 무제한 지원 · 파일 첨부</li><li className="x">전화번호 공개 · 일정 캘린더</li><li className="x">내 분야·지역 공고 알림 메일</li><li className="x">현장 강의 영상 1~{L.proVideos}개</li><li className="x">분야별 교육계획서</li><li className="x">상세 조회 통계</li></ul></div>
    <div className="price hl"><div className="row between"><h3 style={{ margin: 0 }}>프로 <span className="badge pro">추천</span></h3>{cur === 'pro' && <span className="badge ok">이용 중</span>}</div>
      <div className="amt">{won(PR.proMonth)}<span className="small muted" style={{ fontWeight: 400 }}> / 월</span></div>
      <div className="small muted">강의 한 건만 섭외돼도 몇 달 치가 회수되는 가격</div>
      <div className="plan-list">{PR.plans.map((pl) => <button type="button" key={pl.m} className={'plan-row pick ' + (pl.best ? 'best' : '')} onClick={() => pickPlan(pl)} title={`${pl.label} 프로 신청하기`}><span><b>{pl.label}</b>{pl.tag && <> <span className={'badge ' + (pl.best ? 'pro' : 'ok')}>{pl.tag}</span></>}</span><span style={{ textAlign: 'right' }}><b>{won(pl.total)}</b><span className="tiny muted" style={{ display: 'block' }}>월 {won(perMonth(pl))}</span></span><span className="pick-go">신청 ›</span></button>)}</div>
      <div className="tiny muted plan-hint">기간을 누르면 프로를 신청할 수 있어요.</div>
      <div className="pro-cert"><div className="tiny" style={{ fontWeight: 800, letterSpacing: 1, color: 'var(--pri)' }}>프로 회원만 · 중학교·직업계고 인증강사</div>
        <p className="small" style={{ margin: '6px 0 8px' }}>10분 시강 영상을 올리면 {certWho} {r.target}명씩 보고 추천해요. <b>추천 점수 {r.pass}점 이상</b>(10점 만점)이면 인증강사가 돼요.</p>
        <ul style={{ margin: 0 }}>{certPerks().map((x) => <li key={x[1]}><b>{x[1]}</b> — {x[2]}</li>)}</ul></div>
      <ul><li>무료 기능 전부</li><li><b>공고 지원 무제한</b> · 강의계획서·제안서 파일 첨부</li><li><b>내 분야·지역 공고 알림 메일</b> — 공고가 올라오면 바로 메일로 알려드려요</li><li><b>전화번호 공개</b> — 선생님이 바로 전화해요</li><li><b>일정 캘린더 공유</b> — 선생님이 날짜를 골라 바로 신청해요</li><li><b>분야별 교육계획서</b> — 고른 분야마다 1개씩 올리면 인증된 선생님이 미리 보고 섭외해요</li><li><b>현장 강의 영상 1~{L.proVideos}개</b> — 1분 영상으로 실제 수업 모습을 보여줘요 (프로 전용)</li><li><b>특성화고신문 기사 월 {L.articlesPro}건</b> (직업계고 강의) + 학교 보도자료 초안 자동 작성</li><li><b>상세 조회 통계</b> — 조회 추이, 지역·학교급, 검색 노출</li></ul>
      <div className="tiny muted" style={{ marginTop: 10 }}>강의 후 선생님 평점은 무료·프로 똑같이 매겨져요. 프로가 끝나면 인증 표시와 맨 위 노출이 잠시 꺼지고, 다시 시작하면 바로 돌아와요.</div></div>
  </div>
}

// 카드 결제(2차) 전까지: 기간을 골라 신청하면 운영진이 확인하고 프로 기간을 넣어 준다
export function ProRequest({ pl }) {
  const { settings, me } = useApp()
  const nav = useNavigate()
  const [memo, setMemo] = useState('')
  const [busy, run] = useBusy()
  const pro = me?.instructor?.pro
  return <><h2>프로 {pl.label} 신청</h2>
    <div className="sec" style={{ margin: '10px 0 14px' }}><div className="row between"><b>{pl.label}{pl.tag && <> <span className={'badge ' + (pl.best ? 'pro' : 'ok')}>{pl.tag}</span></>}</b><b style={{ fontSize: 20 }}>{won(pl.total)}</b></div><div className="tiny muted">월 {won(perMonth(pl))}{pro ? ` · 지금 프로 기간(~${me.instructor.proUntil}) 뒤에 이어 붙어요` : ''}</div></div>
    {settings.promoText && <div className="banner info small">🎁 {settings.promoText}</div>}
    <p className="small">카드 결제는 준비 중이에요. 신청하시면 운영진이 확인한 뒤 연락드리고 프로 기간을 넣어드려요. 진행 상황은 「관리자에게 건의하기」에서 답변으로 볼 수 있고, 메일로도 알려드려요.</p>
    <Field label="남길 말 (선택)"><textarea className="in" style={{ minHeight: 70 }} placeholder="예: 세금계산서가 필요해요 / 출시 프로모션 신청해요" value={memo} onChange={(e) => setMemo(e.target.value)} /></Field>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => {
      await api.post('/api/inquiries', { type: '멤버십 신청', title: `프로 멤버십 ${pl.label} 신청 (${won(pl.total)})`, body: `${pl.label} · ${won(pl.total)} (월 ${won(perMonth(pl))})\n${pro ? `지금 프로 기간: ~${me.instructor.proUntil}\n` : ''}${memo ? '남긴 말: ' + memo : ''}`.trim() })
      closeModal(); toast('신청했어요. 운영진이 확인하고 연락드릴게요'); nav('/i/ask')
    })}>{pl.label} 신청하기</button></>
}

function SiteIntro() {
  const { settings } = useApp()
  const r = settings.rule, L = settings.limits
  const [tab, setTab] = useState('t')
  const nav = useNavigate()
  const steps = (l) => <div className="intro-steps">{l.map(([n, h, b]) => <div key={n} className="intro-step"><span className="intro-no">{n}</span><b>{h}</b><p>{b}</p></div>)}</div>
  return <section className="card intro" style={{ marginTop: 22 }}>
    <div className="row between" style={{ alignItems: 'flex-end', gap: 12, marginBottom: 16 }}><div><div className="tiny muted" style={{ fontWeight: 700, letterSpacing: 1 }}>사이트 소개</div><h2 style={{ margin: '4px 0 0' }}>강사잇다는 이렇게 써요</h2></div>
      <div className="seg intro-seg"><button className={tab === 't' ? 'on' : ''} onClick={() => setTab('t')}>👩‍🏫 선생님용</button><button className={tab === 'i' ? 'on' : ''} onClick={() => setTab('i')}>🎤 강사용</button></div></div>
    {tab === 't' ? <div>
      <div className="intro-head"><div><h3>믿을 만한 강사를, 선생님들의 추천으로 고르세요</h3><p className="small muted">강사 찾기부터 섭외, 후기까지 한곳에서 해요. 선생님은 <b>모든 기능이 무료</b>예요.</p></div>
        <div className="row"><button className="btn pri" onClick={() => nav('/signup/teacher')}>선생님 무료 가입</button><button className="btn" onClick={() => nav('/login/teacher')}>로그인</button></div></div>
      {steps([['1', '교사 인증', '교사인증코드 발급을 신청하면 관리자가 확인한 뒤 메일로 8자리 코드를 보내드려요. 이 코드로 가입하면 인증이 끝나요. 서류는 받지 않아요.'],
        ['2', '강사 찾기', '분야·지역으로 검색하면 인증강사가 맨 위, 그다음은 평점 높은 순이에요. 평점·후기·분야별 교육계획서를 보고 고르세요.'],
        ['3', '섭외하기', '공고를 올려 지원자를 비교하거나, 강사 일정 캘린더에서 빈 날을 바로 신청해요. 강사 여러 명이 필요한 캠프는 저희가 대신 섭외해요.'],
        ['4', '후기·추천', '강의가 끝나면 10점 만점으로 후기를 남겨요. 새 강사의 10분 시강을 보고 추천해 인증강사 선정에도 참여할 수 있어요.']])}
      <div className="intro-note">🏫 <b>중학교 선생님</b>은 중학생용 분야 강사만, 🏭 <b>직업계고 선생님</b>은 직업계고 분야 강사만 보여서 우리 학교에 맞는 강사를 바로 찾을 수 있어요.</div></div>
      : <div>
        <div className="intro-head"><div><h3>학교가 먼저 찾는 강사가 되세요</h3><p className="small muted">중학교·직업계고 선생님들이 강사를 찾고 있어요. <b>프로필 등록은 무료</b>예요.</p></div>
          <div className="row"><button className="btn pri" onClick={() => nav('/signup/instructor')}>강사 무료 등록</button><button className="btn" onClick={() => document.getElementById('intro-price')?.scrollIntoView({ behavior: 'smooth' })}>멤버십 보기</button></div></div>
        {steps([['1', '프로필 등록', `중학교·직업계고 탭에서 각각 최대 ${L.maxFields}개 분야를 골라요. 목록에 없는 분야는 「기타」로 직접 적을 수 있어요.`],
          ['2', '공고 지원', `선생님이 올린 공고에 지원해요. 무료는 월 ${L.freeAppsPerMonth}회, 프로는 무제한에 파일 첨부와 분야·지역 알림 메일까지 받아요.`],
          ['3', '신뢰 쌓기', `프로는 현장 강의 영상 1~${L.proVideos}개, 분야별 교육계획서, 일정 캘린더, 전화번호로 선생님이 바로 연락하게 만들어요.`],
          ['4', '인증강사 되기', `프로라면 10분 시강 영상으로 도전해요. 강사잇다에 가입한 선생님 ${r.target}명이 영상을 보고 추천해 평균 ${r.pass}점 이상, 대표 승인을 받으면 검색 맨 위·캠프 우선 섭외. 못 미치면 ${r.cooldown}일 뒤 다시 도전해요.`]])}
        <div className="intro-note">📰 직업계고에서 한 강의는 <b>특성화고신문 기사</b>로 월 {L.articlesPro}건까지 신청할 수 있어요 (프로).</div></div>}
  </section>
}

export function Landing() {
  const { settings, me } = useApp()
  const nav = useNavigate()
  const r = settings.rule
  const [pv, setPv] = useState(null)
  useEffect(() => { api.get('/api/public/landing').then(setPv).catch(() => setPv({ instructors: [] })) }, [])
  return <>
    <TopBar />
    <div style={{ maxWidth: 1240, margin: '0 auto', padding: '22px 20px 60px' }}>
      {me && <div className="banner info small">로그인되어 있어요. <a href="#" onClick={(e) => { e.preventDefault(); nav(HOME[me.role]) }}>내 화면으로 가기 →</a></div>}
      <div className="hero"><div style={{ position: 'relative', zIndex: 1 }}>
        <div className="tiny" style={{ letterSpacing: 1, opacity: 0.8, fontWeight: 700 }}>강사잇다 · 현직 교사가 검증한 강사님들</div>
        <h1>학교가 찾는 강사,<br />선생님이 직접 보고 추천한 강사로.</h1>
        <p>강사잇다에 가입해 교사 인증을 마친 선생님 {r.target}명이 강사의 10분 시강 영상을 직접 보고 추천해요(중학교 분야는 중학교 선생님, 직업계고 분야는 직업계고 선생님). 이 추천을 받은 인증강사는 검색에서 먼저 보여요. 공고를 올리면 강사가 강의계획서로 지원하고, 강의가 끝나면 선생님이 후기를 남겨요. 평점은 인증된 선생님만 볼 수 있어요. 여러 명이 필요한 캠프는 저희가 직접 섭외해드립니다.</p>
        <div className="row" style={{ marginTop: 18 }}><button className="btn acc" onClick={() => nav('/login/teacher')}>선생님 로그인</button><button className="btn" style={{ background: '#fff', color: 'var(--pri)', borderColor: '#fff' }} onClick={() => nav('/login/instructor')}>강사 로그인</button>
          <button className="btn" style={{ background: 'transparent', color: '#fff', borderColor: 'rgba(255,255,255,.5)' }} onClick={() => nav('/signup/teacher')}>선생님 무료 가입</button><button className="btn" style={{ background: 'transparent', color: '#fff', borderColor: 'rgba(255,255,255,.5)' }} onClick={() => nav('/signup/instructor')}>강사 무료 등록</button></div>
      </div></div>
      <SiteIntro />
      <div className="grid g2" style={{ marginTop: 22, alignItems: 'start' }}>
        <div className="card"><h3>강사잇다의 강사님들</h3><p className="small muted">선생님 추천과 후기를 받은 강사님들을 미리 만나보세요. 평점·후기·연락처는 교사 인증을 마친 선생님께만 보여요.</p>
          {!pv ? <div className="empty small">불러오는 중…</div> : pv.instructors.length ? <div className="grid" style={{ gap: 8 }}>{pv.instructors.map((p) =>
            <div key={p.id} className="demo-acc" onClick={() => nav('/login/teacher')}><Avatar p={p} size={40} /><div style={{ minWidth: 0 }}><b>{p.name}</b> {p.cert && <span className="cert-mark">✔ 인증강사</span>} <span className="small muted">{p.region}</span>
              <div className="tiny muted">{p.fields.join(' · ')}</div><div className="tiny" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>“{p.appeal}”</div></div></div>)}</div>
            : <div className="empty small">강사님들이 곧 모여요. <Link to="/signup/instructor">강사 무료 등록 →</Link></div>}</div>
        <div className="card"><h3>선생님 인증은 이렇게 해요</h3>
          <ol className="small" style={{ paddingLeft: 18, margin: 0 }}>
            <li><b>교사인증코드 발급 신청</b> — 이름·학교·학교급·지역·이메일·휴대폰을 적어 신청해요. 서류는 올리지 않아요.</li>
            <li><b>관리자 확인</b> — 관리자가 학교 대표번호로 재직 여부를 확인하거나 신청 내용을 보고 승인해요.</li>
            <li><b>코드로 가입</b> — 신청한 이메일로 8자리 코드가 가요(7일 동안 한 번만 쓸 수 있어요). 코드로 가입하면 바로 인증 교사가 돼요.</li>
          </ol>
          <div className="row" style={{ marginTop: 10 }}><button className="btn sm pri" onClick={() => nav('/teacher-code')}>교사인증코드 발급 신청</button><button className="btn sm" onClick={() => nav('/signup/teacher')}>코드 받았어요 · 가입하기</button></div>
          <p className="tiny muted" style={{ marginTop: 10 }}>평점·후기·연락처와 공고 등록은 인증된 선생님께만 열려요.</p></div>
      </div>
      <h2 id="intro-price" style={{ margin: '34px 0 14px', scrollMarginTop: 80 }}>강사 멤버십</h2>
      <PricingCards cur={null} />
    </div>
    <Footer />
  </>
}

/* ---------- 로그인 ---------- */
export function LoginPage({ role }) {
  const t = role === 'teacher', k = t ? 't' : 'i'
  const { setMe, refreshMe } = useApp()
  const nav = useNavigate()
  const loc = useLocation()
  const [tr, setTr] = useState('voc')
  const [email, setEmail] = useState(() => localStorage.getItem('gs_last_' + role) || '')
  const [pw, setPw] = useState('')
  const [show, setShow] = useState(false)
  const [keep, setKeep] = useState(true)
  const [err, setErr] = useState('')
  const [needEmail, setNeedEmail] = useState(false)
  const [busy, run] = useBusy()
  useEffect(() => { setErr(''); setNeedEmail(false) }, [role])
  const go = () => run(async () => {
    setErr(''); setNeedEmail(false)
    if (!email || !pw) { setErr('이메일과 비밀번호를 입력해주세요.'); return }
    try {
      const r = await api.post('/api/auth/login', { role, email, password: pw, keep })
      if (keep) localStorage.setItem('gs_last_' + role, email); else localStorage.removeItem('gs_last_' + role)
      setMe(r.me); refreshMe()
      toast(`${r.me.name}${t ? ' 선생님' : ' 강사님'}, 환영해요!`)
      nav(loc.state?.from || HOME[r.me.role])
    } catch (e) {
      if (e.code === 'need_email') setNeedEmail(true)
      if (e.code === 'teacher' || e.code === 'instructor') { setErr(<>{e.message} <a href="#" onClick={(ev) => { ev.preventDefault(); nav(e.code === 'teacher' ? '/login/teacher' : '/login/instructor') }}>이동</a></>); return }
      setErr(e.message)
    }
  })
  const resend = async () => { try { const r = await api.post('/api/auth/resend-verify', { email }); toast('확인 메일을 다시 보냈어요'); if (r.devLink) devLinkModal(r.devLink) } catch (e) { errToast(e) } }
  const deco = t
    ? <svg className="lg-deco" viewBox="0 0 340 340"><circle cx="190" cy="150" r="150" fill="#f2a93b" /><rect x="88" y="120" width="190" height="130" rx="10" fill="#0c4b3b" /><rect x="100" y="132" width="166" height="96" rx="4" fill="#146b54" /><path d="M118 160h70M118 180h110M118 200h50" stroke="#e4f1ec" strokeWidth="6" strokeLinecap="round" /><path d="M236 150l10 10 18-22" stroke="#f2a93b" strokeWidth="7" fill="none" strokeLinecap="round" strokeLinejoin="round" /><rect x="170" y="250" width="26" height="40" fill="#0c4b3b" /><rect x="128" y="286" width="110" height="10" rx="5" fill="#0c4b3b" /><g fill="#fff"><path d="M60 92l6 14 15 2-11 10 3 15-13-8-13 8 3-15-11-10 15-2z" opacity=".9" /></g></svg>
    : <svg className="lg-deco" viewBox="0 0 340 340"><circle cx="190" cy="150" r="150" fill="#f2a93b" /><rect x="146" y="70" width="64" height="110" rx="32" fill="#1c2430" /><rect x="158" y="84" width="40" height="50" rx="20" fill="#3a4556" /><path d="M122 150c0 40 25 62 56 62s56-22 56-62" stroke="#1c2430" strokeWidth="12" fill="none" strokeLinecap="round" /><rect x="172" y="212" width="12" height="44" fill="#1c2430" /><rect x="132" y="252" width="92" height="12" rx="6" fill="#1c2430" /><g stroke="#fff" strokeWidth="6" strokeLinecap="round" opacity=".9"><path d="M262 104q16 26 0 52" /><path d="M282 88q28 42 0 84" /></g><g fill="#fff"><path d="M64 70l5 12 13 2-9 9 2 13-11-7-11 7 2-13-9-9 13-2z" opacity=".85" /></g></svg>
  const feats = t
    ? [['⭐', '인증 교사만 보는 평점·후기', '다른 선생님이 남긴 진짜 후기로 강사를 고르세요'], ['📋', '공고 한 번이면 계획서가 모여요', '강사들이 강의계획서로 지원하고, 프로필과 함께 비교'], ['🤝', '여러 명 필요하면 섭외 대행', '캠프·진로주간은 저희가 섭외하고 회사와 한 번에 계약']]
    : [['🪪', '프로필 등록은 무료', '전문분야·경력·강점을 올리면 전국 선생님이 검색해요'], ['📨', '공고 보고 바로 지원', '강의계획서·제안서를 첨부해 학교에 제안하세요'], ['📰', '특성화고신문 기사 게재', '강의 후기를 올리면 기사로 실려 홍보가 돼요']]
  return <div className="lg">
    <div className={'lg-art ' + k}>{deco}
      <div className="logo" style={{ position: 'relative', zIndex: 2, cursor: 'pointer' }} onClick={() => nav('/intro')}>강사<span>잇다</span> <span className="tiny" style={{ fontWeight: 500, opacity: 0.7, letterSpacing: 0 }}>{t ? 'for 선생님' : 'for 강사'}</span></div>
      <h1>{t ? <>좋은 강사,<br /><em>선생님들의 추천</em>으로<br />고르세요.</> : <>학교가 먼저 찾는<br /><em>강사</em>가<br />되어보세요.</>}</h1>
      <p className="lead">{t ? '중학교·직업계고 수업에 맞는 외부 강사를 찾고, 공고하고, 후기까지 한 곳에서.' : '중학교·직업계고 선생님들이 매일 강사를 찾고 있어요. 프로필 하나로 시작하세요.'}</p>
      <div className="lg-cert"><div className="lg-cert-seal">✔</div><div><span className="lg-cert-tag">현직 교사 인증</span>
        <p>{t ? <>강사잇다에 가입한 현장 선생님들이 시강 영상을 직접 보고 인증한 <em>검증된 강사님들</em>을 섭외하실 수 있습니다.</> : <>강사잇다에 오신 강사님들은 강사잇다에 가입한 현장 선생님들에게 인증을 받아 <em>검증된 강사님</em>이 될 수 있습니다.</>}</p></div></div>
      <div className="lg-feats">{feats.map((f) => <div key={f[1]} className="lg-feat"><span className="ic">{f[0]}</span><div><b>{f[1]}</b><span>{f[2]}</span></div></div>)}</div>
      <div className="lg-foot">© 강사잇다 · 현직 교사가 검증한 강사님들 · 중학교·직업계고</div>
    </div>
    <div className="lg-form"><div className="lg-card">
      <div className="seg"><button className={t ? 'on' : ''} onClick={() => nav('/login/teacher')}>👩‍🏫 선생님</button><button className={t ? '' : 'on'} onClick={() => nav('/login/instructor')}>🎤 강사</button></div>
      {t && <div className="tr-seg">{['mid', 'voc'].map((x) => <button key={x} className={tr === x ? 'on' : ''} onClick={() => setTr(x)}>{TRACK_IC[x]} {TRACKS[x]} 선생님</button>)}</div>}
      <h2>{t ? `${TRACKS[tr]} 선생님 로그인` : '강사 로그인'}</h2>
      <p className="muted small" style={{ margin: '0 0 22px' }}>{t ? '학교 선생님 전용 서비스예요. 가입은 무료예요.' : '강사 프로필 등록·공고 지원은 로그인 후 이용할 수 있어요.'}</p>
      <label className="f"><span>이메일</span><div className="lg-in"><input className="in" type="email" autoComplete="username" placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') document.getElementById('lg-pw')?.focus() }} /></div></label>
      <label className="f"><span>비밀번호</span><div className="lg-in"><input className="in" id="lg-pw" type={show ? 'text' : 'password'} autoComplete="current-password" placeholder="비밀번호" value={pw} onChange={(e) => setPw(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') go() }} /><button type="button" className="eye" onClick={() => setShow(!show)}>{show ? '숨기기' : '보기'}</button></div></label>
      <div className="lg-err">{err}{needEmail && <> <a href="#" onClick={(e) => { e.preventDefault(); resend() }}>확인 메일 다시 받기</a></>}</div>
      <div className="row between" style={{ marginBottom: 18 }}><label className="row small" style={{ gap: 6, cursor: 'pointer' }}><input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} style={{ accentColor: 'var(--pri)' }} /> 로그인 상태 유지</label><a href="#" className="small" onClick={(e) => { e.preventDefault(); openModal(<FindPw email={email} />) }}>비밀번호 찾기</a></div>
      <button className={'lg-btn ' + k} disabled={busy} onClick={go}>로그인</button>
      <p className="small" style={{ textAlign: 'center', margin: '18px 0 0' }}>아직 회원이 아니신가요? <Link to={t ? `/signup/teacher?tr=${tr}` : '/signup/instructor'}><b>{t ? `${TRACKS[tr]} 선생님 무료 회원가입` : '강사 무료 등록'}</b></Link></p>
      {t && <div className="banner info tiny" style={{ margin: '16px 0 0' }}>선생님 가입에는 교사인증코드가 필요해요. 코드가 없으면 <Link to="/teacher-code"><b>교사인증코드 발급 신청</b></Link>부터 해주세요. 관리자가 확인한 뒤 메일로 보내드려요.</div>}
    </div></div></div>
}

function FindPw({ email: e0 }) {
  const [email, setEmail] = useState(e0 || '')
  const [busy, run] = useBusy()
  return <><h2>비밀번호 찾기</h2><p className="small muted">가입한 이메일로 비밀번호 재설정 링크를 보내드려요.</p>
    <Field label="이메일"><input className="in" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => {
      if (!email) { toast('이메일을 입력해주세요'); return }
      const r = await api.post('/api/auth/forgot', { email })
      closeModal(); toast('가입된 이메일이면 재설정 메일을 보냈어요')
      if (r.devLink) devLinkModal(r.devLink)
    })}>재설정 링크 받기</button></>
}

// 개발 서버에서 메일을 못 보낼 때만 링크를 보여 준다(운영에서는 서버가 링크를 주지 않는다)
export function devLinkModal(link) {
  openModal(<><h3>개발용: 메일 대신 링크</h3><p className="small muted">메일 서버(SMTP)가 연결되지 않은 개발 환경이라 메일 내용을 화면에 보여드려요.</p><a href={link}>{link}</a></>)
}

/* ---------- 관리자 로그인 ---------- */
export function AdminLogin() {
  const { setMe, refreshMe } = useApp()
  const nav = useNavigate()
  const [f, setF] = useState({ email: '', password: '', otp: '' })
  const [err, setErr] = useState('')
  const [busy, run] = useBusy()
  const go = () => run(async () => {
    if (!f.email || !f.password || !f.otp) { setErr('이메일, 비밀번호, 인증 코드를 모두 입력해주세요.'); return }
    try { const r = await api.post('/api/auth/admin-login', f); setMe(r.me); refreshMe(); toast('총괄관리자로 접속했어요'); nav('/a/home') } catch (e) { setErr(e.message) }
  })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  return <div className="adm-lg"><div className="adm-card">
    <div className="row" style={{ justifyContent: 'space-between', marginBottom: 26 }}><div className="logo" style={{ color: '#fff', cursor: 'pointer' }} onClick={() => nav('/')}>강사<span>잇다</span></div><span className="adm-pill">🔒 ADMIN CONSOLE</span></div>
    <h2 style={{ color: '#fff', fontSize: 24, marginBottom: 4 }}>총괄관리자 로그인</h2><p className="small" style={{ color: '#9aa3b2', margin: '0 0 24px' }}>허가된 운영진만 접속할 수 있어요. 모든 접속 기록이 저장됩니다.</p>
    <label className="f"><span style={{ color: '#c9ced6' }}>관리자 이메일</span><input className="in adm-in" autoComplete="username" value={f.email} onChange={set('email')} /></label>
    <label className="f"><span style={{ color: '#c9ced6' }}>비밀번호</span><input className="in adm-in" type="password" autoComplete="current-password" value={f.password} onChange={set('password')} /></label>
    <label className="f"><span style={{ color: '#c9ced6' }}>2단계 인증 코드 (OTP 6자리)</span><input className="in adm-in" inputMode="numeric" maxLength={6} placeholder="인증 앱의 6자리 숫자" style={{ letterSpacing: 6, fontWeight: 700 }} value={f.otp} onChange={set('otp')} onKeyDown={(e) => { if (e.key === 'Enter') go() }} /></label>
    <div className="lg-err" style={{ color: '#ff8a80' }}>{err}</div>
    <button className="lg-btn" style={{ background: 'var(--acc)', color: '#2b1d00' }} disabled={busy} onClick={go}>관리자 콘솔 접속</button>
    <div className="row between tiny" style={{ marginTop: 16, color: '#7d8696' }}><span>🛡 5회 실패 시 10분간 잠금</span><a href="#" style={{ color: '#9aa3b2' }} onClick={(e) => { e.preventDefault(); nav('/') }}>← 서비스 화면으로</a></div>
  </div></div>
}

export function AdminInvite() {
  const [sp] = useSearchParams()
  const token = sp.get('token')
  const nav = useNavigate()
  const [info, setInfo] = useState(null)
  const [err, setErr] = useState('')
  const [pw, setPw] = useState(''); const [otp, setOtp] = useState('')
  const [qr, setQr] = useState('')
  useEffect(() => {
    api.get('/api/auth/admin-invite?token=' + encodeURIComponent(token || '')).then(async (d) => {
      setInfo(d)
      try { const Q = await import('qrcode'); setQr(await Q.toDataURL(d.otpUri, { margin: 1, width: 200 })) } catch (e) { /* QR 없이도 키로 등록 가능 */ }
    }).catch((e) => setErr(e.message))
  }, [token])
  const [busy, run] = useBusy()
  return <div className="adm-lg"><div className="adm-card">
    <h2 style={{ color: '#fff' }}>관리자 계정 설정</h2>
    {err ? <p style={{ color: '#ff8a80' }}>{err}</p> : !info ? <p style={{ color: '#9aa3b2' }}>불러오는 중…</p> : <>
      <p className="small" style={{ color: '#c9ced6' }}>{info.email} · {info.name}</p>
      <p className="small" style={{ color: '#9aa3b2' }}>① 휴대폰 인증 앱(Google Authenticator 등)으로 아래 QR을 찍거나 키를 입력하세요.</p>
      {qr && <img src={qr} alt="OTP QR" style={{ background: '#fff', padding: 8, borderRadius: 8 }} />}
      <p className="small" style={{ color: '#fff', wordBreak: 'break-all' }}>키: <b>{info.otpSecret}</b></p>
      <label className="f"><span style={{ color: '#c9ced6' }}>② 새 비밀번호 (8자 이상, 영문·숫자)</span><input className="in adm-in" type="password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
      <label className="f"><span style={{ color: '#c9ced6' }}>③ 인증 앱의 6자리 코드</span><input className="in adm-in" inputMode="numeric" maxLength={6} value={otp} onChange={(e) => setOtp(e.target.value)} /></label>
      <button className="lg-btn" style={{ background: 'var(--acc)', color: '#2b1d00' }} disabled={busy} onClick={() => run(async () => { await api.post('/api/auth/admin-invite', { token, password: pw, otp }); toast('설정했어요. 로그인해주세요'); nav('/admin/login') })}>설정 완료</button></>}
  </div></div>
}

/* ---------- 가입 ---------- */
function Agree({ v, set }) {
  return <div className="sec" style={{ marginTop: 16 }}><b className="small">약관 동의</b>
    <div className="grid" style={{ gap: 6, marginTop: 8 }}>
      <label className="row small" style={{ gap: 8, flexWrap: 'nowrap' }}><input type="checkbox" checked={v.terms} onChange={(e) => set({ ...v, terms: e.target.checked })} /> <span><b>(필수)</b> <Link to="/terms" target="_blank">이용약관</Link>에 동의해요</span></label>
      <label className="row small" style={{ gap: 8, flexWrap: 'nowrap' }}><input type="checkbox" checked={v.privacy} onChange={(e) => set({ ...v, privacy: e.target.checked })} /> <span><b>(필수)</b> <Link to="/privacy" target="_blank">개인정보 수집·이용</Link>에 동의해요</span></label>
      <label className="row small" style={{ gap: 8, flexWrap: 'nowrap' }}><input type="checkbox" checked={v.marketing} onChange={(e) => set({ ...v, marketing: e.target.checked })} /> <span>(선택) 새 기능·이벤트 소식 메일 받기</span></label>
    </div></div>
}

function SimpleTop() {
  const nav = useNavigate()
  return <div className="top"><div className="top-in"><div className="logo" onClick={() => nav('/')}>강사<span>잇다</span></div></div></div>
}

// 나이스 학교 기본정보(공개 API)로 학교 이름 찾기. 못 찾아도 직접 입력하면 된다.
function SchoolInput({ tr, value, onChange, onPick }) {
  const [list, setList] = useState([])
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  useEffect(() => {
    const t = (q || '').trim()
    if (t.length < 2) { setList([]); return }
    const h = setTimeout(() => api.get(`/api/public/schools?track=${tr}&q=${encodeURIComponent(t)}`).then((r) => setList(r.items)).catch(() => setList([])), 300)
    return () => clearTimeout(h)
  }, [q, tr])
  return <div style={{ position: 'relative' }}>
    <input className="in" autoComplete="off" placeholder={tr === 'mid' ? '예: ○○중학교' : '예: ○○공업고등학교'} value={value}
      onChange={(e) => { onChange(e.target.value); setQ(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} />
    {open && list.length > 0 && <div className="school-pop">{list.map((s, i) => <button type="button" key={i} onMouseDown={(e) => e.preventDefault()} onClick={() => { onPick(s); setOpen(false); setList([]) }}>
      <b>{s.name}</b> <span className="tiny muted">{s.level} · {s.region}</span><span className="tiny muted" style={{ display: 'block' }}>{s.addr}</span></button>)}</div>}
  </div>
}

// 코드 오류마다 다음에 할 일을 같이 보여 준다(서버 문구 + 링크)
function CodeErr({ e }) {
  if (!e) return null
  const go = { expired: ['/teacher-code', '다시 신청하기'], used: ['/login/teacher', '로그인하기'], registered: ['/login/teacher', '로그인하기'], pending: null, approved: null }[e.code]
  return <div className="lg-err">{e.message}{go && <> <Link to={go[0]}>{go[1]}</Link></>}{e.code === 'locked' && <span className="tiny" style={{ display: 'block' }}>운영 문의 메일로 신청한 이메일을 적어 재발급을 요청해주세요.</span>}</div>
}

/* ---------- 교사인증코드 발급 신청 (로그인 없이) ---------- */
export function TeacherCodeRequest() {
  const { regions, levels, settings } = useApp()
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const [tr, setTr] = useState(sp.get('tr') === 'mid' ? 'mid' : 'voc')
  const [f, setF] = useState({ name: '', school: '', level: '', region: '서울', email: sp.get('email') || '', phone: '', memo: '' })
  const [agree, setAgree] = useState(false)
  const [err, setErr] = useState(null)
  const [done, setDone] = useState(false)
  const [busy, run] = useBusy()
  const lv = levels[tr]
  const level = lv.includes(f.level) ? f.level : lv[0]
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const submit = () => run(async () => {
    setErr(null)
    if (!f.name.trim() || !f.school.trim() || !f.email.trim()) { setErr({ message: '이름, 학교명, 이메일을 입력해주세요.' }); return }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim())) { setErr({ message: '이메일 형식을 확인해주세요.' }); return }
    if (!agree) { setErr({ message: '개인정보 수집·이용에 동의해주세요.' }); return }
    try {
      await teacherCode.request({ name: f.name.trim(), school: f.school.trim(), track: tr, level, region: f.region, email: f.email.trim(), phone: f.phone.trim(), memo: f.memo.trim(), agreePrivacy: true })
      setDone(true)
    } catch (e) {
      if (e.status === 429) setErr({ message: e.message || '신청이 너무 잦아요. 잠시 뒤 다시 해주세요.' })
      else setErr(e)
    }
  })
  if (done) return <><SimpleTop /><div style={{ maxWidth: 560, margin: '0 auto', padding: '24px 20px 60px' }}><div className="card">
    <h2>교사인증코드 발급을 신청했어요</h2>
    <p>관리자가 확인한 뒤 <b>{f.email}</b> 로 8자리 교사인증코드를 메일로 보내드려요. 메일에 있는 링크에서 코드를 넣으면 바로 인증 교사로 가입돼요.</p>
    <p className="small muted">코드는 받은 날부터 7일 동안 한 번만 쓸 수 있어요. 메일이 안 보이면 스팸함도 확인해주세요. 확인이 어려우면 관리자가 신청하신 학교 대표번호로 연락드릴 수 있어요.</p>
    <div className="row"><button className="btn" onClick={() => nav('/')}>처음 화면으로</button><button className="btn" onClick={() => nav('/signup/teacher?email=' + encodeURIComponent(f.email.trim()))}>코드 받았어요 · 가입하기</button></div></div></div><Footer /></>
  return <><SimpleTop />
    <div style={{ maxWidth: 720, margin: '0 auto', padding: '24px 20px 60px' }}><div className="card">
      <div className="tr-seg">{['mid', 'voc'].map((x) => <button key={x} className={tr === x ? 'on' : ''} onClick={() => setTr(x)}>{TRACK_IC[x]} {TRACKS[x]} 선생님</button>)}</div>
      <h2>교사인증코드 발급 신청</h2>
      <p className="small muted">선생님 가입에는 교사인증코드가 필요해요. 아래 내용을 보내주시면 관리자가 학교 대표번호로 재직 여부를 확인하거나 신청 내용을 보고 승인한 뒤, 적어주신 이메일로 코드를 보내드려요. <b>서류는 올리지 않아요.</b> 학교급은 가입 뒤 바꿀 수 없어요.</p>
      <div className="grid g2"><Field label="이름" req><input className="in" maxLength={50} value={f.name} onChange={set('name')} /></Field>
        <Field label="학교명" req help="두 글자 이상 치면 나이스 학교 목록에서 골라 학교급·지역이 자동으로 채워져요"><SchoolInput tr={tr} value={f.school} onChange={(v) => setF((x) => ({ ...x, school: v }))} onPick={(s) => setF((x) => ({ ...x, school: s.name, region: s.region || x.region, level: s.level }))} /></Field></div>
      <div className="grid g2"><Field label="학교급" req><select className="in" value={level} onChange={set('level')}>{lv.map((x) => <option key={x}>{x}</option>)}</select></Field>
        <Field label="지역(시·도)" req><select className="in" value={f.region} onChange={set('region')}>{regions.map((r) => <option key={r}>{r}</option>)}</select></Field></div>
      <div className="grid g2"><Field label="이메일" req help="코드를 받을 메일이에요. 가입할 때도 이 메일을 써야 해요."><input className="in" type="email" placeholder="name@example.com" value={f.email} onChange={set('email')} /></Field>
        <Field label="휴대폰" help="확인이 필요할 때 연락드려요 (선택)"><input className="in" maxLength={40} placeholder="010-0000-0000" value={f.phone} onChange={set('phone')} /></Field></div>
      <Field label="관리자에게 남길 말 (선택)" help={`${f.memo.length}/300자`}><textarea className="in" style={{ minHeight: 70 }} maxLength={300} placeholder="예: 3학년 취업부 담당이에요" value={f.memo} onChange={set('memo')} /></Field>
      <div className="sec" style={{ marginTop: 8 }}><b className="small">개인정보 수집·이용 동의 (필수)</b>
        <div className="tbl-wrap" style={{ marginTop: 8 }}><table className="t"><tbody>
          <tr><th>수집 항목</th><td className="small">이름, 학교명, 학교급, 시·도, 이메일 / 선택: 휴대폰, 남길 말</td></tr>
          <tr><th>목적</th><td className="small">교사 재직 여부 확인, 교사인증코드 발급·안내 메일 발송</td></tr>
          <tr><th>보유 기간</th><td className="small">{CODE_REQ_KEEP}</td></tr>
        </tbody></table></div>
        <p className="tiny muted" style={{ margin: '6px 0' }}>동의하지 않을 수 있지만, 그러면 교사인증코드를 받을 수 없어요. 자세한 내용은 <Link to="/privacy" target="_blank">개인정보처리방침</Link>에 있어요.</p>
        <label className="row small" style={{ gap: 8, flexWrap: 'nowrap' }}><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> <span><b>(필수)</b> 위 개인정보 수집·이용에 동의해요</span></label></div>
      <CodeErr e={err} />
      <div className="row" style={{ marginTop: 16 }}><button className="btn pri" disabled={busy} onClick={submit}>발급 신청하기</button><button className="btn" onClick={() => nav('/')}>취소</button>
        <span className="small muted">이미 코드를 받으셨나요? <Link to={'/signup/teacher' + (f.email ? '?email=' + encodeURIComponent(f.email.trim()) : '')}>코드로 가입하기</Link></span></div>
      {settings.operator?.email && <p className="tiny muted" style={{ marginTop: 12 }}>문의: {settings.operator.email}</p>}
    </div></div><Footer /></>
}

/* ---------- 선생님 가입 (교사인증코드) ---------- */
export function SignupTeacher() {
  const { setMe, refreshMe } = useApp()
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const [f, setF] = useState({ email: sp.get('email') || '', code: sp.get('code') || '', phone: '', jobYears: '', password: '', password2: '' })
  const [info, setInfo] = useState(null)
  const [agree, setAgree] = useState({ terms: false, privacy: false, marketing: false })
  const [err, setErr] = useState(null)
  const [busy, run] = useBusy()
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); if (k === 'email' || k === 'code') setInfo(null) }
  const fail = (e) => setErr(e.status === 429 ? { message: e.message || '시도가 너무 잦아요. 잠시 뒤 다시 해주세요.' } : e)
  const check = () => run(async () => {
    setErr(null)
    if (!f.email.trim() || !f.code.trim()) { setErr({ message: '신청한 이메일과 메일로 받은 8자리 코드를 입력해주세요.' }); return }
    try { setInfo(await teacherCode.check(f.email.trim(), f.code)) } catch (e) { fail(e) }
  })
  const submit = () => run(async () => {
    setErr(null)
    if (!info) { setErr({ message: '먼저 코드 확인을 눌러주세요.' }); return }
    if (f.password !== f.password2) { setErr({ message: '비밀번호 확인이 맞지 않아요.' }); return }
    if (!agree.terms || !agree.privacy) { setErr({ message: '필수 약관에 동의해주세요.' }); return }
    try {
      const r = await teacherCode.signup({ email: f.email.trim(), code: f.code, password: f.password, phone: f.phone.trim(), jobYears: f.jobYears === '' ? undefined : +f.jobYears || 0,
        agreeTerms: agree.terms, agreePrivacy: agree.privacy, agreeMarketing: agree.marketing })
      setMe(r.me); refreshMe()
      toast('인증 교사로 가입했어요')
      nav(HOME[r.me?.role] || '/t/home')
    } catch (e) { if (['invalid', 'expired', 'locked', 'used'].includes(e.code)) setInfo(null); fail(e) }
  })
  return <><SimpleTop />
    <div style={{ maxWidth: 720, margin: '0 auto', padding: '24px 20px 60px' }}><div className="card">
      <h2>선생님 회원가입 (무료)</h2>
      <p className="small muted">관리자가 보낸 <b>교사인증코드</b>로 가입해요. 이름·학교·학교급·지역은 신청하신 내용으로 들어가고, 가입하면 바로 인증 교사가 돼요.</p>
      <div className="banner info small">아직 코드가 없으신가요? <Link to="/teacher-code"><b>교사인증코드 발급 신청</b></Link> — 관리자가 확인한 뒤 메일로 보내드려요.</div>
      <div className="grid g2"><Field label="이메일" req help="교사인증코드를 신청한 이메일이에요"><input className="in" type="email" autoComplete="username" placeholder="name@example.com" value={f.email} onChange={set('email')} /></Field>
        <Field label="교사인증코드" req help="메일로 받은 8자리 (7일 안에 한 번만, 5번 틀리면 잠겨요)"><div className="row" style={{ flexWrap: 'nowrap' }}><input className="in" placeholder="예: AB3K7Q9Z" maxLength={12} style={{ letterSpacing: 3, fontWeight: 700, textTransform: 'uppercase' }} value={f.code} onChange={set('code')} onKeyDown={(e) => { if (e.key === 'Enter') check() }} />
          <button type="button" className="btn sm" disabled={busy} onClick={check}>코드 확인</button></div></Field></div>
      {info && <div className="sec" style={{ marginTop: 4 }}><b className="small">✓ 확인된 신청 정보</b> <span className="tiny muted">코드 사용 기한 {info.expiresAt}</span>
        <div className="grid g2 small" style={{ marginTop: 8 }}><div><span className="muted tiny">이름</span><br />{info.name}</div><div><span className="muted tiny">학교</span><br />{info.school} ({info.level}) {TRACK_IC[info.track]} {TRACKS[info.track] || ''}</div><div><span className="muted tiny">지역</span><br />{info.region}</div></div>
        <p className="tiny muted" style={{ margin: '8px 0 0' }}>정보가 다르면 가입한 뒤 「관리자에게 건의하기」로 알려주세요. 학교급은 관리자만 바꿀 수 있어요.</p></div>}
      {info && <>
        <div className="grid g2" style={{ marginTop: 12 }}><Field label="학교 연락처" help="비우면 신청 때 적은 번호를 써요"><input className="in" maxLength={40} value={f.phone} onChange={set('phone')} /></Field>
          <Field label={info.track === 'mid' ? '진로·학생 지도 업무 경력 (년)' : '취업·진로 업무 경력 (년)'} help="시강 추천 참여 기준에 써요"><input className="in" type="number" min="0" max="45" value={f.jobYears} onChange={set('jobYears')} /></Field></div>
        <div className="grid g2"><Field label="비밀번호" req help="8자 이상, 영문·숫자 섞어서"><input className="in" type="password" autoComplete="new-password" value={f.password} onChange={set('password')} /></Field>
          <Field label="비밀번호 확인" req><input className="in" type="password" autoComplete="new-password" value={f.password2} onChange={set('password2')} /></Field></div>
        <Agree v={agree} set={setAgree} /></>}
      <CodeErr e={err} />
      <div className="row" style={{ marginTop: 20 }}>{info ? <button className="btn pri" disabled={busy} onClick={submit}>가입하기</button> : <button className="btn pri" disabled={busy} onClick={check}>코드 확인</button>}<button className="btn" onClick={() => nav('/')}>취소</button></div>
    </div></div><Footer /></>
}

export function SignupInstructor() {
  const nav = useNavigate()
  const [f, setF] = useState({ name: '', email: '', phone: '', password: '', password2: '' })
  const [agree, setAgree] = useState({ terms: false, privacy: false, marketing: false })
  const [done, setDone] = useState(null)
  const [busy, run] = useBusy()
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  if (done) return <><SimpleTop /><div style={{ maxWidth: 560, margin: '0 auto', padding: '24px 20px 60px' }}><div className="card">
    <h2>메일함을 확인해주세요</h2><p><b>{f.email}</b> 로 이메일 확인 링크를 보냈어요. 링크를 누르면 바로 프로필을 채울 수 있어요.</p>
    {done.devLink && <p className="small">개발용 링크: <a href={done.devLink}>{done.devLink}</a></p>}
    <button className="btn" onClick={() => nav('/login/instructor')}>로그인 화면으로</button></div></div></>
  return <><SimpleTop />
    <div style={{ maxWidth: 560, margin: '0 auto', padding: '24px 20px 60px' }}><div className="card">
      <h2>강사 등록 (무료)</h2><p className="small muted">기본 정보만 넣고 시작하세요. 메일 확인 뒤 프로필을 채워요. 한 계정으로 중학교·직업계고 강의를 모두 할 수 있어요.</p>
      <Field label="이름" req><input className="in" value={f.name} onChange={set('name')} /></Field>
      <Field label="이메일" req><input className="in" type="email" value={f.email} onChange={set('email')} /></Field>
      <Field label="휴대전화" help="프로 회원만 인증된 선생님께 공개돼요"><input className="in" value={f.phone} onChange={set('phone')} /></Field>
      <div className="grid g2"><Field label="비밀번호" req help="8자 이상, 영문·숫자 섞어서"><input className="in" type="password" autoComplete="new-password" value={f.password} onChange={set('password')} /></Field>
        <Field label="비밀번호 확인" req><input className="in" type="password" autoComplete="new-password" value={f.password2} onChange={set('password2')} /></Field></div>
      <Agree v={agree} set={setAgree} />
      <div className="row" style={{ marginTop: 16 }}><button className="btn pri" disabled={busy} onClick={() => run(async () => {
        if (f.password !== f.password2) { toast('비밀번호 확인이 맞지 않아요'); return }
        const r = await api.post('/api/auth/signup/instructor', { ...f, agreeTerms: agree.terms, agreePrivacy: agree.privacy, agreeMarketing: agree.marketing })
        setDone(r)
      })}>등록하기</button><button className="btn" onClick={() => nav('/')}>취소</button></div>
    </div></div><Footer /></>
}

export function VerifyEmail() {
  const [sp] = useSearchParams()
  const [msg, setMsg] = useState('확인하는 중…')
  useEffect(() => {
    api.post('/api/auth/verify-email', { token: sp.get('token') }).then((r) => {
      setMsg('이메일 확인이 끝났어요. 잠시 뒤 이동해요.')
      setTimeout(() => { window.location.href = HOME[r.role] }, 900)
    }).catch((e) => setMsg(e.message))
  }, []) // eslint-disable-line
  return <><SimpleTop /><div style={{ maxWidth: 560, margin: '40px auto', padding: '0 20px' }}><div className="card"><h2>이메일 확인</h2><p>{msg}</p></div></div></>
}

export function ResetPw() {
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const [pw, setPw] = useState(''); const [pw2, setPw2] = useState('')
  const [busy, run] = useBusy()
  return <><SimpleTop /><div style={{ maxWidth: 480, margin: '40px auto', padding: '0 20px' }}><div className="card"><h2>새 비밀번호 정하기</h2>
    <Field label="새 비밀번호" help="8자 이상, 영문·숫자 섞어서"><input className="in" type="password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
    <Field label="새 비밀번호 확인"><input className="in" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => {
      if (pw !== pw2) { toast('비밀번호 확인이 맞지 않아요'); return }
      const r = await api.post('/api/auth/reset', { token: sp.get('token'), password: pw })
      toast('비밀번호를 바꿨어요. 로그인해주세요'); nav(r.role === 'instructor' ? '/login/instructor' : '/login/teacher')
    })}>바꾸기</button></div></div></>
}

export function Unsubscribe() {
  const [sp] = useSearchParams()
  const [st, setSt] = useState(null)
  const go = (resub) => api.post('/api/auth/unsubscribe', { token: sp.get('token'), resubscribe: resub }).then((r) => setSt(r.unsubscribed)).catch((e) => setSt(e.message))
  useEffect(() => { go(false) }, []) // eslint-disable-line
  return <><SimpleTop /><div style={{ maxWidth: 560, margin: '40px auto', padding: '0 20px' }}><div className="card"><h2>알림 메일 수신 거부</h2>
    {st === null ? <p>처리하는 중…</p> : typeof st === 'string' ? <p>{st}</p> : st ? <><p>알림 메일을 더 보내지 않을게요. (인증코드·비밀번호 메일은 계속 보내요.)</p><button className="btn sm" onClick={() => go(true)}>다시 받기</button></> : <p>알림 메일을 다시 받아요.</p>}
  </div></div></>
}

/* ---------- 약관·방침 ---------- */
function Doc({ title, children }) {
  return <><SimpleTop /><div style={{ maxWidth: 860, margin: '0 auto', padding: '24px 20px 60px' }}><div className="card legal"><h1>{title}</h1>{children}</div></div><Footer /></>
}
const Op = () => {
  const { settings } = useApp(); const o = settings.operator || {}
  return <span>{o.company || '(운영자 이름 입력 전)'}</span>
}
export function Terms() {
  const { settings } = useApp()
  const o = settings.operator || {}
  const L = settings.limits
  return <Doc title="이용약관">
    <p className="small muted">시행일: 서비스 출시일 (제2조③ 개정: {CODE_TERMS_DATE} 시행) · 운영자: <Op /></p>
    <h3>제1조 (목적)</h3><p>이 약관은 <Op />(이하 "회사")가 운영하는 강사잇다(이하 "서비스")를 이용하는 선생님·강사와 회사 사이의 권리·의무와 책임을 정합니다.</p>
    <h3>제2조 (회원)</h3><p>① 회원은 선생님 회원과 강사 회원으로 나뉩니다. 한 이메일로 한 계정만 만들 수 있습니다.<br />② 선생님 회원은 가입 때 학교급(중학교/직업계고)을 고르며, 가입 뒤에는 회사만 학교급을 바꿀 수 있습니다.<br />③ 선생님 회원은 교사인증코드 발급을 신청하고, 회사가 재직 여부를 확인해 발급한 교사인증코드로 가입하여 교사 인증을 받아야 평점·후기 열람, 공고 등록, 강사 연락처 열람, 시강 추천을 할 수 있습니다. 회사는 학교 대표번호로 재직 여부를 확인하거나 신청 내용을 보고 판단해 발급하며, 사실과 다른 신청은 거절할 수 있습니다. 교사인증코드는 신청한 이메일로만, 발급일부터 7일 동안 한 번만 쓸 수 있습니다. 이전 방식(교육청 메일 인증·재직 서류 심사)으로 인증받은 회원의 인증은 그대로 유지됩니다. <span className="tiny muted">({CODE_TERMS_DATE} 시행)</span></p>
    <details className="small" style={{ margin: '-4px 0 12px' }}><summary className="muted" style={{ cursor: 'pointer' }}>제2조③ {codeTermsOn() ? `개정 전 문구 보기 (${CODE_TERMS_DATE} 전까지 적용)` : `지금 적용 중인 문구 보기 (${CODE_TERMS_DATE} 전까지)`}</summary>
      <p className="muted">③ 선생님 회원은 교육청 메일 인증 또는 재직 서류 심사로 교사 인증을 받아야 평점·후기 열람, 공고 등록, 강사 연락처 열람, 시강 추천을 할 수 있습니다.</p></details>
    <h3>제3조 (서비스 내용)</h3><p>회사는 강사 찾기, 강사 모집 공고와 지원, 캠프·프로그램 섭외 대행, 강의 후기, 인증강사 심사, 강사 일정 신청, 특성화고신문 기사 신청 등을 제공합니다. 선생님 회원은 무료로 이용합니다.</p>
    <h3>제4조 (강사 멤버십)</h3><p>① 강사 회원은 무료로 이용할 수 있고, 프로 멤버십(월 {won(settings.price.proMonth)})으로 추가 기능을 쓸 수 있습니다. 무료 회원의 공고 지원은 한 달에 {L.freeAppsPerMonth}건입니다.<br />② 프로 기간이 끝나면 자동으로 무료로 바뀌며, 프로 전용 자료(현장 영상·교육계획서·전화번호 공개·인증 표시)는 지우지 않고 다른 회원에게 보이지 않게만 합니다.<br />③ 결제·환불은 결제 기능을 연결할 때 이 약관에 따로 정하고 최소 7일 전에 알립니다. 그전에는 회사가 프로 기간을 직접 넣어 드립니다(출시 프로모션).</p>
    <h3>제5조 (인증강사)</h3><p>인증강사는 프로 회원이 올린 10분 시강 영상을 같은 학교급의 인증 교사 회원이 보고 추천한 점수가 기준 이상이고, 회사가 최종 승인한 경우에 정해집니다. 추천 점수·의견·추천한 선생님은 강사에게 공개하지 않습니다.</p>
    <h3>제6조 (거래와 정산)</h3><p>① 공고로 섭외한 강의의 계약·강사료는 학교와 강사가 정합니다. 회사가 섭외를 대행한 캠프·프로그램은 학교와 회사가 계약합니다.<br />② 회사는 정산 내역을 기록할 뿐 사이트 안에서 강사료를 주고받지 않습니다. 수수료는 강사료의 {settings.feeRate}%(최소 {won(settings.feeMin)}, 강사료를 넘지 않음)이며 회사 회계에서 처리합니다.</p>
    <h3>제7조 (회원의 의무)</h3><p>회원은 다른 사람의 정보를 쓰거나, 사실과 다른 경력·후기·추천을 남기거나, 서비스에서 얻은 연락처를 섭외·일정 조율 말고 다른 용도로 쓰면 안 됩니다. 어기면 회사는 글을 숨기거나 이용을 정지할 수 있습니다.</p>
    <h3>제8조 (후기·추천)</h3><p>후기와 추천은 인증된 선생님만 남길 수 있고, 강사 본인에게는 공개되지 않습니다. 부적절한 후기는 회사가 숨길 수 있습니다.</p>
    <h3>제9조 (탈퇴)</h3><p>회원은 언제든 내 정보 화면에서 탈퇴할 수 있습니다. 탈퇴하면 개인정보는 지우고, 이미 남긴 후기·글은 '탈퇴한 회원'으로 남습니다.</p>
    <h3>제10조 (약관 변경)</h3><p>약관을 바꿀 때는 시행 7일 전(회원에게 불리하면 30일 전)부터 공지사항으로 알립니다.</p>
    <h3>문의</h3><p>{[o.phone, o.email].filter(Boolean).join(' · ') || '(문의 창구 입력 전)'}</p>
    <p className="tiny muted">이 약관은 출시 전 법률 검토를 받아 확정해야 합니다.</p>
  </Doc>
}
// 생년월일 앞 6자리 필수 시행일(YYYY-MM-DD). 이 상수 하나로만 정한다(서버는 이 날짜를 화면에 보내지 않음).
// 대표 확정 뒤 운영 서버 설정 BIRTH6_REQUIRED_FROM 과 반드시 같은 날로 넣고 함께 배포한다.
// 비어 있으면 서버도 필수가 아니므로(빈 값 저장 허용) 방침에도 '선택'으로 적는다.
const BIRTH6_EFFECTIVE = ''
function birth6Rule() {
  const eff = /^\d{4}-\d{2}-\d{2}$/.test(BIRTH6_EFFECTIVE) ? BIRTH6_EFFECTIVE : ''
  if (!eff) return { eff: '', label: '강사(선택, 프로필 저장 때)', note: '지금은 입력하지 않아도 프로필이 저장됩니다.' }
  const t = new Date(), today = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`
  if (today >= eff) return { eff, label: '강사(필수, 프로필 저장 때)', note: `${eff}부터 프로필을 저장할 때 꼭 입력해야 합니다.` }
  return { eff, label: `강사(선택 · ${eff}부터 필수)`, note: `${eff}부터 프로필을 저장할 때 꼭 입력해야 하며, 그 전에는 비워 두어도 저장됩니다.` }
}
export function Privacy() {
  const { settings } = useApp()
  const o = settings.operator || {}
  const b6 = birth6Rule()
  return <Doc title="개인정보처리방침">
    <p className="small muted">운영자: <Op /> · 교사 인증 항목 개정: {CODE_TERMS_DATE} 시행 · 강사 생년월일 항목 개정: {b6.eff ? `${b6.eff} 시행` : '시행일 확정 전'}</p>
    <h3>1. 수집하는 개인정보와 목적</h3>
    <div className="tbl-wrap"><table className="t"><tbody>
      <tr><th>구분</th><th>항목</th><th>목적</th></tr>
      <tr><td>선생님(필수)</td><td>이름, 이메일, 비밀번호, 학교명, 학교급, 시·도</td><td>회원 관리, 학교급별 강사 보여 주기</td></tr>
      <tr><td>선생님(선택)</td><td>학교 연락처, 업무 경력(년)</td><td>섭외 연락, 시강 추천 참여 기준</td></tr>
      <tr><td>선생님 교사 인증<div className="tiny muted">({CODE_TERMS_DATE} 시행)</div></td><td>교사인증코드 발급 신청: 이름, 학교명, 학교급, 시·도, 이메일 / 선택: 휴대폰, 남길 말. 서류는 받지 않습니다.</td><td>재직 여부 확인(필요하면 학교 대표번호로 확인), 교사인증코드 발급·안내 메일. 보유: {CODE_REQ_KEEP}. 코드는 되돌릴 수 없게 바꿔 저장합니다.{' '}이전 방식으로 이미 받은 재직 서류는 관리자만 보고 승인 후 {settings.docKeepDays || 90}일 뒤 삭제합니다.</td></tr>
      <tr className="muted"><td colSpan={3} className="small"><details><summary style={{ cursor: 'pointer' }}>{codeTermsOn() ? `개정 전 교사 인증 항목 보기 (${CODE_TERMS_DATE} 전까지 적용)` : `지금 적용 중인 교사 인증 항목 보기 (${CODE_TERMS_DATE} 전까지)`}</summary>
        선생님 교사 인증 — 항목: 교육청 메일 주소 또는 재직증명서·교원자격증 / 목적: 교사 인증(서류는 관리자만 보고 승인 후 {settings.docKeepDays || 90}일 뒤 삭제)</details></td></tr>
      <tr><td>강사(필수)</td><td>이름, 이메일, 비밀번호</td><td>회원 관리</td></tr>
      <tr><td>{b6.label}</td><td>생년월일 앞 6자리</td><td>강사 본인 확인(동명이인 구분)</td></tr>
      <tr><td>강사(선택)</td><td>사진, 휴대전화, 경력, 강의 가능 지역, 사업자 여부, 소속 회사</td><td>프로필 공개, 섭외 연락, 기사 작성</td></tr>
      <tr><td>일정 신청·섭외</td><td>담당 선생님 이름·전화·학교 정보</td><td>강사의 일정 조율(그 건마다 동의를 받고 기록)</td></tr>
    </tbody></table></div>
    <p>주민등록번호는 받지 않습니다. 생년월일은 강사에게서만 앞 6자리(예: 850312)를 받으며, 다른 회원에게 보여 주지 않습니다. {b6.note}</p>
    <p>서비스 개선을 위해 화면 조회 수와 하루 방문자 수를 셉니다. 이름·IP 주소는 저장하지 않고, 브라우저에 만든 무작위 값을 되돌릴 수 없게 바꿔 하루 단위로만 셉니다. 화면 오류가 나면 오류 내용과 화면 주소를 운영진이 볼 수 있게 남깁니다.</p>
    <h3>2. 다른 회원에게 보이는 정보</h3><p>강사 이메일은 인증된 선생님에게, 전화번호는 프로 강사만 인증된 선생님에게 보입니다. 선생님 연락처는 선생님이 일정을 신청하거나 지원자를 선정할 때 동의한 그 강사에게만 보입니다. 시강 추천 점수·의견은 강사에게 공개하지 않습니다.</p>
    <h3>3. 보관 기간</h3><p>탈퇴하면 바로 지웁니다. 다만 관련 법이 정한 기록(전자상거래법의 계약·결제 기록 5년 등)은 그 기간 동안 따로 보관합니다. 관리자 행동 기록은 1년 보관합니다.</p>
    <h3>4. 처리 위탁</h3><p>메일 발송, 서버 운영에 필요한 범위에서 외부 업체에 맡길 수 있으며, 맡기는 업체는 이 방침에 적습니다.</p>
    <h3>5. 이용자의 권리</h3><p>내 정보 화면에서 언제든 정보를 보고 고치고 탈퇴할 수 있습니다. 알림 메일은 메일 아래 링크로 수신을 거부할 수 있습니다.</p>
    <h3>6. 개인정보 보호책임자</h3><p>{o.privacyOfficer || '(이름 입력 전)'} · {o.privacyEmail || o.email || '(연락처 입력 전)'}</p>
    <p className="tiny muted">이 방침은 출시 전 법률 검토를 받아 확정해야 합니다.</p>
  </Doc>
}
