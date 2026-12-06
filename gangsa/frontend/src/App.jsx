import React, { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api } from './api.js'
import { Ctx, Icon, ModalHost, Toasts, TRACKS, closeModal, errToast } from './ui.jsx'
import * as P from './pages/Public.jsx'
import * as T from './pages/Teacher.jsx'
import * as I from './pages/Instructor.jsx'
import * as A from './pages/Admin.jsx'
import AskView from './pages/Ask.jsx'
import EtaBoard from './pages/Eta.jsx'
import EtaChat from './pages/EtaChat.jsx'
import AEta from './pages/EtaAdmin.jsx'

const NAVS = {
  teacher: [['/t/home', '홈 · 베스트 강사', 'home', 't-home'], ['/t/hire', '특강 강사 구하기', 'search', 't-hire', ['/t/find', '/t/post-new', '/t/program']],
    ['/t/cert', '최근 등록 강사 · 시강 추천', 'video', 't-cert'], ['/t/posts', '내 공고 · 지원자', 'clipboard', 't-posts', ['/t/post/']],
    ['/t/book', '강사 일정 신청 내역', 'calendar', 't-book'], ['/t/review', '강의 후기 남기기', 'star', 't-review'],
    ['/t/eta', '커뮤니티', 'chat', 't-eta', ['/t/leta', '/t/dm']],
    ['/t/ask', '관리자에게 건의하기', 'message', 't-ask'], ['/t/me', '내 정보 · 교사 인증', 'user', 't-me']],
  instructor: [['/i/profile', '내 프로필', 'user', 'i-profile'], ['/i/stats', '내 프로필 통계', 'chart', 'i-stats'], ['/i/cert', '인증강사 되기 (프로)', 'award', 'i-cert'],
    ['/i/cal', '일정 캘린더 공유', 'calendar', 'i-cal'], ['/i/jobs', '강사 모집 공고', 'megaphone', 'i-jobs'], ['/i/apps', '내 지원 현황', 'send', 'i-apps'],
    ['/i/concerns', '학생 고민 답변', 'help', 'i-concern'],
    ['/i/eta', '커뮤니티', 'chat', 'i-eta', ['/i/leta', '/i/dm']],
    ['/i/article', '특성화고신문 기사 신청', 'newspaper', 'i-article'], ['/i/plan', '멤버십', 'gem', 'i-plan'], ['/i/ask', '관리자에게 건의하기', 'message', 'i-ask']],
  admin: [['/a/home', '대시보드 · 오늘 할 일', 'home', 'a-home'], ['/a/search', '통합 검색', 'search', 'a-search'], ['/a/cert', '인증강사 심사', 'award', 'a-cert'],
    ['/a/certlist', '인증강사 모음', 'folder', 'a-certlist'], ['/a/top9', '분야별 9점 이상 강사', 'trophy', 'a-top9'], ['/a/teachers', '교사 인증 심사', 'school', 'a-teachers'],
    ['/a/inst', '강사 관리', 'mic', 'a-inst'], ['/a/posts', '공고 관리', 'clipboard', 'a-posts'], ['/a/programs', '교육프로그램 의뢰', 'graduation', 'a-programs'],
    ['/a/settle', '정산 관리', 'coin', 'a-settle'], ['/a/articles', '기사 게재 요청', 'newspaper', 'a-articles'], ['/a/inquiries', '건의·문의함', 'inbox', 'a-inquiries'],
    ['/a/notice', '공지사항', 'bell', 'a-notice'], ['/a/reviews', '후기 전체', 'star', 'a-reviews'], ['/a/eta', '에타 신고함', 'flag', 'a-eta'], ['/a/ops', '운영 점검', 'pulse', 'a-ops'], ['/a/settings', '설정', 'settings', 'a-settings']],
}
export const HOME = { teacher: '/t/home', instructor: '/i/profile', admin: '/a/home' }

