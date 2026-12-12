import { Link, Navigate, useSearchParams } from "react-router-dom";
import { Card, Empty, ErrorBox, Loading, Page, Status, useAsync } from "../../components/ui";
import { api } from "../../lib/api";
import { useState } from "react";
import { JoinTenantModal } from "../../components/TenantSwitch";
import { PopularStrip } from "./Discover";
import { useAuth } from "../../lib/auth";
import { dt, hms, minutes, rel } from "../../lib/format";

// 내 교육: 강의가 많아도 한눈에 보이게 한 줄에 하나(높이가 모두 같다)
const ORDER = { in_progress: 0, not_started: 1, completed: 2, expired: 3, canceled: 4 };
export const sortEnrollments = (list) => [...list].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9));

export function EnrollmentRow({ e }) {
  const to = e.kind === "curriculum" ? `/curricula/${e.ref_id}` : `/courses/${e.ref_id}`;
  const pctv = Math.round((e.progress || 0) * 100);
  return (
    <li className="en-row">
      <Status value={e.status} />
      <Link to={to} className="en-title" title={e.title}>
        <b>{e.title}</b>
        <span className="muted small">{e.kind === "curriculum" ? `교육과정 · 강의 ${e.courses.length}개` : "강의"}{e.due_at && ` · 마감 ${dt(e.due_at, false)}`}</span>
      </Link>
      <span className="en-progress" aria-label={`진행률 ${pctv}%`}>
        <span className="en-bar"><i style={{ width: `${pctv}%` }} /></span><b>{pctv}%</b>
      </span>
      <span className="en-due">{e.days_left != null && e.status !== "completed" &&
        <span className={`badge ${e.days_left <= 3 ? "bad" : e.days_left <= 7 ? "warn" : ""}`}>{e.days_left < 0 ? "마감 지남" : `D-${e.days_left}`}</span>}</span>
      <Link className={`btn sm ${e.status === "in_progress" ? "primary" : ""}`} to={to}>
        {e.status === "completed" ? "다시 보기" : e.status === "in_progress" ? "이어서 학습" : "시작"}</Link>
    </li>
  );
}

export function EnrollmentList({ items }) {
  return <ul className="en-list">{sortEnrollments(items).map((e) => <EnrollmentRow key={e.id} e={e} />)}</ul>;
}

// 일반 회원 홈: 소속 기관이 있으면 거기에 가입하도록 안내
function GeneralJoinCard() {
  const [open, setOpen] = useState(false);
  return (
    <div className="card join-card">
      <div><b>소속 기관이 있나요?</b>
        <p className="small muted" style={{ margin: "2px 0 0" }}>기관에서 받은 초대 코드나 기관 이름으로 가입하면, 지금 계정 그대로 그 기관 강의를 들을 수 있습니다.</p></div>
      <button className="btn primary" onClick={() => setOpen(true)}>기관 가입하기</button>
      {open && <JoinTenantModal onClose={() => setOpen(false)} />}
    </div>
  );
}

// 강사 기관의 관리자(강사)는 첫 화면 대신 '강사 홈'(관리)으로 보낸다.
// 학습자 화면을 보고 싶으면 '학습자 화면으로 보기'(/?learner=1) — 이번 창에서는 그대로 학습 화면에 머문다.
function useLearnerView() {
  const [sp] = useSearchParams();
  const want = sp.get("learner") === "1";
  try {
    if (want) sessionStorage.setItem("lms_learner_view", "1");
    return want || sessionStorage.getItem("lms_learner_view") === "1";
  } catch { return want; }
}

function NextUp({ next, resume }) {
  if (resume) {
    const pctv = resume.duration ? Math.min(100, Math.round((resume.position / resume.duration) * 100)) : null;
    return (
      <Link to={`/learn/${resume.lesson_id}`} className="lh-next">
        <span className="lh-play" aria-hidden="true">▶</span>
        <span className="lh-next-t"><small>이어서 보기</small><b>{resume.course}</b><span>{resume.lesson} · {hms(resume.position)}부터</span>
          {pctv != null && <span className="lh-bar"><i style={{ width: `${pctv}%` }} /></span>}</span>
      </Link>
    );
  }
  if (next) {
    const to = next.kind === "curriculum" ? `/curricula/${next.ref_id}` : `/courses/${next.ref_id}`;
    const pctv = Math.round((next.progress || 0) * 100);
    return (
      <Link to={to} className="lh-next">
        <span className="lh-play" aria-hidden="true">▶</span>
        <span className="lh-next-t"><small>{next.status === "in_progress" ? "이어서 학습" : "시작하기"}</small><b>{next.title}</b>
          <span>{pctv}% 진행{next.due_at && ` · 마감 ${dt(next.due_at, false)}`}</span><span className="lh-bar"><i style={{ width: `${pctv}%` }} /></span></span>
      </Link>
    );
  }
  return null;
}

