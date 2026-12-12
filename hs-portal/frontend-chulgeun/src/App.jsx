import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, clearLaborHistory, clearToken, featureOn, getToken, setUnauthorizedHandler } from "./api.js";
import Login from "./pages/Login.jsx";
import Join from "./pages/Join.jsx";
import Home from "./pages/Home.jsx";
import Checkin from "./pages/Checkin.jsx";
import Log from "./pages/Log.jsx";
import Board from "./pages/Board.jsx";
import MyInfo from "./pages/MyInfo.jsx";
import Resume from "./pages/Resume.jsx";
import LifePlan from "./pages/LifePlan.jsx";
import Labor from "./pages/Labor.jsx";
import Videos from "./pages/Videos.jsx";
import { THome, TAlerts, TBoard, TStudents, TSchool, TResumes, TEvents, TQuotes, TLabor, TVideos } from "./pages/Teacher.jsx";
import Counselor from "./pages/Counselor.jsx";
import Admin from "./pages/Admin.jsx";
import CoverLetters from "./pages/CoverLetters.jsx";
import CoverLetterEdit from "./pages/CoverLetterEdit.jsx";
import InterviewQuestions from "./pages/InterviewQuestions.jsx";
import Footer from "./Footer.jsx";
import { Privacy, Terms } from "./pages/Legal.jsx";

// 메뉴: [주소, 이름, 기능 스위치(없으면 늘 보임)]. 2·3차 기능은 서버 스위치(GET /api/me features)가 켜졌을 때만 보인다.
// 학교 일정은 인생플랜 달력에 [학교]로 나오므로 plan 스위치를 따른다.
// 이력관리(이력서·자기소개서)는 2026-12-06 대표 결정으로 앞당김 — 자기소개서 메뉴는 이 안에 합침(대표 결정 2번).
// 먼저 나온 '자기소개서 작성 (이직용)' 화면(/cover-letters, 기록해 자기소개서 화면을 옮김)은 따로 메뉴를 두지 않고
// 이력관리 > 자기소개서 칸의 링크로 연다. 그 화면에 있을 때도 '이력관리' 메뉴를 켜 둔다(onPath).
const NAV = {
  student: [["/", "홈"], ["/checkin", "한 주 체크하기"], ["/log", "기록"], ["/plan", "인생플랜", "plan"], ["/resume", "이력관리"],
    ["/board", "고민 게시판"], ["/labor", "노동법", "labor"], ["/videos", "출근해 영상", "videos"], ["/me", "내 정보"]],
  teacher: [["/t", "이번 주 요약"], ["/t/alerts", "한 주 체크 알림"], ["/t/board", "고민 게시판"], ["/t/students", "학생 현황"],
    ["/t/resumes", "학생 이력관리"], ["/t/events", "학교 일정", "plan"], ["/t/quotes", "출근길 한마디", "quote_manage"],
    ["/t/labor", "노동법 질문", "labor"], ["/t/videos", "영상 시청", "videos"], ["/t/school", "학교 설정"], ["/me", "내 정보"]],
  counselor: [["/c", "고민 게시판"]],
  super: [["/admin", "운영"], ["/me", "내 정보"]],
  none: [],
};
const navFor = (role, me) => (NAV[role] || []).filter(([, , f]) => !f || featureOn(me, f));
const HOME = { student: "/", teacher: "/t", counselor: "/c", super: "/admin", none: "/" };

function who(me) {
  if (!me) return "";
  if (me.kind === "counselor") return `${me.name.replace(/\s*강사$/, "")} 강사님${me.certified ? " · 인증강사" : ""}`;
  if (me.role === "teacher") return `${me.school?.name || ""} · ${me.name} 선생님`;
  if (me.role === "student" && me.school) {
    return `${me.school.name}${me.class_name ? " " + me.class_name : ""}${me.week_no ? " · 현장실습 " + me.week_no + "주차" : ""}`;
  }
  return me.name || "";
}

