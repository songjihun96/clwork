import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "./auth";
import { api } from "./api";
import FamilySites from "./components/FamilySites";
import TrialBanner from "./components/TrialBanner";
import TrialConvertModal from "./components/TrialConvertModal";
import HelpAssistant from "./components/HelpAssistant";

const Login = lazy(() => import("./pages/Login"));
const Subscribe = lazy(() => import("./pages/Subscribe"));
const MyRecords = lazy(() => import("./pages/MyRecords"));
const PaymentResult = lazy(() => import("./pages/PaymentResult"));
// 메일 결제 링크(/pay/:token) — 로그인 없이 그 계정의 결제만(2026-11-22)
function PayLink() { const { token } = useParams(); return <Subscribe link={token} />; }
function PayLinkResult() { const { token } = useParams(); return <PaymentResult link={token} />; }
const Home = lazy(() => import("./pages/Home"));
const Journals = lazy(() => import("./pages/Journals"));
const JournalEdit = lazy(() => import("./pages/JournalEdit"));
const CoverLetters = lazy(() => import("./pages/CoverLetters"));
const Account = lazy(() => import("./pages/Account"));
const Signup = lazy(() => import("./pages/Signup"));
const Admin = lazy(() => import("./pages/Admin"));
const CoverLetterEdit = lazy(() => import("./pages/CoverLetterEdit"));
const InterviewQuestions = lazy(() => import("./pages/InterviewQuestions"));
const NotForRole = lazy(() => import("./pages/NotForRole"));
const SharedJournal = lazy(() => import("./pages/SharedJournal"));
const Refund = lazy(() => import("./pages/Refund"));
const Pricing = lazy(() => import("./pages/Pricing"));
const Contact = lazy(() => import("./pages/Contact"));
const Inquiries = lazy(() => import("./pages/Inquiries"));
const SchoolSeats = lazy(() => import("./pages/SchoolSeats"));
const SchoolHome = lazy(() => import("./pages/SchoolHome"));
const SchoolClasses = lazy(() => import("./pages/SchoolClasses"));
const SchoolTeachers = lazy(() => import("./pages/SchoolClasses").then((m) => ({ default: m.SchoolTeachers })));
const StudentRecords = lazy(() => import("./pages/StudentRecords"));
const TeacherVerify = lazy(() => import("./pages/TeacherVerify"));
const TeacherHome = lazy(() => import("./pages/TeacherHome"));
const Portfolio = lazy(() => import("./pages/Portfolio"));
const PortfolioEditor = lazy(() => import("./pages/PortfolioEditor"));
const SharedPortfolio = lazy(() => import("./pages/SharedPortfolio"));
const Landing = lazy(() => import("./pages/Landing"));
const Notices = lazy(() => import("./pages/Notices"));
const DailyDiary = lazy(() => import("./pages/DailyDiary"));
const Community = lazy(() => import("./pages/Community"));
const CommunityPost = lazy(() => import("./pages/Community").then((m) => ({ default: m.CommunityPost })));
const CommunityBoard = lazy(() => import("./pages/Community").then((m) => ({ default: m.CommunityBoard })));
const Videos = lazy(() => import("./pages/Videos"));
const VideoView = lazy(() => import("./pages/Videos").then((m) => ({ default: m.VideoView })));
// 이용 안내(/guide) — 역할별 흐름·메뉴 설명·자주 막히는 곳·처음 안내 다시 보기(첫 이용자 UX 2026-12)
const GuidePage = lazy(() => import("./guide/GuidePage"));

// 첫 화면: 로그인 전에는 서비스 소개(랜딩), 학생은 내 홈, 그 밖의 역할은 그 역할의 첫 화면.
function HomeGate() {
  const { user, loading } = useAuth();
  if (loading) return <div className="wrap page"><p>불러오는 중…</p></div>;
  if (!user) return <Landing />;
  if (user.role !== "student") return <Navigate to={homeFor(user)} replace />;
  return <Home />;
}

// 역할별로 쓸 수 있는 화면이 다르다. 서버의 권한 규칙과 정확히 맞춘다.
//   학생   : 일지 작성 · 포트폴리오(자기소개서는 예전 기능으로 남겨 둠)
//   선생님 : 제출된 학생 기록 확인
//   학교·관리자 : 이 서비스 대상이 아니다(본 사이트에서 이용)
// 제출된 학생 기록을 볼 수 있는 역할
export const canViewStudentRecords = (user) =>
  !!user && ["teacher", "school", "admin"].includes(user.role);

