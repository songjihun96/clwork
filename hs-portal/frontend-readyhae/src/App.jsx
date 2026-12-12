import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api, clearToken, getToken, LINKS, setToken, setUnauthorizedHandler } from "./api";
import { Icon, ToastProvider } from "./ui";
import Footer from "./Footer";
import { Forgot, Join, Login, SetPassword } from "./pages/Auth";
import Account from "./pages/Account";
import { Board, Home, Notices, Videos } from "./pages/Student";
import Lessons from "./pages/Lessons";
import Study from "./pages/Study";
import Plan from "./pages/Plan";
import Qna from "./pages/Qna";
import Connect, { can } from "./pages/Connect";
import GuidePage from "./guide/GuidePage";
import "./guide/guide.css";
import Community, { CommunityBoard, CommunityPost } from "./pages/Community";
import { AdminCareer, AdminCommunity, SuperCommunity } from "./pages/AdminCommunity";
import Apply from "./pages/Apply";
import { SuperApplications, SuperLicenseSettings } from "./pages/SuperLicense";
import {
  AdminBoard, AdminMembers, AdminNotice, AdminPlans, AdminProgress, AdminQna, AdminVideos, AdminWork,
} from "./pages/Admin";
import { AdminSchool, AdminTeachers } from "./pages/AdminSchool";
import { SuperConsult, SuperDashboard, SuperLessons, SuperSchools, SuperStudy } from "./pages/Super";
import { Privacy, Terms } from "./pages/Legal";
import { DevInquiry, SuperDevInquiry } from "./pages/DevInquiry";

const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

export const STUDENT_MENU = [
  // '게시판' 하나 안에 학교정보·학과별·우리 기수 게시판(2026-11-24 대표님 요청, 탭은 pages/Student.jsx BoardTabs)
  ["/home", "홈"], ["/notice", "공지사항"], ["/board", "게시판"], ["/lessons", "우리학교활용능력1급 영상 시청"],
  ["/videos", "학교/학과영상"], ["/study", "입학전 공부하기"], ["/plan", "3년 플랜"], ["/qna", "학교에 질문하기"],
];
export const ADMIN_MENU = [
  ["/admin/progress", "시청 현황"], ["/admin/members", "회원 관리"], ["/admin/work", "내용 요약·느낀 점"],
  ["/admin/plans", "학생 3년 플랜"], ["/admin/videos", "영상 링크 관리"], ["/admin/qna", "질문 답변"],
  ["/admin/notice", "공지 관리"], ["/admin/board", "게시판 관리"], ["/admin/community", "기수 게시판 관리"],
  ["/admin/school", "학교 정보"], ["/admin/career", "학과 자격증·취업처"],
  ["/admin/teachers", "선생님 계정"], ["/dev-inquiries", "개발자에게 보내기"],
];
// 선생님 권한 주는 곳은 찾기 쉽게 메뉴 맨 위에 따로 묶는다(2026-12-01 사용자 요청)
const STAFF_MENU = ["/admin/teachers", "선생님 계정·권한"];
export const SUPER_MENU = [
  ["/super/dashboard", "전체 현황"], ["/super/lessons", "차시 콘텐츠 관리"], ["/super/study", "학과 학습 콘텐츠"],
  ["/super/schools", "학교·관리자 계정"], ["/super/applications", "이용권 신청"], ["/super/license", "이용권·기능 설정"],
  ["/super/community", "기수 게시판 관리"],
  ["/super/consult", "컨설팅 신청"], ["/super/dev-inquiries", "개발자에게 보내기"],
];
const MENUS = { student: STUDENT_MENU, teacher: ADMIN_MENU, super: SUPER_MENU };
// 학생 메뉴 중 학교 연결·이용권이 있어야 열리는 것(들어가기 전에 자물쇠로 미리 알린다, 실제로 막는 것은 서버)
const MENU_FEATURE = { "/notice": "notice", "/board": "notice", "/videos": "videos", "/qna": "qna", "/lessons": "lessons_watch", "/plan": "plan" };
const SCHOOL_ONLY = ["/notice", "/board", "/videos", "/qna"];
function menuLocked(user, to) {
  if (user.role !== "student") return false;
  if (!user.connected && SCHOOL_ONLY.includes(to)) return true;
  return MENU_FEATURE[to] ? !can(user, MENU_FEATURE[to]) : false;
}
const ROLE_LABEL = { student: "예비 신입생", teacher: "학교 관리자", super: "최종관리자" };