function Shell({ children }) {
  const { me, logout } = React.useContext(Ctx)
  const nav = useNavigate()
  const loc = useLocation()
  const items = NAVS[me.role]
  const roleName = me.role === 'teacher' ? `${TRACKS[me.teacher.track]} 선생님` : me.role === 'instructor' ? '강사' : (me.isCeo ? '총괄관리자 · 대표' : '총괄관리자')
  return <>
    <div className="top"><div className="top-in">
      <div className="logo" onClick={() => nav(HOME[me.role])}>강사<span>잇다</span></div>
      <span className="role-pill">{roleName}</span>
      <div style={{ flex: 1 }} />
      <span className="small muted top-who">{me.name}{me.role === 'instructor' && me.instructor.pro && <> <span className="badge pro">PRO</span></>}
        {me.role === 'teacher' && (me.teacher.verify === 'approved' ? <> <span className="badge ok">인증 교사</span></> : <> <span className="badge wait">인증 대기</span></>)}</span>
      <button className="btn sm" onClick={logout}>로그아웃</button>
    </div></div>
    <div className="shell"><nav className="nav">
      {items.map(([path, label, ic, key, also]) => {
        const on = loc.pathname === path || loc.pathname.startsWith(path + '/') || (also || []).some((a) => loc.pathname.startsWith(a))
        const c = me.badges?.[key]
        return <button key={path} className={on ? 'on' : ''} onClick={() => nav(path)}><span className="nl"><span className="ni"><Icon name={ic} size={18} /></span>{label}</span>{c ? <span className="cnt">{c}</span> : null}</button>
      })}
    </nav><main>{children}</main></div>
    <P.Footer />
    {me.role === 'instructor' && <I.RetryPopupOnce />}
  </>
}

function Need({ role, children }) {
  const { me } = React.useContext(Ctx)
  const loc = useLocation()
  if (!me) return <Navigate to={role === 'admin' ? '/admin/login' : role === 'teacher' ? '/login/teacher' : '/login/instructor'} replace state={{ from: loc.pathname }} />
  if (me.role !== role) return <Navigate to={HOME[me.role]} replace />
  return <Shell>{children}</Shell>
}

