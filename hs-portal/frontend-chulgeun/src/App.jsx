import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, clearToken, getToken, setUnauthorizedHandler } from "./api.js";
import Login from "./pages/Login.jsx";
import Join from "./pages/Join.jsx";
import Home from "./pages/Home.jsx";
import Checkin from "./pages/Checkin.jsx";
import Log from "./pages/Log.jsx";
import Board from "./pages/Board.jsx";
import MyInfo from "./pages/MyInfo.jsx";
import Resume from "./pages/Resume.jsx";
import { THome, TAlerts, TBoard, TStudents, TSchool, TResumes } from "./pages/Teacher.jsx";
import Counselor from "./pages/Counselor.jsx";
import Admin from "./pages/Admin.jsx";
import CoverLetters from "./pages/CoverLetters.jsx";
import CoverLetterEdit from "./pages/CoverLetterEdit.jsx";
import InterviewQuestions from "./pages/InterviewQuestions.jsx";
import Footer from "./Footer.jsx";
import { Privacy, Terms } from "./pages/Legal.jsx";

// 1차 범위 메뉴(작업지시서 6장). 인생플랜·노동법·영상·구인구직은 2·3차라 아직 보이지 않는다.
// 자기소개서 작성 (이직용)은 학생에게만(2026-12-06, 기록해 자기소개서 화면을 옮김).
// 이력관리(이력서·자기소개서)는 2026-12-06 대표 결정으로 앞당김. 두 메뉴를 하나로 합칠지는 화면 담당(s3)이 정한다 — 병합 때는 둘 다 둠.
const NAV = {
  student: [["/", "홈"], ["/checkin", "한 주 체크하기"], ["/log", "기록"], ["/cover-letters", "자기소개서 작성 (이직용)"], ["/resume", "이력관리"], ["/board", "고민 게시판"], ["/me", "내 정보"]],
  teacher: [["/t", "이번 주 요약"], ["/t/alerts", "한 주 체크 알림"], ["/t/board", "고민 게시판"], ["/t/students", "학생 현황"], ["/t/resumes", "학생 이력관리"], ["/t/school", "학교 설정"], ["/me", "내 정보"]],
  counselor: [["/c", "고민 게시판"]],
  super: [["/admin", "운영"], ["/me", "내 정보"]],
  none: [],
};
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

  const logout = () => { clearToken(); setMe(null); nav("/login"); };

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
    const items = NAV[role] || [];
    const hit = items.find(([p]) => p === loc.pathname)
      || (loc.pathname.startsWith("/cover-letters/") ? items.find(([p]) => p === "/cover-letters") : null);
    document.title = "출근해" + (hit ? " · " + hit[1] : "");
    window.scrollTo(0, 0);
  }, [loc.pathname, role]);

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

  const items = NAV[role] || [];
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

// 자기소개서 쓰기·면접 질문 화면에서도 '자기소개서 작성 (이직용)' 메뉴를 켜 둔다.
function onPath(pathname, p) {
  return pathname === p || (p === "/cover-letters" && pathname.startsWith("/cover-letters/"));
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