export default function App() {
  const [me, setMe] = useState(null);
  const [ready, setReady] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();

  const logout = () => { clearToken(); clearLaborHistory(); setMe(null); nav("/login"); };

  useEffect(() => {
    setUnauthorizedHandler(() => { clearToken(); setMe(null); });
    if (!getToken()) { setReady(true); return; }
    const kind = localStorage.getItem("chulgeun_kind");
    (kind === "counselor" ? api.get("/counselor/me") : api.get("/me"))
      .then(setMe).catch(() => clearToken()).finally(() => setReady(true));
  }, []);

  const role = me ? (me.kind === "counselor" ? "counselor" : me.role) : null;
  const isT = role === "teacher";
  useEffect(() => { document.body.classList.toggle("teacher", isT); }, [isT]);
  useEffect(() => {
    const items = navFor(role, me);
    const hit = items.find(([p]) => onPath(loc.pathname, p));
    document.title = "출근해" + (hit ? " · " + hit[1] : "");
    window.scrollTo(0, 0);
  }, [loc.pathname, role, me]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return null;

  const onLogin = (m) => {
    localStorage.setItem("chulgeun_kind", m.kind);
    setMe(m);
    nav(m.kind === "member" && m.role === "student" && !m.joined ? "/join" : HOME[m.kind === "counselor" ? "counselor" : m.role]);
  };

  if (!me) {
    return (
      <Routes>
        <Route path="/terms" element={<Public><Terms /></Public>} />
        <Route path="/privacy" element={<Public><Privacy /></Public>} />
        <Route path="*" element={<><Login onLogin={onLogin} /><Footer /></>} />
      </Routes>
    );
  }

  const items = navFor(role, me);
  const on = (f) => featureOn(me, f);
  const needJoin = role === "student" && !me.joined;
  const closed = (role === "student" || role === "teacher") && me.school && !me.school.open;

  return (
    <>
      <header className="top">
        <div className="top-in">
          <Link className="logo" to={HOME[role]}>출근해</Link>
          <nav className="nav" aria-label="주 메뉴">
            {!needJoin && items.map(([p, label]) => (
              <Link key={p} to={p} className={onPath(loc.pathname, p) ? "on" : ""} aria-current={loc.pathname === p ? "page" : undefined}>{label}</Link>
            ))}
          </nav>
          <span className="who">{who(me)}</span>
          <button className="chip" onClick={logout}>로그아웃</button>
        </div>
      </header>
      <main id="app" tabIndex={-1}>
        {loc.pathname === "/terms" ? <Terms />
          : loc.pathname === "/privacy" ? <Privacy />
          : role === "none" ? <NoRole me={me} />
          : closed ? <Closed />
          : needJoin ? <Join me={me} onDone={(m) => { setMe(m); nav("/"); }} />
          : (
            <Routes>
              {role === "student" && <>
                <Route path="/" element={<Home me={me} />} />
                <Route path="/checkin" element={<Checkin />} />
                <Route path="/log" element={<Log />} />
                <Route path="/resume" element={<Resume me={me} />} />
                <Route path="/board" element={<Board me={me} />} />
                {on("plan") && <Route path="/plan" element={<LifePlan />} />}
                {on("labor") && <Route path="/labor" element={<Labor me={me} onChange={setMe} />} />}
                {on("videos") && <Route path="/videos" element={<Videos />} />}
                <Route path="/cover-letters" element={<CoverLetters />} />
                <Route path="/cover-letters/new" element={<CoverLetterEdit onMe={setMe} />} />
                <Route path="/cover-letters/:id" element={<CoverLetterEdit onMe={setMe} />} />
                <Route path="/cover-letters/:id/interview" element={<InterviewQuestions onMe={setMe} />} />
              </>}
              {role === "teacher" && <>
                <Route path="/t" element={<THome />} />
                <Route path="/t/alerts" element={<TAlerts />} />
                <Route path="/t/board" element={<TBoard />} />
                <Route path="/t/students" element={<TStudents />} />
                <Route path="/t/resumes" element={<TResumes />} />
                {on("plan") && <Route path="/t/events" element={<TEvents />} />}
                {on("quote_manage") && <Route path="/t/quotes" element={<TQuotes />} />}
                {on("labor") && <Route path="/t/labor" element={<TLabor />} />}
                {on("videos") && <Route path="/t/videos" element={<TVideos />} />}
                <Route path="/t/school" element={<TSchool me={me} />} />
              </>}
              {role === "counselor" && <Route path="/c" element={<Counselor me={me} />} />}
              {role === "super" && <Route path="/admin" element={<Admin />} />}
              {role !== "counselor" && <Route path="/me" element={<MyInfo me={me} onChange={setMe} />} />}
              <Route path="/terms" element={<Terms />} />
              <Route path="/privacy" element={<Privacy />} />
              <Route path="*" element={<Navigate to={HOME[role]} replace />} />
            </Routes>
          )}
      </main>
      <Footer />
    </>
  );
}

// 자기소개서 작성 (이직용)·면접 질문 화면(/cover-letters/…)에서는 '이력관리' 메뉴를 켜 둔다.
function onPath(pathname, p) {
  return pathname === p || (p === "/resume" && (pathname === "/cover-letters" || pathname.startsWith("/cover-letters/")));
}

function Public({ children }) {
  return (
    <>
      <header className="top"><div className="top-in"><Link className="logo" to="/">출근해</Link></div></header>
      <main>{children}</main>
      <Footer />
    </>
  );
}

function NoRole({ me }) {
  return (
    <section className="card col" style={{ maxWidth: 640, gap: 14 }}>
      <h1>{me.name}님, 아직 볼 수 있는 화면이 없어요</h1>
      <p className="sub" style={{ fontSize: 15, lineHeight: 1.7 }}>
        출근해는 현장실습 학생과 그 학교 담당 선생님이 써요. 선생님이라면 학교 담당 선생님이나 출근해 운영자에게
        이 이메일({me.email})을 담당 선생님으로 넣어 달라고 해 주세요. 넣은 뒤 다시 로그인하면 선생님 화면이 열려요.
      </p>
    </section>
  );
}

function Closed() {
  return (
    <section className="card col" style={{ maxWidth: 640, gap: 14 }}>
      <h1>학교 이용 기간이 끝났어요</h1>
      <p className="sub" style={{ fontSize: 15, lineHeight: 1.7 }}>담당 선생님께 문의해 주세요.</p>
    </section>
  );
}
