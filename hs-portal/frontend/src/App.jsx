import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { ROLE_LABEL, api } from "./api";
import { ORG } from "./org";
import { useAuth } from "./auth";
import NoticeCenter from "./components/NoticeCenter";
import Icon from "./Icon";
import { IS_DEV_SITE } from "./devsite";

// 첫 화면에 필요 없는 페이지는 방문할 때 내려받는다 (초기 번들 축소)
const Search = lazy(() => import("./pages/Search"));
const AdminPanel = lazy(() => import("./pages/AdminPanel"));
const SchoolAdmin = lazy(() => import("./pages/SchoolAdmin"));
const DevInquiries = lazy(() => import("./pages/DevInquiries"));
const Contact = lazy(() => import("./pages/Contact"));
// 학교 미리보기(2026-11-30): 선생님 초대 링크·비회원 설명회 신청 취소 링크
const SchoolDedicated = lazy(() => import("./pages/PreviewLinks").then((m) => ({ default: m.SchoolDedicated })));
const PreviewReport = lazy(() => import("./pages/PreviewReport"));
const PreviewInvite = lazy(() => import("./pages/PreviewLinks").then((m) => ({ default: m.PreviewInvite })));
const PreviewCancel = lazy(() => import("./pages/PreviewLinks").then((m) => ({ default: m.PreviewCancel })));
const Quiz = lazy(() => import("./pages/Quiz"));
// 일지 작성 기능은 diary.ggm.kr 로 분리했다. 이 경로는 안내 후 넘겨주기만 한다.
const JournalMoved = lazy(() => import("./pages/JournalMoved"));
const JournalShare = lazy(() => import("./pages/JournalShare"));
const Events = lazy(() => import("./pages/Events"));
const Shorts = lazy(() => import("./pages/Shorts"));
const VideoPage = lazy(() => import("./pages/VideoPage"));
const AdminVideos = lazy(() => import("./pages/AdminVideos"));
const Briefing = lazy(() => import("./pages/Briefing"));
const Special = lazy(() => import("./pages/Special"));
const AdminBriefing = lazy(() => import("./pages/AdminBriefing"));
const AdminGraduateVideo = lazy(() => import("./pages/AdminGraduateVideo"));
const AdminCareerGuide = lazy(() => import("./pages/AdminCareerGuide"));
const Consulting = lazy(() => import("./pages/Consulting"));
const GraduateVideo = lazy(() => import("./pages/GraduateVideo"));
const CounselingPage = lazy(() => import("./pages/Counseling"));
const AdminApplications = lazy(() => import("./pages/AdminApplications"));
const Favorites = lazy(() => import("./pages/Favorites"));
const Account = lazy(() => import("./pages/Account"));
const ChangePassword = lazy(() => import("./pages/ChangePassword"));
const ChangePhone = lazy(() => import("./pages/ChangePhone"));
const ChangeEmail = lazy(() => import("./pages/ChangeEmail"));
const DeleteAccount = lazy(() => import("./pages/DeleteAccount"));
const GuardianConsent = lazy(() => import("./pages/GuardianConsent"));
const FindAccount = lazy(() => import("./pages/FindAccount"));
const Privacy = lazy(() => import("./pages/Privacy"));
const Terms = lazy(() => import("./pages/Terms"));
const Refund = lazy(() => import("./pages/Refund"));
const Signup = lazy(() => import("./pages/Signup"));
const SchoolAdmission = lazy(() => import("./pages/SchoolAdmission"));
const UniversityPage = lazy(() => import("./pages/UniversityPage"));
const UniversitiesPage = lazy(() => import("./pages/UniversitiesPage"));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage"));
const AdminUniversities = lazy(() => import("./pages/AdminUniversities"));
const SchoolAccountRequest = lazy(() => import("./pages/SchoolAccountRequest"));
const Interviews = lazy(() => import("./pages/Interviews"));
const InterviewPage = lazy(() => import("./pages/InterviewPage"));
const AdminInterviews = lazy(() => import("./pages/AdminInterviews"));
const Notices = lazy(() => import("./pages/Notices"));
// 전국·지역 익명 게시판(2026-11-29). 학생만, 관리자가 공개할 때까지 메뉴에 없다.
const Board = lazy(() => import("./pages/Board"));
const BoardList = lazy(() => import("./pages/Board").then((m) => ({ default: m.BoardList })));
const BoardPost = lazy(() => import("./pages/Board").then((m) => ({ default: m.BoardPost })));
// 이용 안내(첫 이용자 UX 2026-12). 비로그인도 본다.
const GuidePage = lazy(() => import("./guide/GuidePage"));