export function Home() {
  const { tenant, user, isStaff } = useAuth();
  const learnerView = useLearnerView();
  const toAdmin = !!tenant?.billing && isStaff && !learnerView;
  const { data: d, error, loading, reload } = useAsync(() => (toAdmin ? Promise.resolve(null) : api.get("/api/learn/dashboard")), [toAdmin]);
  if (toAdmin) return <Navigate to="/admin" replace />;
  // 기관이 바꾸지 않은 기본 문구(서버 DEFAULT_BRANDING)는 학습 홈에서는 쓰지 않고 상황에 맞는 말을 보여 준다
  const br = tenant?.branding || {};
  const b = { hero_title: br.hero_title !== "배움을 이어가는 곳" ? br.hero_title : null, hero_text: br.hero_text !== "필요한 교육을 언제 어디서나." ? br.hero_text : null };
  if (loading || !d) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} onRetry={reload} /></Page>;
  const s = d.summary;
  const next = d.enrollments.find((e) => e.status === "in_progress") || d.enrollments.find((e) => e.status === "not_started");
  const empty = d.enrollments.length === 0;
  const side = [
    d.plan_today.length > 0 && (
      <Card key="plan" title="오늘의 학습 계획" actions={<Link to="/my?tab=plan">계획</Link>}>
        <ul className="timeline">{d.plan_today.map((i) => <li key={i.id}><time>{i.minutes}분</time><span>{i.done ? "✓ " : ""}{i.title}</span></li>)}</ul>
      </Card>),
    d.upcoming.length > 0 && (
      <Card key="up" title="다가오는 일정">
        <ul className="timeline">{d.upcoming.slice(0, 8).map((u, i) => (
          <li key={i}><time>{dt(u.at, false).slice(5)}</time><span>
            {u.kind === "exam" ? <Link to={`/exams/${u.ref_id}`}>📝 {u.title}</Link> : u.kind === "assignment" ? <Link to={`/assignments/${u.ref_id}`}>📎 {u.title}</Link> : <>⏰ {u.title}</>}
          </span></li>))}</ul>
      </Card>),
    d.notices.length > 0 && (
      <Card key="notice" title="공지사항" actions={<Link to="/community">더보기</Link>}>
        <ul className="timeline">{d.notices.map((n) => <li key={n.id}><time>{dt(n.created_at, false).slice(5)}</time><Link to={`/posts/${n.id}`}>{n.title}</Link></li>)}</ul>
      </Card>),
  ].filter(Boolean);
  return (
    <Page>
      <section className="lh-hero">
        <div className="lh-hero-text">
          <p className="lh-hello">{user.name}님, 반가워요</p>
          <h1>{b.hero_title || (empty ? "무엇을 배워 볼까요?" : "오늘도 한 걸음 더")}</h1>
          <p>{b.hero_text || (empty ? "아직 듣는 강의가 없어요. 강의를 둘러보고 시작해 보세요." : `수강 중 ${s.in_progress}개 · 완료 ${s.completed}개`)}</p>
          {empty && <div className="row" style={{ gap: 8, marginTop: 14, flexWrap: "wrap" }}>
            <Link className="btn lh-btn" to="/catalog">강의 둘러보기</Link>
            <Link className="btn ghost lh-btn-ghost" to="/store">이용권 보기</Link>
            {tenant?.site?.home && <Link className="btn ghost lh-btn-ghost" to="/site/home">소개 보기</Link>}
          </div>}
        </div>
        <NextUp next={next} resume={d.resume[0]} />
      </section>

      {!empty && (
        <div className="lh-stats" role="list">
          <div role="listitem"><b>{Math.round(s.overall_progress * 100)}%</b><span>전체 진행률</span></div>
          <div role="listitem"><b>{s.in_progress}</b><span>수강 중</span></div>
          <div role="listitem"><b>{s.completed}</b><span>완료</span></div>
          <div role="listitem"><b>{minutes(s.total_watch_seconds)}</b><span>학습 시간</span></div>
          <div role="listitem"><b>Lv.{d.points.level}</b><span>{d.points.points}P</span></div>
        </div>)}

      {tenant?.is_general && <GeneralJoinCard />}
      <PopularStrip />

      <div className={side.length ? "grid c3" : ""}>
        <div style={side.length ? { gridColumn: "span 2" } : undefined} className="stack">
          {!empty && (
            <Card title={`내 강의 ${d.enrollments.length}개`} actions={<Link to="/my">전체 보기</Link>}>
              <EnrollmentList items={sortEnrollments(d.enrollments).slice(0, 6)} />
              {d.enrollments.length > 6 && <Link className="btn ghost block" style={{ marginTop: 8 }} to="/my">나머지 {d.enrollments.length - 6}개 더 보기</Link>}
            </Card>)}
          {d.resume.length > 1 && (
            <Card title="최근 본 영상">
              <ul className="timeline">{d.resume.slice(1).map((r) => (
                <li key={r.lesson_id}><time>{rel(r.last_watched_at)}</time>
                  <div className="row between"><span><b>{r.course}</b> · {r.lesson}</span><Link className="btn sm" to={`/learn/${r.lesson_id}`}>{hms(r.position)}부터</Link></div></li>))}</ul>
            </Card>)}
          <Card title={empty ? "이런 강의는 어때요?" : "추천 강의"} actions={<Link to="/catalog">강의 전체</Link>}>
            {d.recommendations.length ? <div className="lh-recs">{d.recommendations.map((r) => (
              <Link key={r.course_id} to={`/courses/${r.course_id}`} className="lh-rec">
                <span className="lh-rec-thumb" aria-hidden="true">{r.title.slice(0, 1)}</span>
                <span><b>{r.title}</b><span className="small muted">{r.enrolled ? "수강 중" : r.reasons.join(" · ")}</span></span>
              </Link>))}</div>
              : <Empty title="아직 추천할 강의가 없어요"><Link to="/catalog">강의 둘러보기</Link></Empty>}
          </Card>
        </div>
        {side.length > 0 && <div className="stack">{side}</div>}
      </div>
    </Page>
  );
}