export default function App() {
  const [boot, setBoot] = useState(null)
  const nav = useNavigate()
  const loc = useLocation()
  const reload = useCallback(async () => {
    try { setBoot(await api.get('/api/boot')) } catch (e) { setBoot((b) => b || { error: e.message }) }
  }, [])
  useEffect(() => { reload() }, [reload])
  // 화면을 옮길 때마다 메뉴 숫자 새로 고침 · 맨 위로
  useEffect(() => { closeModal(); window.scrollTo(0, 0); if (boot?.me) refreshMe() }, [loc.pathname]) // eslint-disable-line
  // 접속 통계: 화면을 옮길 때마다 한 번(이름·IP 없이, 브라우저마다 만든 무작위 값만)
  useEffect(() => {
    let vid = localStorage.getItem('gs_vid')
    if (!vid) { vid = Math.random().toString(36).slice(2) + Date.now().toString(36); localStorage.setItem('gs_vid', vid) }
    fetch('/api/pv', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify({ path: loc.pathname, vid }) }).catch(() => {})
  }, [loc.pathname])
  useEffect(() => {
    const f = () => { setBoot((b) => b ? { ...b, me: null } : b) }
    window.addEventListener('gs:logout', f)
    return () => window.removeEventListener('gs:logout', f)
  }, [])
  const refreshMe = useCallback(async () => {
    try { const b = await api.get('/api/boot'); setBoot(b) } catch (e) { /* 조용히 */ }
  }, [])
  const logout = useCallback(async () => {
    const r = boot?.me?.role
    try { await api.post('/api/auth/logout') } catch (e) { errToast(e) }
    setBoot((b) => ({ ...b, me: null }))
    nav(r === 'admin' ? '/admin/login' : r === 'instructor' ? '/login/instructor' : '/login/teacher')
  }, [boot, nav])
  if (!boot) return <div className="empty" style={{ marginTop: 80 }}>불러오는 중…</div>
  if (boot.error) return <div className="empty" style={{ marginTop: 80 }}>{boot.error}</div>
  const fieldsById = Object.fromEntries(boot.fields.map((f) => [f.id, f]))
  const ctx = { ...boot, fieldsById, reload, refreshMe, logout, setMe: (me) => setBoot((b) => ({ ...b, me })) }
  const me = boot.me
  return <Ctx.Provider value={ctx}>
    <Routes>
      <Route path="/" element={me ? <Navigate to={HOME[me.role]} replace /> : <P.Landing />} />
      <Route path="/intro" element={<P.Landing />} />
      <Route path="/login/teacher" element={<P.LoginPage role="teacher" />} />
      <Route path="/login/instructor" element={<P.LoginPage role="instructor" />} />
      <Route path="/admin/login" element={<P.AdminLogin />} />
      <Route path="/admin/invite" element={<P.AdminInvite />} />
      <Route path="/teacher-code" element={<P.TeacherCodeRequest />} />
      <Route path="/signup/teacher" element={<P.SignupTeacher />} />
      <Route path="/signup/instructor" element={<P.SignupInstructor />} />
      <Route path="/verify-email" element={<P.VerifyEmail />} />
      <Route path="/reset" element={<P.ResetPw />} />
      <Route path="/unsubscribe" element={<P.Unsubscribe />} />
      <Route path="/terms" element={<P.Terms />} />
      <Route path="/privacy" element={<P.Privacy />} />

      <Route path="/t/home" element={<Need role="teacher"><T.THome /></Need>} />
      <Route path="/t/hire" element={<Need role="teacher"><T.THire /></Need>} />
      <Route path="/t/find" element={<Need role="teacher"><T.TFind /></Need>} />
      <Route path="/t/post-new" element={<Need role="teacher"><T.TPostNew /></Need>} />
      <Route path="/t/program" element={<Need role="teacher"><T.TProgram /></Need>} />
      <Route path="/t/posts" element={<Need role="teacher"><T.TPosts /></Need>} />
      <Route path="/t/post/:id" element={<Need role="teacher"><T.TPost /></Need>} />
      <Route path="/t/cert" element={<Need role="teacher"><T.TCert /></Need>} />
      <Route path="/t/cert/:id" element={<Need role="teacher"><T.TCertForm /></Need>} />
      <Route path="/t/book" element={<Need role="teacher"><T.TBook /></Need>} />
      <Route path="/t/review" element={<Need role="teacher"><T.TReview /></Need>} />
      <Route path="/t/review/:appId" element={<Need role="teacher"><T.TReviewForm /></Need>} />
      {['/t', '/i'].map((b) => {
        const r = b === '/t' ? 'teacher' : 'instructor'
        return <React.Fragment key={b}>
          <Route path={b + '/eta'} element={<Need role={r}><EtaBoard scope="nat" /></Need>} />
          <Route path={b + '/eta/:id'} element={<Need role={r}><EtaBoard scope="nat" /></Need>} />
          <Route path={b + '/leta'} element={<Need role={r}><EtaBoard scope="rg" /></Need>} />
          <Route path={b + '/leta/:id'} element={<Need role={r}><EtaBoard scope="rg" /></Need>} />
          <Route path={b + '/dm'} element={<Need role={r}><EtaChat /></Need>} />
          <Route path={b + '/dm/:tid'} element={<Need role={r}><EtaChat /></Need>} />
        </React.Fragment>
      })}
      <Route path="/t/ask" element={<Need role="teacher"><AskView /></Need>} />
      <Route path="/t/me" element={<Need role="teacher"><T.TMe /></Need>} />

      <Route path="/i/profile" element={<Need role="instructor"><I.IProfile /></Need>} />
      <Route path="/i/stats" element={<Need role="instructor"><I.IStats /></Need>} />
      <Route path="/i/cert" element={<Need role="instructor"><I.ICert /></Need>} />
      <Route path="/i/cal" element={<Need role="instructor"><I.ICal /></Need>} />
      <Route path="/i/jobs" element={<Need role="instructor"><I.IJobs /></Need>} />
      <Route path="/i/apps" element={<Need role="instructor"><I.IApps /></Need>} />
      <Route path="/i/concerns" element={<Need role="instructor"><I.IConcerns /></Need>} />
      <Route path="/i/article" element={<Need role="instructor"><I.IArticle /></Need>} />
      <Route path="/i/plan" element={<Need role="instructor"><I.IPlan /></Need>} />
      <Route path="/i/ask" element={<Need role="instructor"><AskView /></Need>} />

      <Route path="/a/home" element={<Need role="admin"><A.AHome /></Need>} />
      <Route path="/a/search" element={<Need role="admin"><A.ASearch /></Need>} />
      <Route path="/a/cert" element={<Need role="admin"><A.ACert /></Need>} />
      <Route path="/a/certlist" element={<Need role="admin"><A.ACertList /></Need>} />
      <Route path="/a/top9" element={<Need role="admin"><A.ATop9 /></Need>} />
      <Route path="/a/teachers" element={<Need role="admin"><A.ATeachers /></Need>} />
      <Route path="/a/inst" element={<Need role="admin"><A.AInst /></Need>} />
      <Route path="/a/posts" element={<Need role="admin"><A.APosts /></Need>} />
      <Route path="/a/programs" element={<Need role="admin"><A.APrograms /></Need>} />
      <Route path="/a/settle" element={<Need role="admin"><A.ASettle /></Need>} />
      <Route path="/a/articles" element={<Need role="admin"><A.AArticles /></Need>} />
      <Route path="/a/inquiries" element={<Need role="admin"><A.AInquiries /></Need>} />
      <Route path="/a/notice" element={<Need role="admin"><A.ANotice /></Need>} />
      <Route path="/a/reviews" element={<Need role="admin"><A.AReviews /></Need>} />
      <Route path="/a/settings" element={<Need role="admin"><A.ASettings /></Need>} />
      <Route path="/a/eta" element={<Need role="admin"><AEta /></Need>} />
      <Route path="/a/ops" element={<Need role="admin"><A.AOps /></Need>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    <ModalHost />
    <Toasts />
  </Ctx.Provider>
}