import FloatingButton from "./components/FloatingButton";
import { Toaster, toast } from "./toast";
import FamilySites from "./components/FamilySites";
import PhoneSetupNotice from "./components/PhoneSetupNotice";
import PasswordChangeNotice from "./components/PasswordChangeNotice";
import Login from "./pages/Login";
import SchoolPage from "./pages/SchoolPage";
import Home from "./pages/Home";

// 역할이 맞지 않아 홈으로 보낼 때 알리는 말(첫 이용자 UX 2026-12). 예전엔 아무 말 없이 홈으로 갔다.
const ROLE_ONLY = {
  student: "이 화면은 학생·학부모 계정만 볼 수 있어요.",
  admin: "이 화면은 관리자만 볼 수 있어요.",
  school: "이 화면은 학교 계정·선생님만 볼 수 있어요.",
  teacher: "이 화면은 학교 계정·선생님만 볼 수 있어요.",
};

function Guard({ role, children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  const roles = role ? (Array.isArray(role) ? role : [role]) : null;
  const wrongRole = !!(user && roles && !roles.includes(user.role));
  const firstRole = roles ? roles[0] : "";
  const told = useRef(false);   // 개발 모드(StrictMode)에서 두 번 뜨지 않게
  useEffect(() => {
    if (!wrongRole || told.current) return;
    told.current = true;
    toast.error(ROLE_ONLY[firstRole] || "이 계정으로는 볼 수 없는 화면이에요.");
  }, [wrongRole, firstRole]);
  if (loading) return <div className="wrap" style={{ padding: 60 }}><div className="empty"><p>확인 중…</p></div></div>;
  // 로그인하면 보던 주소로 돌아오게 next 를 붙인다(Login.jsx 가 우리 사이트 경로만 받는다).
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  if (wrongRole) return <Navigate to="/" replace />;
  return children;
}

function Header() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const location = useLocation();

  // 페이지가 바뀌면 모바일 메뉴를 닫는다
  useEffect(() => { setOpen(false); }, [location.pathname]);

  // 영상(숏츠)은 아직 공개 전이라 관리자에게만 메뉴를 보여준다.
  // 서버도 같은 기준으로 막으므로, 주소를 직접 쳐도 학생에게는 안 열린다.
  const [videosPublic, setVideosPublic] = useState(false);

  useEffect(() => {
    api.videosVisibility()
      .then((r) => setVideosPublic(!!r.public))
      .catch(() => setVideosPublic(false));
  }, []);

  // 아직 준비가 안 된 메뉴는 관리자가 내려 둘 수 있다.
  // 못 받아오면 다 보이는 쪽으로 둔다 — 서버가 잠깐 대답을 못 한다고 해서
  // 메뉴가 통째로 사라지면 그게 더 큰 사고다.
  const [nav, setNav] = useState({});
  useEffect(() => {
    api.navVisibility().then(setNav).catch(() => setNav({}));
  }, []);
  // 관리자에게는 내려 둔 메뉴도 보여 준다. 안 그러면 끄고 나서 자기도
  // 들어갈 길이 없다.
  const navOn = (key) => nav[key] !== false || user?.role === "admin";
  // 학생 '대학 정보' 메뉴는 등록된 대학이 하나라도 있을 때만(배포 직후 빈 화면을 내보이지 않게).
  const [hasUnivs, setHasUnivs] = useState(false);
  useEffect(() => {
    if (user?.role !== "student") return;
    api.universities({ size: 1 }).then((r) => setHasUnivs(r.total > 0)).catch(() => setHasUnivs(false));
  }, [user?.role]);
  // 숏츠는 공개 전이어도 관리자에게는 보여 준다 — 안 그러면 켜 보기 전까지
  // 관리자조차 들어갈 길이 없다. 서버도 같은 기준으로 막는다.
  const showShorts = videosPublic || user?.role === "admin";
  // 게시판은 관리자가 '학생에게 공개'를 켠 뒤(또는 미리 볼 학생)만 학생 메뉴에 보인다.
  const [boardOn, setBoardOn] = useState(false);
  useEffect(() => {
    if (user?.role !== "student") { setBoardOn(false); return; }
    api.boardBoards().then((r) => setBoardOn(!r.access.hidden)).catch(() => setBoardOn(false));
  }, [user?.role, user?.id]);

  const close = () => setOpen(false);

  // 메뉴가 한 줄에 다 안 들어가면(계정마다 메뉴 수가 다르다) 글자가 두 줄로 꺾이지 않게
  // 휴대폰처럼 ☰ 메뉴 버튼으로 접는다(2026-11-30). 펼친 상태로 쟀던 폭보다 화면이 넓어지면 다시 편다.
  const innerRef = useRef(null);
  const needW = useRef(0);
  const [compact, setCompact] = useState(false);
  const navKey = [user?.id, user?.role, user?.name, JSON.stringify(nav), boardOn, hasUnivs, showShorts].join("|");
  useLayoutEffect(() => { setCompact(false); }, [navKey]);
  useLayoutEffect(() => {
    const el = innerRef.current;
    if (!el) return undefined;
    // 개선안(2026-12): scrollWidth 로 재면 알림 벨 숫자 배지(오른쪽으로 6px 삐져나옴)까지 넘침으로 세어
    // 1440px PC 에서도 ☰ 로 접혔다. 헤더 안 항목들의 실제 폭 + 간격 합으로 잰다.
    const need = () => {
      const kids = [...el.children];
      const gap = parseFloat(getComputedStyle(el).columnGap) || 0;
      return Math.ceil(kids.reduce((w, c) => w + c.getBoundingClientRect().width, 0) + gap * Math.max(0, kids.length - 1));
    };
    const check = () => {
      if (!compact) {
        const w = need();
        if (w > el.clientWidth + 1) { needW.current = w; setCompact(true); }
      } else if (el.clientWidth >= needW.current) {
        setCompact(false);
      }
    };
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return () => ro.disconnect();
  }, [compact, navKey]);

  return (
    <header className={`header${compact ? " compact" : ""}`}>
      <div className="wrap header-inner" ref={innerRef}>
        <Link to="/" className="brand" onClick={close}>
          <span className="brand-mark">ㅇㅈ</span>
          우리동네 직업계고
        </Link>

        {/* 남은 기간은 **왼쪽 끝**에 둔다. 오른쪽 메뉴 줄에 끼워 두면 메뉴가
            늘어날수록 밀려나고, 좁은 화면에서는 햄버거 안으로 들어가 버려
            "매일 눈에 걸린다"는 목적이 사라진다. */}
        <PlanDday user={user} onClick={close} />

        <div className="header-right">
        <button
          className="nav-toggle"
          aria-label="메뉴 열기"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          <Icon name={open ? "close" : "menu"} size={22} />
        </button>

        <nav className={`nav ${open ? "open" : ""}`}>
          <NavLink to="/" end onClick={close} className="nav-home">홈</NavLink>
          {/* 아직 준비가 안 된 메뉴는 관리자가 내려 둘 수 있다(관리자 →
            * 공지 관리 → 상단 메뉴). 메뉴만 감출 뿐 주소는 살아 있다 —
            * 특강 안에 컨설팅·상담·영상 신청이 들어 있어서, 통째로 막으면
            * 그쪽으로 걸어 둔 링크까지 죽는다. */}
          {navOn("search") && <NavLink to="/search" onClick={close}>학교 검색</NavLink>}
          {navOn("events") && <NavLink to="/events" onClick={close}>학교 일정</NavLink>}
          {navOn("special") && (
            <NavLink to="/special" onClick={close}>온라인 설명회</NavLink>
          )}
          {navOn("interviews") && <NavLink to="/interviews" onClick={close}>학교 인터뷰</NavLink>}
          {showShorts && <NavLink to="/shorts" onClick={close}>숏츠</NavLink>}
          {navOn("quiz") && <NavLink to="/quiz" onClick={close}>진로 테스트</NavLink>}
          {navOn("notices") && <NavLink to="/notices" onClick={close}>공지사항</NavLink>}

          {/* 관리자가 켜 둔 때만(관리자 → 상단 메뉴 '대학 정보'). 서버가 이 항목을 아직
              모르는 예전 버전이면 값이 없으므로 꺼진 것으로 본다. */}
          {user?.role === "student" && hasUnivs && nav.universities === true && (
            // 학생 메뉴만 하나 늘린다(상단 줄이 넘치지 않게). '우리 학교 진학'은 대학 정보 화면 안에서, 관리자는 관리 화면에서 연다.
            <NavLink to="/universities" onClick={close}>대학 정보</NavLink>
          )}
          {boardOn && <NavLink to="/board" onClick={close}>게시판</NavLink>}
          {user?.role === "student" && <NavLink to="/favorites" onClick={close}>내 즐겨찾기</NavLink>}
          {user?.role === "school" && (
            <NavLink to="/my-school" onClick={close}>
              {user.school_level === "middle" ? "진학 지원" : "학교 관리"}
            </NavLink>
          )}
          {/* 선생님(2026-11-30)도 학교 관리를 쓴다(노출 플랜만 빼고). */}
          {user?.role === "teacher" && <NavLink to="/my-school" onClick={close}>학교 관리</NavLink>}
          {/* 학교 계정·선생님 → 개발자에게 보내기(2026-11-21, 선생님 2026-11-30) */}
          {(user?.role === "school" || user?.role === "teacher") && (
            <NavLink to="/dev-inquiries" onClick={close}>개발자에게 보내기</NavLink>
          )}
          {/* 관리자 화면은 하나로 둔다. 영상·설명회·신청 관리는 그 안에서 간다 —
            * 관리 메뉴가 상단에 넷씩 늘어서면 정작 학생이 쓸 메뉴가 밀린다. */}
          {user?.role === "admin" && <NavLink to="/admin" onClick={close}>관리자</NavLink>}

          {/* 이용 안내(첫 이용자 UX 2026-12) — 메인 메뉴가 아니라 계정·문의 옆 작은 자리에 둔다 */}
          <NavLink to="/guide" onClick={close} className="nav-util nav-util-first">이용 안내</NavLink>
          {user ? (
            <>
              <NavLink to="/account" className="who" title="마이페이지" onClick={close}>
                {user.name} · {ROLE_LABEL[user.role]}
              </NavLink>
              <button className="nav-util" onClick={() => { close(); logout(); navigate("/"); }}>로그아웃</button>
            </>
          ) : (
            <>
              {/* 누구나 문의하기(2026-11-29). 로그인한 사람은 아래쪽(바닥글)에서 연다. */}
              <NavLink to="/contact" onClick={close} className="nav-util">문의하기</NavLink>
              <NavLink to="/login" onClick={close} className="nav-util">로그인</NavLink>
              <NavLink to="/signup" className="nav-cta" onClick={close}>회원가입</NavLink>
            </>
          )}
        </nav>
        <NoticeCenter />
        </div>
      </div>
      {open && <div className="nav-backdrop" onClick={close} />}
    </header>
  );
}

