import { useState } from "react";
import { Link } from "react-router-dom";
import { api, featureOn } from "../api.js";
import { Head, Loading, longDate, useLoad } from "../ui.jsx";

const ic = (d) => (
  <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#2453D4" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: d }} />
);
const I = {
  log: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',
  meet: '<path d="M4 5h16v10H9l-5 4z"/><path d="M8 9h8M8 12h5"/>',
  up: '<path d="M12 19V6M6 12l6-6 6 6"/><path d="M5 21h14"/>',
  board: '<path d="M4 5h16v11h-7l-4 4v-4H4z"/><path d="M10 9.5a2 2 0 1 1 3 1.7c-.6.4-1 .8-1 1.5"/>',
  resume: '<rect x="4" y="3" width="16" height="18" rx="2"/><circle cx="12" cy="9" r="2.5"/><path d="M8 17c.6-2 2.2-3 4-3s3.4 1 4 3"/>',
  plan: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
  law: '<path d="M12 4v16M7 20h10M5 8h14"/><path d="M5 8l-2.5 6h5zM19 8l-2.5 6h5z"/>',
  video: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 9l5 3-5 3z"/>',
};
// 시안 순서. 마지막 칸이 기능 스위치 — 꺼진 기능 타일은 보이지 않는다(구인구직은 아직 없음).
// 자기소개서는 이력관리 안으로 합침(2026-12-06 대표 결정).
const TILES = [["/log?k=work", "log", "업무일지", "오늘 한 일과 배운 점"], ["/log?k=meeting", "meet", "회의록", "결정된 것과 내 할 일"],
  ["/log?k=selfdev", "up", "자기개발일지", "자격증·공부 기록"], ["/plan", "plan", "인생플랜", "1년·3년·5년 목표", "plan"],
  ["/resume", "resume", "이력관리", "이력서·자기소개서"], ["/board", "board", "고민 게시판", "강사님이 답해 줘요"],
  ["/labor", "law", "노동법 궁금해요", "공식 자료로 답해요", "labor"], ["/videos", "video", "출근해 영상", "사랑받는 신입사원 외", "videos"]];

export default function Home({ me }) {
  const [q, setQ] = useState(0);
  const [d, err] = useLoad(() => api.get("/s/home", { q }), [q]);
  if (!d) return <Loading error={err} />;
  const first = me.name.length >= 3 ? me.name.slice(1) : me.name;
  const c = d.check;
  const days = d.week_work_days;
  const banner = c.done
    ? ["이번 주 체크하기를 마쳤어요", "다음 한 주 체크하기는 다음 주 금요일이에요", "다시 보기"]
    : c.open
      ? ["한 주 체크하기가 열렸어요", "매주 금요일, 한 주를 돌아봐요 · 30초면 끝나요", "시작하기"]
      : ["한 주 체크하기는 금요일에 열려요", "매주 금요일, 한 주를 돌아봐요 · 30초면 끝나요", "지난 결과"];
  return (
    <>
      <Head title={`안녕하세요, ${first}님. 오늘도 출근 수고했어요`} />
      {/* 개인정보 처리방침 개정 안내(2026-12-06 게시, 12-13·12-14 시행 — 출근해는 공지 게시판이 없어 홈에 한 줄). 12-20 까지 보임.
          12-14 분은 업종·직무(app/jobfields.py JOBFIELDS_FROM)·상담 강사에게 보이는 학생 정보 줄(board.student_profile). */}
      {String(d.today || "").slice(0, 10) <= "2026-12-20" && (
        <Link to="/privacy" className="tile" style={{ padding: "14px 20px" }}>
          <span style={{ width: 10, height: 10, borderRadius: 5, background: "#A3470C", flexShrink: 0 }} />
          <span><b>개인정보 처리방침이 바뀌어요(12월 13일·14일 시행)</b><small>이력관리·기록해 일지 불러오기(13일), 업종·직무 입력과 상담 강사에게 보이는 학년·현장실습 주차(14일) · 눌러서 보기</small></span>
        </Link>
      )}
      <div className="grid g340">
        <section style={{ background: "#FFF1E3", borderRadius: 20, padding: 28, display: "flex", flexDirection: "column", gap: 14 }}>
          <span style={{ fontSize: 13, fontWeight: 700, color: "#A3470C" }}>오늘의 출근길 한마디 · {longDate(d.today)}</span>
          {(d.quote.by === "teacher" || d.quote.kind === "teacher") && (
            <span style={{ alignSelf: "flex-start", fontSize: 12, fontWeight: 700, color: "#0B5E52", background: "#E3F4F0", borderRadius: 8, padding: "3px 10px" }}>우리 학교 선생님 한마디</span>
          )}
          <p style={{ fontSize: 22, fontWeight: 700, lineHeight: 1.55, whiteSpace: "pre-wrap" }}>{d.quote.text}</p>
          <span className="sub">{d.quote.source}</span>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="pill" onClick={() => setQ(q + 1)}>다른 한마디</button>
          </div>
        </section>
        <div className="col" style={{ gap: 20 }}>
          <Link to="/checkin" style={{ textDecoration: "none", background: "#2453D4", borderRadius: 20, padding: "24px 28px", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, color: "#fff" }}>
            <span className="col" style={{ gap: 6 }}>
              <span style={{ fontSize: 19, fontWeight: 700 }}>{banner[0]}</span>
              <span style={{ fontSize: 14, color: "#DCE5FF" }}>{banner[1]}</span>
            </span>
            <span style={{ height: 44, padding: "0 20px", borderRadius: 22, background: "#fff", color: "#2453D4", fontSize: 15, fontWeight: 700, display: "flex", alignItems: "center", flexShrink: 0 }}>{banner[2]}</span>
          </Link>
          <section className="card col">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <h2>이번 주 기록</h2><span className="sub">업무일지 {days} / 5일</span>
            </div>
            <div className="bar"><div style={{ width: Math.min(100, days * 20) + "%" }} /></div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <span className="sub">{d.wrote_today ? "오늘 일지를 썼어요. 잘했어요!" : `오늘 일지를 쓰면 이번 주 ${days + 1}일째예요.`}</span>
              <Link to="/log?k=work" style={{ fontSize: 14, fontWeight: 700 }}>{d.wrote_today ? "기록 보기" : "오늘 일지 쓰기"}</Link>
            </div>
          </section>
        </div>
      </div>
      <section className="col"><h2>메뉴</h2>
        <div className="grid g200">
          {TILES.filter((t) => !t[4] || featureOn(me, t[4])).map((t) => (
            <Link key={t[2]} className="tile" to={t[0]}>{ic(I[t[1]])}<span><b>{t[2]}</b><small>{t[3]}</small></span></Link>
          ))}
        </div>
      </section>
      {d.pending_answers > 0 && (
        <Link to="/board" className="tile" style={{ padding: "18px 24px" }}>
          <span style={{ width: 10, height: 10, borderRadius: 5, background: "#2453D4", flexShrink: 0 }} />
          <span><b>내 고민에 강사님 답변 {d.pending_answers}개가 달렸어요</b><small>마음에 드는 답변을 채택해 주세요</small></span>
        </Link>
      )}
    </>
  );
}