// 입학하는 해. 이용 기간은 입학 전 겨울에 시작하므로 시작일로 정한다(12월 시작 → 다음 해 3월 입학,
// 1~2월 시작 → 그해 3월 입학). 시작일이 없으면 이용 기간 끝에서 짐작하고, 둘 다 없으면 null.
export function entryYearOf(school) {
  if (school?.period_start) {
    const [y, m] = school.period_start.split("-").map(Number);
    return m >= 3 ? y + 1 : y;
  }
  if (school?.period_end) return Number(school.period_end.slice(0, 4)) - 2;
  return null;
}

// 학생이 지금 몇 학년인지. 학년은 3월에 바뀐다. 학교 연결 전이면 예비 신입생.
export function studentStage(user, now = new Date()) {
  // 재학생용 코드로 등록한 학생은 서버가 정해 준 입학 연도(user.entry_year)를 쓴다
  const entry = user?.entry_year || entryYearOf(user?.school);
  if (user?.role !== "student" || !entry) return { grade: 0, label: "예비 신입생" };
  const schoolYear = now.getMonth() + 1 >= 3 ? now.getFullYear() : now.getFullYear() - 1;
  const grade = schoolYear - entry + 1;
  if (grade < 1) return { grade: 0, label: "예비 신입생" };
  if (grade > 3) return { grade: 4, label: "졸업생" };
  return { grade, label: `${grade}학년` };
}

export function homeOf(user) {
  return user ? MENUS[user.role][0][0] : "/login";
}

function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const [badges, setBadges] = useState({});

  const logout = useCallback(() => { clearToken(); setUser(null); }, []);
  useEffect(() => { setUnauthorizedHandler(logout); }, [logout]);

  useEffect(() => {
    if (!getToken()) { setReady(true); return; }
    api.get("/auth/me").then(setUser).catch(() => clearToken()).finally(() => setReady(true));
  }, []);

  const signIn = useCallback((res) => { setToken(res.access_token); setUser(res.user); }, []);
  const refreshBadges = useCallback(async () => {
    if (!user) return;
    try {
      if (user.role === "teacher") {
        const c = await api.get("/school/context");
        setBadges({ "/admin/qna": c.waiting_questions, "/admin/community": c.board_pending });
      } else if (user.role === "student") {
        const n = await api.get("/notices");
        setBadges({ "/notice": n.length });
        // 기수 게시판 안 읽은 댓글 알림(이용권 학교만 열림)
        const b = await api.get("/community/boards").catch(() => null);
        if (b) setBadges((x) => ({ ...x, "/board": b.unread }));
      } else if (user.role === "super") {
        const d = await api.get("/super/dashboard");
        setBadges({ "/super/consult": d.consults_new, "/super/applications": d.applications_new });
      }
    } catch { /* 배지는 없어도 된다 */ }
  }, [user]);
  useEffect(() => { refreshBadges(); }, [refreshBadges]);

  return (
    <AuthCtx.Provider value={{ user, setUser, signIn, logout, ready, badges, refreshBadges }}>
      {children}
    </AuthCtx.Provider>
  );
}