export function homeFor(user) {
  if (!user) return "/login";
  if (user.role === "student") return "/";
  if (user.role === "admin") return "/admin";
  // 학교 계정은 학생 기록 대신 우리 학교 현황을 먼저 본다.
  if (user.role === "school") return "/school";
  // 선생님은 자기 홈(살펴볼 것·내 학급 현황)을 먼저 본다(2026-10 추가).
  if (user.role === "teacher") return "/teacher";
  if (canViewStudentRecords(user)) return "/students";
  return "/unsupported";
}

// 로그인이 필요한 화면을 감싼다. role 을 주면 그 역할만 통과시킨다.
function Guard({ children, role }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="wrap page"><p>불러오는 중…</p></div>;
  // 로그인하고 나면 보던 화면(예: 이용권 구매)으로 돌아오게 주소를 들고 간다.
  if (!user) {
    return <Navigate replace
      to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} />;
  }
  // 권한이 없으면 오류 대신 그 역할이 쓸 수 있는 화면으로 보낸다.
  const allowed = Array.isArray(role) ? role : role ? [role] : null;
  if (allowed && !allowed.includes(user.role)) return <Navigate to={homeFor(user)} replace />;
  return children;
}

export default function App() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  // 로그아웃하면 어느 화면에 있었든 첫 화면(소개)으로 간다. 공지사항처럼 로그인 없이도
  // 열리는 화면에서 로그아웃하면 그 자리에 남아, 홈으로 가는 길이 안 보였다.
  const signOut = () => { logout(); navigate("/", { replace: true }); };
  const onLanding = !user && location.pathname === "/";
  const isStudent = user && user.role === "student";
  const isTeacher = canViewStudentRecords(user);

  // 헤더는 메뉴 수·화면 폭에 따라 두 줄로 접힌다(아이패드 등). 그 실제 높이를
  // --header-h 로 알려, 아래에 붙어 있는(sticky) 패널이 헤더 밑에 깔려
  // 단추를 눌러도 헤더가 가로채는 일이 없게 한다(2026-11-19).
  // 게시판 안 읽은 댓글 알림 수(2026-11-23). 게시판 화면이 알림을 읽으면 community:refresh 를 보낸다.
  // 공개 전(관리자가 '학생에게 공개'를 켜기 전)이면 메뉴에서 게시판을 아예 뺀다. 모르는 동안에도 숨긴다.
  const [boardUnread, setBoardUnread] = useState(0);
  const [boardShown, setBoardShown] = useState(false);
  useEffect(() => {
    if (!isStudent) { setBoardUnread(0); setBoardShown(false); return undefined; }
    const get = () => api.communityBoards().then((r) => {
      setBoardShown(!r.access?.hidden);
      setBoardUnread(r.unread || 0);
    }).catch(() => setBoardShown(false));
    get();
    window.addEventListener("community:refresh", get);
    return () => window.removeEventListener("community:refresh", get);
  }, [isStudent, user?.id]);

  const headerRef = useRef(null);
  useEffect(() => {
    const el = headerRef.current;
    if (!el) return;
    const put = () =>
      document.documentElement.style.setProperty("--header-h", `${el.offsetHeight}px`);
    put();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", put);
      return () => window.removeEventListener("resize", put);
    }
    const ro = new ResizeObserver(put);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  return (
    <>
      <header className="header" ref={headerRef}>
        <div className="wrap header-inner">
          <Link to="/" className="brand">
            기록해 <em>ㄱㄹ</em>
          </Link>
          {/* 이용 안내 — 메뉴 줄이 아니라 로고 옆 작은 링크(첫 이용자 UX 2026-12). 메뉴 줄 수·순서를 바꾸지 않는다. 관리자는 뺀다. */}
          {user && user.role !== "admin" && (
            <NavLink to="/guide" className={({ isActive }) => `nav-util${isActive ? " on" : ""}`} title="이용 안내">
              <span className="nav-util-q" aria-hidden="true">?</span><span className="nav-util-text">이용 안내</span>
            </NavLink>
          )}
          <nav className="nav">
            {isStudent && (
              <>
                <NavLink to="/" end className={({ isActive }) => (isActive ? "on" : "")}>
                  홈
                </NavLink>
                <NavLink to="/journals" className={({ isActive }) => (isActive ? "on" : "")}>
                  내 기록
                </NavLink>
                <NavLink to="/my-diary" className={({ isActive }) => (isActive ? "on" : "")}>
                  하루 일기
                </NavLink>
                {/* 이용권을 자소서·연구로 나눈 뒤(2d32f6b)로는 자소서도 학교가
                    돈을 내고 사는 상품이라, 메뉴에 없으면 산 학교조차 어디서
                    쓰는지 못 찾는다. 포트폴리오·기록 화면 안내 링크만으론
                    부족해 다시 메뉴에 올린다. */}
                <NavLink to="/cover-letters" className={({ isActive }) => (isActive ? "on" : "")}>
                  자기소개서
                </NavLink>
                {/* 순서 '홈·내 기록·하루 일기·자기소개서·소통게시판·내 정보·공지사항'과
                    이름 '소통게시판'은 2026-11-24 대표님 요청 */}
                {boardShown && (
                  <NavLink to="/community" className={({ isActive }) => (isActive ? "on" : "")}>
                    소통게시판
                    {boardUnread > 0 && <span className="badge badge-danger cm-count">{boardUnread}</span>}
                  </NavLink>
                )}
                <NavLink to="/account" className={({ isActive }) => (isActive ? "on" : "")}>
                  내 정보
                </NavLink>
              </>
            )}
            {user?.role === "school" && (
              <NavLink to="/school" end className={({ isActive }) => (isActive ? "on" : "")}>
                우리 학교
              </NavLink>
            )}
            {/* 선생님 권한 주는 곳을 찾기 쉽게 따로 메뉴로(2026-12-01 사용자 요청) */}
            {user?.role === "school" && (
              <NavLink to="/school/teachers" className={({ isActive }) => (isActive ? "on" : "")}>
                선생님 권한
              </NavLink>
            )}
            {user?.role === "teacher" && (
              <NavLink to="/teacher" end className={({ isActive }) => (isActive ? "on" : "")}>
                홈
              </NavLink>
            )}
            {(user?.role === "school" || user?.role === "teacher") && (
              <NavLink to="/school/seats" className={({ isActive }) => (isActive ? "on" : "")}>
                이용권
              </NavLink>
            )}
            {user?.role === "school" && (
              <NavLink to="/school/classes" className={({ isActive }) => (isActive ? "on" : "")}>
                학생 명단
              </NavLink>
            )}
            {/* 관리자에게는 이 메뉴를 띄우지 않는다. 학생 기록은 민감한
                개인정보라 담당 교사와 학교가 보는 것이고, 관리자는 업무상
                필요할 때만 들어가야 한다. 주소로는 여전히 들어갈 수 있고
                그때는 열람 기록이 남는다.
                예전에는 '학생 기록'과 '학생별 기록 · AI 생기부'가 메뉴 두 개로
                따로 있었는데, 결국 같은 학생 상세 화면으로 이어져 헷갈린다는
                의견이 있어 하나로 합쳤다. */}
            {isTeacher && user?.role !== "admin" && (
              <NavLink to="/students" className={({ isActive }) => (isActive ? "on" : "")}>
                학생 기록
              </NavLink>
            )}
            {/* 재학생 인증은 예전엔 우리동네 직업계고 선생님 화면에 있었다(2026-10 이동). */}
            {user?.role === "teacher" && (
              <NavLink to="/verify" className={({ isActive }) => (isActive ? "on" : "")}>
                재학생 인증
              </NavLink>
            )}
            {/* 선생님·학교 → 개발사 건의·문의(2026-11-21) */}
            {(user?.role === "teacher" || user?.role === "school") && (
              <NavLink to="/inquiries" className={({ isActive }) => (isActive ? "on" : "")}>
                개발자에게 보내기
              </NavLink>
            )}
            {user?.role === "admin" && (
              <NavLink to="/admin" className={({ isActive }) => (isActive ? "on" : "")}>
                관리
              </NavLink>
            )}
            {/* 로그인 전 다른 화면(공지사항 등)에서는 첫 화면으로 돌아가는 길을 둔다 */}
            {!user && !onLanding && (
              <NavLink to="/" end className={({ isActive }) => (isActive ? "on" : "")}>
                홈
              </NavLink>
            )}
            {/* 로그인 전 첫 화면에서는 소개 구역으로 가는 길을 둔다 */}
            {onLanding && (
              <>
                <a href="#how" className="nav-anchor">이용 방법</a>
                <a href="#diaries" className="nav-anchor">세 가지 일지</a>
                <a href="#resume" className="nav-anchor">자기소개서</a>
              </>
            )}
            {/* 영상 메뉴는 일단 뺐다(2026-11-21 대표님 요청). /videos 주소는 그대로 열린다.
                로그인 전·다른 역할에는 그 자리에 가격 안내(서비스 금액)를 둔다. */}
            {/* 학생 위쪽 메뉴의 '유료 신청'은 뺐다(2026-11-21 대표님 요청). 학생은 내 정보의 빨간
                '유료 서비스 신청' 단추·무료 종료 띠·전환 창으로 신청한다. */}
            {!isStudent && (
              <NavLink to="/pricing" className={({ isActive }) => (isActive ? "on" : "")}>
                서비스 금액
              </NavLink>
            )}
            <NavLink to="/notices" className={({ isActive }) => (isActive ? "on" : "")}>
              공지사항
            </NavLink>
            {user && (
              <a href="#logout" onClick={(e) => { e.preventDefault(); signOut(); }}>
                로그아웃
              </a>
            )}
            {/* 누구나 문의하기(2026-11-29). 로그인한 사람은 아래쪽(바닥글)에서 연다. */}
            {!user && (
              <NavLink to="/contact" className={({ isActive }) => (isActive ? "on" : "")}>
                문의하기
              </NavLink>
            )}
            {!user && <NavLink to="/login">로그인</NavLink>}
            {!user && <Link to="/signup" className="btn btn-primary btn-sm nav-start">시작하기</Link>}
          </nav>
        </div>
      </header>

      {isStudent && <TrialBanner />}
      {/* 무료 체험 끝나기 하루 전·마지막 날·끝난 뒤 들어오면 유료 전환을 묻는 창 */}
      {isStudent && !user.school_code && <TrialConvertModal />}
      {/* AI 사용 도우미 — 학생 화면 어디서나(2026-10-24). 공유 링크 화면처럼 로그인 없는 곳엔 없다. */}
      {isStudent && <HelpAssistant />}

      <main>
        <Suspense fallback={<div className="wrap page"><p>불러오는 중…</p></div>}>
          <Routes>
            {/* 공유 링크. 로그인 없이 열려야 하므로 Guard 를 두지 않는다. */}
            <Route path="/journal-share/:token" element={<SharedJournal />} />
            <Route path="/portfolio-share/:token" element={<SharedPortfolio />} />
            {/* 결제 전에 읽을 수 있어야 하므로 로그인을 요구하지 않는다. */}
            <Route path="/refund" element={<Refund />} />
            <Route path="/pricing" element={<Pricing />} />
            <Route path="/contact" element={<Contact />} />
            <Route path="/login" element={<Login />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/admin" element={<Guard role="admin"><Admin /></Guard>} />
            <Route path="/" element={<HomeGate />} />
            <Route path="/notices" element={<Notices />} />
            <Route path="/guide" element={<Guard role={["student", "teacher", "school"]}><GuidePage /></Guard>} />
            {/* 로그인 없이도 열린다(무료 영상). 유료 영상은 서버가 이용권을 확인한다. */}
            <Route path="/videos" element={<Videos />} />
            <Route path="/videos/:id" element={<VideoView />} />
            <Route path="/notices/:id" element={<Notices />} />
            <Route path="/journals" element={<Guard role="student"><Journals /></Guard>} />
            <Route path="/journals/new" element={<Guard role="student"><JournalEdit /></Guard>} />
            <Route path="/journals/:id" element={<Guard role="student"><JournalEdit /></Guard>} />
            {/* 하루 일기 — 그날 일지를 일기처럼 · 지난 일기 · 타임라인 (2026-10-31). 학생 본인만. */}
            <Route path="/my-diary" element={<Guard role="student"><DailyDiary /></Guard>} />
            <Route path="/community" element={<Guard role="student"><Community /></Guard>} />
            <Route path="/community/b/:board" element={<Guard role="student"><CommunityBoard /></Guard>} />
            <Route path="/community/:id" element={<Guard role="student"><CommunityPost /></Guard>} />
            {/* 재료는 자기소개서 편집 화면으로 합쳤다. 옛 링크는 목록으로 보낸다. */}
            <Route path="/materials" element={<Navigate to="/cover-letters" replace />} />
            <Route path="/account" element={<Guard role="student"><Account /></Guard>} />
            <Route path="/cover-letters" element={<Guard role="student"><CoverLetters /></Guard>} />
            <Route path="/cover-letters/new" element={<Guard role="student"><CoverLetterEdit /></Guard>} />
            <Route path="/cover-letters/:id" element={<Guard role="student"><CoverLetterEdit /></Guard>} />
            <Route path="/cover-letters/:id/interview" element={<Guard role="student"><InterviewQuestions /></Guard>} />
            <Route path="/portfolio" element={<Guard role="student"><Portfolio /></Guard>} />
            <Route path="/portfolio/:id" element={<Guard role="student"><PortfolioEditor /></Guard>} />
            {/* 개인 결제는 없어졌다. 예전 주소는 자기소개서 화면으로 보낸다.
                거기서 학교에서 받은 등록 코드를 넣는다. */}
            <Route path="/subscribe" element={<Guard role="student"><Subscribe /></Guard>} />
            <Route path="/my-records" element={<Guard role="student"><MyRecords /></Guard>} />
            {/* 이용권은 학교가 산다. 학생에게는 신청 내역이 없다.
                예전에 개인 결제한 계정의 환불은 '내 정보'에서 처리한다.
                옛 주소로 들어오면 그쪽으로 보낸다. */}
            <Route path="/orders" element={<Navigate to="/subscribe" replace />} />
            <Route path="/school"
              element={<Guard role={["school", "admin"]}><SchoolHome /></Guard>} />
            {/* 이용권은 학교가 산다. 학교 계정만 들어갈 수 있다. */}
            <Route path="/school/seats"
              element={<Guard role={["school", "teacher", "admin"]}><SchoolSeats /></Guard>} />
            {/* 학생 명단·담당 과목 배정은 결제·이용권과 무관해서 따로 뺐다.
                예전엔 '이용권' 메뉴 안 탭으로 섞여 있어 찾기 어려웠다. */}
            <Route path="/school/classes"
              element={<Guard role={["school", "admin"]}><SchoolClasses /></Guard>} />
            <Route path="/school/teachers"
              element={<Guard role={["school", "admin"]}><SchoolTeachers /></Guard>} />
            <Route path="/payment/result" element={<Guard role="student"><PaymentResult /></Guard>} />
            {/* 메일의 결제 링크 — 로그인 없이 그 계정의 결제 화면만(2026-11-22) */}
            <Route path="/pay/:token" element={<PayLink />} />
            <Route path="/pay/:token/result" element={<PayLinkResult />} />
            <Route path="/unsupported" element={<Guard><NotForRole /></Guard>} />
            {/* /teacher 는 예전엔 학생 기록으로 보내는 옛 주소였고, 지금은 선생님 홈이다. */}
            <Route path="/teacher" element={<Guard role="teacher"><TeacherHome /></Guard>} />
            <Route path="/students" element={<Guard role={["teacher", "school", "admin"]}><StudentRecords /></Guard>} />
            <Route path="/students/:id" element={<Guard role={["teacher", "school", "admin"]}><StudentRecords /></Guard>} />
            <Route path="/verify" element={<Guard role="teacher"><TeacherVerify /></Guard>} />
            <Route path="/inquiries" element={<Guard role={["teacher", "school"]}><Inquiries /></Guard>} />
            {/* 관찰 기록 기능은 없앴다(2026-10). 예전 주소는 학생 기록으로 보낸다. */}
            <Route path="/observations/*" element={<Navigate to="/students" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </main>

      <footer className="footer">
        <div className="wrap">
          기록해 · 우리동네 직업계고 부가서비스<br />
          운영 특성화고신문 · 대표 강승구 · 사업자등록번호 214-13-75982 · 통신판매업 신고 제2026-경기양주-3388호<br />
          경기도 양주시 고암동 128-2 대영빌딩 4층 4-1호 · 호스팅 제공 네이버클라우드 주식회사<br />
          문의 news@sinmoon.net · 070-7867-7970 ·{" "}
          <a href="https://udjschool.ggm.kr/privacy">개인정보처리방침</a> ·{" "}
          <a href="https://udjschool.ggm.kr/terms">이용약관</a> ·{" "}
          <Link to="/refund">환불 규정</Link> ·{" "}
          <Link to="/contact">문의하기</Link>

          <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
            <FamilySites current="diary" />
          </div>
        </div>
      </footer>
    </>
  );
}