export default function App() {
  // 학교 전용 주소(/s/…, 명세서 1-3장)와 인쇄용 리포트는 우동직 메뉴·검색·바닥글 없이 그 화면만.
  const { pathname } = useLocation();
  const bare = pathname.startsWith("/s/") || pathname.startsWith("/preview-report");
  return (
    <div className="shell">
      {IS_DEV_SITE && (
        <div className="dev-ribbon" role="note">
          개발 서버(디자인 개선 시안)입니다 · 자료는 운영과 같으니 글쓰기·신청은 하지 마세요 · 운영: udjschool.ggm.kr
        </div>
      )}
      {!bare && <Header />}

      <PhoneSetupNotice />
      <PasswordChangeNotice />

      <main id="main">
      <Suspense fallback={<div className="wrap" style={{ padding: "60px 0" }}>
        <div className="empty"><p>불러오는 중…</p></div>
      </div>}>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/search" element={<Search />} />
        <Route path="/quiz" element={<Quiz />} />
        <Route path="/events" element={<Events />} />
        <Route path="/shorts" element={<Shorts />} />
        <Route path="/shorts/:id" element={<Shorts />} />
        <Route path="/videos/:id" element={<VideoPage />} />
        <Route path="/journal" element={<JournalMoved />} />
        {/* 선생님 화면은 없앴다(선생님 기능은 기록해 몫). 예전 주소로 오면 "*" 가 홈으로 보낸다. */}
        <Route path="/journal-share/:token" element={<JournalShare />} />
        <Route path="/schools/:id" element={<SchoolPage />} />
        <Route path="/schools/:id/admission" element={<SchoolAdmission />} />
        <Route path="/universities" element={<UniversitiesPage />} />
        <Route path="/universities/:id" element={<UniversityPage />} />
        <Route path="/evaluations/:id" element={<EvaluationPage />} />
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/school-account-request" element={<SchoolAccountRequest />} />
        <Route path="/change-phone" element={<ChangePhone />} />
        <Route path="/change-email" element={<ChangeEmail />} />
        <Route path="/guardian-consent/:token" element={<GuardianConsent />} />
        <Route path="/preview-invite/:token" element={<PreviewInvite />} />
        <Route path="/preview/cancel/:token" element={<PreviewCancel />} />
        <Route path="/s/:slug" element={<SchoolDedicated />} />
        <Route path="/preview-report" element={<Guard role={["school", "teacher"]}><PreviewReport /></Guard>} />
        <Route path="/find-account" element={<FindAccount />} />
        <Route path="/account" element={<Guard><Account /></Guard>} />
        <Route path="/account/password" element={<Guard><ChangePassword /></Guard>} />
        <Route path="/account/delete" element={<Guard><DeleteAccount /></Guard>} />
        <Route path="/favorites" element={<Guard role="student"><Favorites /></Guard>} />
        <Route path="/my-school" element={<Guard role={["school", "teacher"]}><SchoolAdmin /></Guard>} />
        <Route path="/my-department" element={<Navigate to="/my-school" replace />} />
        <Route path="/dev-inquiries" element={<Guard role={["school", "teacher"]}><DevInquiries /></Guard>} />
        <Route path="/admin" element={<Guard role="admin"><AdminPanel /></Guard>} />
        <Route path="/admin/videos" element={<Guard role="admin"><AdminVideos /></Guard>} />
        <Route path="/admin/universities" element={<Guard role="admin"><AdminUniversities /></Guard>} />
        <Route path="/briefing" element={<Briefing />} />
        <Route path="/special" element={<Special />} />
        <Route path="/interviews" element={<Interviews />} />
        <Route path="/interviews/:id" element={<InterviewPage />} />
        <Route path="/notices" element={<Notices />} />
        <Route path="/notices/:id" element={<Notices />} />
        <Route path="/board" element={<Guard role="student"><Board /></Guard>} />
        <Route path="/board/b/:board" element={<Guard role="student"><BoardList /></Guard>} />
        <Route path="/board/:id" element={<Guard role="student"><BoardPost /></Guard>} />
        <Route path="/admin/interviews" element={<Guard role="admin"><AdminInterviews /></Guard>} />
        <Route path="/admin/briefing" element={<Guard role="admin"><AdminBriefing /></Guard>} />
        <Route path="/admin/graduate-video" element={<Guard role="admin"><AdminGraduateVideo /></Guard>} />
        <Route path="/admin/career-guide" element={<Guard role="admin"><AdminCareerGuide /></Guard>} />
        <Route path="/consulting" element={<Consulting />} />
        <Route path="/graduate-video" element={<GraduateVideo />} />
        <Route path="/counseling" element={<CounselingPage />} />
        <Route path="/admin/applications" element={<Guard role="admin"><AdminApplications /></Guard>} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="/terms" element={<Terms />} />
        <Route path="/refund" element={<Refund />} />
        <Route path="/contact" element={<Contact />} />
        <Route path="/guide" element={<GuidePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
      </main>

      {!bare && <FloatingButton />}
      <Toaster />

      {!bare && (
      <footer style={{ marginTop: "auto", borderTop: "1px solid var(--line)", padding: "24px 0", background: "var(--surface)" }}>
        <div className="wrap" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
            <span className="label" style={{ fontWeight: 700, color: "var(--ink)" }}>{ORG.operator}</span>
            <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
              <Link to="/terms" className="label" style={{ color: "var(--steel)", fontWeight: 600, textDecoration: "none" }}>
                이용약관
              </Link>
              <Link to="/refund" className="label" style={{ color: "var(--steel)", fontWeight: 600, textDecoration: "none" }}>
                환불 규정
              </Link>
              <Link to="/contact" className="label" style={{ color: "var(--steel)", fontWeight: 600, textDecoration: "none" }}>
                문의하기
              </Link>
              <Link to="/privacy" className="label" style={{ color: "var(--signal-deep)", fontWeight: 700, textDecoration: "none" }}>
                개인정보처리방침
              </Link>
            </div>
          </div>
          <VisitCounter />
          <div style={{ fontSize: 12, color: "var(--steel-light)", lineHeight: 1.7 }}>
            대표 {ORG.representative} · 사업자등록번호 {ORG.businessNumber}
            {ORG.mailOrderNumber && <> · 통신판매업 신고 {ORG.mailOrderNumber}</>}<br />
            {ORG.address}<br />
            {ORG.contactPhone} · {ORG.contactEmail}<br />
            호스팅 제공 {ORG.hostingProvider}
          </div>

          {/* 패밀리 사이트. 링크를 늘어놓으면 푸터가 길어져 드롭다운으로 둔다. */}
          <div style={{ paddingTop: 14, marginTop: 4, borderTop: "1px solid var(--line)" }}>
            <FamilySites current="udj" />
          </div>

          <div className="label" style={{ color: "var(--steel-light)" }}>
            학교 정보 출처 · 나이스 교육정보 개방 포털 · 지도 OpenStreetMap · 기사 특성화고신문 제공
          </div>
          <div className="label" style={{ color: "var(--steel-light)", marginTop: 2 }}>
            © {new Date().getFullYear()} {ORG.operator}. All rights reserved.
          </div>
        </div>
      </footer>
      )}
    </div>
  );
}

const VISITOR_KEY = "udj_visitor_id";

/** 브라우저마다 한 번 만든 임의 값. 누구인지는 알 수 없고, 하루에 같은
 *  사람을 두 번 세지 않는 데만 쓴다. 저장이 막힌 브라우저(사생활 보호
 *  모드)는 그 탭 동안만 쓰는 값을 만든다. */
function visitorId() {
  try {
    let id = localStorage.getItem(VISITOR_KEY);
    if (!id) {
      id = (window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`);
      localStorage.setItem(VISITOR_KEY, id);
    }
    return id;
  } catch {
    return `tmp-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }
}

/** 푸터의 방문자 수. 사이트를 처음 열 때 한 번 센다(서버가 하루 한 번으로 거른다).
 *  못 받아 오면 아무것도 안 띄운다 — 0 명이라고 보이는 것보다 낫다. */
function VisitCounter() {
  const [stats, setStats] = useState(null);
  useEffect(() => {
    if (IS_DEV_SITE) { api.visitStats().then(setStats).catch(() => {}); return; }
    api.visit(visitorId()).then(setStats)
      .catch(() => api.visitStats().then(setStats).catch(() => {}));
  }, []);
  if (!stats) return null;
  return (
    <div className="visit-counter" aria-label="방문자 수">
      <span>오늘 <b>{stats.today.toLocaleString()}</b>명</span>
      <span className="visit-sep" aria-hidden="true" />
      <span>누적 <b>{stats.total.toLocaleString()}</b>명</span>
    </div>
  );
}

/** 상단에 띄우는 플랜 남은 기간.
 *
 * 학교는 한 번 결제하고 1년을 쓴다. 그동안 만료일을 기억하고 있는 사람은
 * 없어서, 끊기고 나서야 "왜 안 되지"가 된다. 매일 들어오는 자리에 하루씩
 * 줄어드는 숫자를 두면 그 전에 눈에 걸린다.
 *
 * 남은 날에 따라 색이 바뀐다 — 30일 안쪽부터 눈에 띄게, 지났으면 빨갛게.
 * 무료 플랜이나 기간이 없는 경우에는 아무것도 안 띄운다.
 */
function PlanDday({ user, onClick }) {
  // 로그인 전에는 user 가 없다. 예전에는 로그인한 뒤에만 그리는 자리에
  // 있어서 이걸 안 봐도 됐는데, 왼쪽으로 옮기면서 그 울타리 밖으로 나왔다.
  const d = user?.plan_days_left;
  if (!user || user.role !== "school" || d === null || d === undefined) return null;

  const over = d < 0;
  const soon = d <= 30;
  const color = over ? "var(--color-danger)"
    : soon ? "var(--color-attention)" : "var(--steel)";
  const text = over ? `플랜만료 ${-d}일 지남`
    : d === 0 ? "플랜 오늘 만료" : `플랜만료 D-${d}`;

  return (
    <NavLink to="/my-school" onClick={onClick} className="plan-dday"
      style={{ color, borderColor: color }}
      title={user.plan_expires_at
        ? `${String(user.plan_expires_at).slice(0, 10)}까지`
        : ""}>
      {user.plan_paused ? "일시정지" : text}
    </NavLink>
  );
}