function Banners() {
  const { user } = useAuth();
  // 학교에 연결된 입학 전 합격생에게는 '입학 전부터 외부활동/학습일지'를 권한다(2026-11-29 사용자 요청).
  const preEntry = user?.connected && studentStage(user).grade === 0;
  return (
    <>
      {preEntry ? (
        <a className="banner diary compact" href={LINKS.diaryActivity} target="_blank" rel="noopener noreferrer">
          <div>
            <span className="tag">기록해</span>
            <h2>입학 전부터 외부활동/학습일지를 써 보세요</h2>
            <p>혼자 한 공부나 학교 밖 활동을 지금부터 기록해 두면 입학 뒤 자기소개서와 면접 준비 자료가 돼요. 준비해 계정으로 바로 로그인할 수 있어요.</p>
          </div>
          <span className="btn primary">일지 쓰러 가기 <Icon name="external" size={15} /><span className="sr-only">(새 창)</span></span>
        </a>
      ) : (
        <a className="banner diary compact" href={LINKS.diary} target="_blank" rel="noopener noreferrer">
          <div>
            <span className="tag">기록해</span>
            <h2>입학 후 학교생활과 수업내용을 기록하세요</h2>
            <p>매일 작성한 학교생활일지와 수업일지는 자기소개서의 재료와 면접을 대비할 수 있는 자료가 될 수 있습니다. 준비해 계정으로 바로 로그인할 수 있어요.</p>
          </div>
          <span className="btn primary">기록해 바로가기 <Icon name="external" size={15} /><span className="sr-only">(새 창)</span></span>
        </a>
      )}
      <a className="banner consult compact" href={LINKS.consult} target="_blank" rel="noopener noreferrer">
        <div>
          <span className="tag">진로·취업 컨설팅</span>
          <h2>3년 학교생활 플랜, 전문가와 함께 세워요</h2>
          <p>학년별 목표 점검, 자격증 로드맵, 취업·진학 전략까지 1:1로 상담해 드립니다.</p>
        </div>
        <span className="btn on-dark">컨설팅 신청하기 <Icon name="external" size={15} /><span className="sr-only">(새 창)</span></span>
      </a>
    </>
  );
}

function Shell({ children }) {
  const { user, logout, badges } = useAuth();
  const loc = useLocation();
  // 우리 기수 게시판은 최종관리자가 공개하기 전까지 학생·선생님 메뉴에서 뺀다(2026-11-23, me.board_open)
  const menu = MENUS[user.role].filter(([to]) => user.board_open || !["/community", "/admin/community"].includes(to));
  const stage = studentStage(user);
  const who = user.role === "super" ? "준비해 운영팀 · 최종관리자"
    : user.role === "teacher" ? `${user.name} 선생님 · ${user.is_chief ? "총괄 관리자" : (user.scope_major ? user.scope_major.name + " 담당" : "전체 학과")}`
      : `${user.name} · ${!user.major ? "학교 코드를 등록하면 학교와 연결돼요"
        : stage.grade === 0 ? user.major.name + " 합격" : stage.grade > 3 ? user.major.name + " 졸업" : `${user.major.name} ${stage.label} 재학중`}`;
  useEffect(() => { window.scrollTo(0, 0); }, [loc.pathname]);
  return (
    <>
      <header className="topbar">
        <div className="topbar-in">
          <Link className="logo" to={menu[0][0]}>준비해 <em>ㅈㅂ</em></Link>
          <div className="school">
            <b>{user.role === "super" ? "준비해 통합 관리" : user.school?.name || "학교 연결 전"}</b>
            <span>{who}</span>
          </div>
          <div className="spacer" />
          {user.role !== "super" ? <Link className="btn sm ghost guide-link" to="/guide" aria-label="이용 안내"><span className="guide-q" aria-hidden="true">?</span><span className="guide-t">이용 안내</span></Link> : null}
          <Link className="btn sm ghost" to="/account">내 정보</Link>
          <button className="btn sm" type="button" onClick={logout}>로그아웃</button>
        </div>
      </header>
      {user.school && !user.school.open ? (
        <div className="period-end" role="status">이 학교의 준비해 이용 기간이 끝났어요. 지금까지의 기록은 볼 수 있지만 새로 쓰거나 고칠 수는 없어요.</div>
      ) : null}
      <div className="shell">
        <aside className="side">
          <nav className="nav" aria-label="메뉴">
            {user.role === "teacher" ? (
              <>
                <div className="nav-label">선생님 권한</div>
                <NavLink to={STAFF_MENU[0]} className={({ isActive }) => (isActive ? "on" : "")}>
                  <span>{STAFF_MENU[1]}</span>
                </NavLink>
              </>
            ) : null}
            <div className="nav-label" style={user.role === "teacher" ? { marginTop: 10 } : undefined}>{user.role === "student" ? stage.label : ROLE_LABEL[user.role]}</div>
            {menu.filter(([to]) => user.role !== "teacher" || to !== STAFF_MENU[0]).map(([to, label]) => {
              // 우리 기수 게시판(/community)도 '게시판' 메뉴 안이다
              const here = loc.pathname.startsWith(to) || (to === "/board" && loc.pathname.startsWith("/community"));
              return (
              <NavLink key={to} to={to} className={({ isActive }) => (isActive || here ? "on" : "")}
                aria-current={here ? "page" : undefined}>
                <span>{label}</span>
                {menuLocked(user, to) ? <span className="nav-lock" title={user.connected ? "이용권 회원 기능" : "학교 코드를 등록하면 열려요"}>
                  <Icon name="lock" size={14} /><span className="g-sr">{user.connected ? "(이용권 회원 기능)" : "(학교 연결 뒤 열림)"}</span></span> : null}
                {badges[to] ? <span className="count">{badges[to]}</span> : null}
              </NavLink>
              );
            })}
          </nav>
          {user.role === "student" ? <div className="side-banners"><Banners /></div> : null}
        </aside>
        {/* 학교에 연결되면(가입 코드 등록) 화면을 새로 그려 학교 자료를 다시 불러온다 */}
        <main id="main" key={user.school?.id || "no-school"}>
          {children}
          {user.role === "student" ? <div className="main-banners"><Banners /></div> : null}
        </main>
      </div>
    </>
  );
}

function Guard({ role, children }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <div className="empty" style={{ margin: 40 }}>불러오는 중이에요…</div>;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (role && user.role !== role) return <Navigate to={homeOf(user)} replace />;
  return <Shell>{children}</Shell>;
}

function PublicOnly({ children }) {
  const { user, ready } = useAuth();
  if (!ready) return null;
  if (user) return <Navigate to={homeOf(user)} replace />;
  return children;
}

// 로그인 여부를 확인한 뒤에 그린다(로그인한 선생님이면 신청서에 학교·담당자를 채워 준다)
function ReadyGate({ children }) {
  const { ready } = useAuth();
  return ready ? children : null;
}

function RootRedirect() {
  const { user, ready } = useAuth();
  if (!ready) return null;
  // 로그인 전에는 첫 주소(/)에서 바로 소개·로그인 화면을 보여 준다(검색에 올라가는 대표 주소)
  return user ? <Navigate to={homeOf(user)} replace /> : <Login />;
}

// 검색엔진용: 화면마다 제목·대표 주소(canonical)·색인 여부를 맞춘다.
// 공개 화면만 색인하고, 로그인 뒤 화면은 noindex(robots.txt 와 같은 기준).
const SITE = "https://readyhae.ggm.kr";
const DEFAULT_TITLE = "준비해 | 특성화고·마이스터고 예비 신입생 입학 준비와 3년 플랜";
const PUBLIC_PAGES = {
  "/": { title: DEFAULT_TITLE, canonical: "/" },
  "/login": { title: DEFAULT_TITLE, canonical: "/" },
  "/join": { title: "가입하기 | 준비해", canonical: "/join" },
  "/terms": { title: "이용약관 | 준비해", canonical: "/terms" },
  "/privacy": { title: "개인정보 수집·이용 안내 | 준비해", canonical: "/privacy" },
  "/apply": { title: "학교 이용권 신청 | 준비해", canonical: "/apply" },
};
function setHead(selector, make, attr, value) {
  let el = document.head.querySelector(selector);
  if (!el) { el = make(); document.head.appendChild(el); }
  el.setAttribute(attr, value);
}
function Seo() {
  const { pathname } = useLocation();
  useEffect(() => {
    const page = PUBLIC_PAGES[pathname];
    document.title = page ? page.title : "준비해";
    setHead('meta[name="robots"]', () => Object.assign(document.createElement("meta"), { name: "robots" }),
      "content", page ? "index, follow" : "noindex, nofollow");
    setHead('link[rel="canonical"]', () => Object.assign(document.createElement("link"), { rel: "canonical" }),
      "href", SITE + (page ? page.canonical : pathname));
  }, [pathname]);
  return null;
}

const S = (el) => <Guard role="student">{el}</Guard>;
const A = (el) => <Guard role="teacher">{el}</Guard>;
const P = (el) => <Guard role="super">{el}</Guard>;

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <Seo />
          <Routes>
            <Route path="/" element={<RootRedirect />} />
            <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
            <Route path="/join" element={<PublicOnly><Join /></PublicOnly>} />
            <Route path="/forgot" element={<Forgot />} />
            <Route path="/set-password" element={<SetPassword />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/account" element={<Guard><Account /></Guard>} />
            <Route path="/guide" element={<Guard><GuidePage /></Guard>} />

            <Route path="/home" element={S(<Home />)} />
            <Route path="/notice" element={S(<Notices />)} />
            <Route path="/board" element={S(<Board />)} />
            <Route path="/lessons" element={S(<Lessons />)} />
            <Route path="/videos" element={S(<Videos />)} />
            <Route path="/study" element={S(<Study />)} />
            <Route path="/plan" element={S(<Plan />)} />
            <Route path="/qna" element={S(<Qna />)} />
            <Route path="/community" element={S(<Community />)} />
            <Route path="/community/b/:board" element={S(<CommunityBoard />)} />
            <Route path="/community/:id" element={S(<CommunityPost />)} />
            <Route path="/connect" element={S(<Connect />)} />

            <Route path="/admin/progress" element={A(<AdminProgress />)} />
            <Route path="/admin/members" element={A(<AdminMembers />)} />
            <Route path="/admin/work" element={A(<AdminWork />)} />
            <Route path="/admin/plans" element={A(<AdminPlans />)} />
            <Route path="/admin/videos" element={A(<AdminVideos />)} />
            <Route path="/admin/qna" element={A(<AdminQna />)} />
            <Route path="/admin/notice" element={A(<AdminNotice />)} />
            <Route path="/admin/board" element={A(<AdminBoard />)} />
            <Route path="/admin/school" element={A(<AdminSchool />)} />
            <Route path="/admin/community" element={A(<AdminCommunity />)} />
            <Route path="/admin/career" element={A(<AdminCareer />)} />
            <Route path="/admin/teachers" element={A(<AdminTeachers />)} />
            <Route path="/dev-inquiries" element={A(<DevInquiry />)} />

            <Route path="/super/dashboard" element={P(<SuperDashboard />)} />
            <Route path="/super/lessons" element={P(<SuperLessons />)} />
            <Route path="/super/study" element={P(<SuperStudy />)} />
            <Route path="/super/schools" element={P(<SuperSchools />)} />
            <Route path="/super/consult" element={P(<SuperConsult />)} />
            <Route path="/super/community" element={P(<SuperCommunity />)} />
            <Route path="/super/applications" element={P(<SuperApplications />)} />
            <Route path="/super/license" element={P(<SuperLicenseSettings />)} />
            <Route path="/super/dev-inquiries" element={P(<SuperDevInquiry />)} />
            <Route path="/apply" element={<ReadyGate><Apply /></ReadyGate>} />
            <Route path="*" element={<RootRedirect />} />
          </Routes>
          <Footer />
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  );
}
