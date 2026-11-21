import { Link } from "react-router-dom";
import { Card, Empty, ErrorBox, Loading, Page, Progress, Stat, Status, useAsync } from "../../components/ui";
import { api, withTenant } from "../../lib/api";
import { useState } from "react";
import { JoinTenantModal } from "../../components/TenantSwitch";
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

export function Home() {
  const { tenant, user } = useAuth();
  const { data: d, error, loading, reload } = useAsync(() => api.get("/api/learn/dashboard"), []);
  const b = tenant?.branding || {};
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} onRetry={reload} /></Page>;
  const s = d.summary;
  const next = d.enrollments.find((e) => e.status === "in_progress") || d.enrollments.find((e) => e.status === "not_started");
  const joinCard = tenant?.is_general && <GeneralJoinCard />;
  return (
    <Page>
      <div className="hero">
        <h1>{b.hero_title || `${user.name}님, 안녕하세요`}</h1>
        <p>{next ? <>다음 할 일: <b>{next.title}</b> — {Math.round(next.progress * 100)}% 진행{next.due_at && `, 마감 ${dt(next.due_at, false)}`}</> : (b.hero_text || "배정된 교육이 없습니다. 강의를 둘러보세요.")}</p>
        {d.resume[0] && <Link className="btn" style={{ marginTop: 12 }} to={`/learn/${d.resume[0].lesson_id}`}>▶ 이어보기: {d.resume[0].lesson} ({hms(d.resume[0].position)})</Link>}
      </div>
      <div className="grid c4" style={{ marginBottom: 14 }}>
        <Stat label="전체 진행률" value={`${Math.round(s.overall_progress * 100)}%`} sub={`수강 ${s.total}건`} />
        <Stat label="수강 중" value={s.in_progress} sub={`미수강 ${s.not_started}`} />
        <Stat label="수강 완료" value={s.completed} />
        <Stat label="총 학습 시간" value={minutes(s.total_watch_seconds)} sub={`레벨 ${d.points.level} · ${d.points.points}P`} />
      </div>
      {joinCard}
      <div className="grid c3">
        <div style={{ gridColumn: "span 2" }} className="stack">
          <Card title={`내 교육 ${d.enrollments.length}개`} actions={<Link to="/my">전체 보기</Link>}>
            {d.enrollments.length ? <><EnrollmentList items={sortEnrollments(d.enrollments).slice(0, 5)} />
              {d.enrollments.length > 5 && <Link className="btn ghost block" style={{ marginTop: 8 }} to="/my">나머지 {d.enrollments.length - 5}개 더 보기</Link>}</>
              : <Empty title="배정된 교육이 없습니다"><Link to="/catalog">강의 둘러보기</Link></Empty>}
          </Card>
          <Card title="이어보기">
            {d.resume.length ? <ul className="timeline">{d.resume.map((r) => (
              <li key={r.lesson_id}><time>{rel(r.last_watched_at)}</time>
                <div className="row between"><span><b>{r.course}</b> · {r.lesson}</span><Link className="btn sm" to={`/learn/${r.lesson_id}`}>{hms(r.position)}부터</Link></div></li>))}</ul>
              : <Empty title="이어 볼 영상이 없습니다" />}
          </Card>
          <Card title="추천 강의">
            {d.recommendations.length ? <div className="stack">{d.recommendations.map((r) => (
              <div key={r.course_id} className="row between"><div><Link to={`/courses/${r.course_id}`}><b>{r.title}</b></Link>
                <div className="small muted">{r.reasons.join(" · ")}{r.suggest_first.length > 0 && ` · 먼저 들으면 좋은 강의: ${r.suggest_first.join(", ")}`}</div></div>
                {r.enrolled ? <span className="badge info">수강 중</span> : <Link className="btn sm" to={`/courses/${r.course_id}`}>보기</Link>}</div>))}</div>
              : <Empty title="추천할 강의가 아직 없습니다" />}
          </Card>
        </div>
        <div className="stack">
          <Card title="오늘의 학습 계획" actions={<Link to="/my?tab=plan">계획</Link>}>
            {d.plan_today.length ? <ul className="timeline">{d.plan_today.map((i) => <li key={i.id}><time>{i.minutes}분</time><span>{i.done ? "✓ " : ""}{i.title}</span></li>)}</ul>
              : <Empty title="오늘 계획이 없습니다"><Link to="/my?tab=plan">학습 계획 만들기</Link></Empty>}
          </Card>
          <Card title="다가오는 일정">
            {d.upcoming.length ? <ul className="timeline">{d.upcoming.slice(0, 8).map((u, i) => (
              <li key={i}><time>{dt(u.at, false).slice(5)}</time><span>
                {u.kind === "exam" ? <Link to={`/exams/${u.ref_id}`}>📝 {u.title}</Link> : u.kind === "assignment" ? <Link to={`/assignments/${u.ref_id}`}>📎 {u.title}</Link> : <>⏰ {u.title}</>}
              </span></li>))}</ul> : <Empty title="2주 안에 마감이 없습니다" />}
          </Card>
          <Card title="공지사항" actions={<Link to="/community">더보기</Link>}>
            {d.notices.length ? <ul className="timeline">{d.notices.map((n) => <li key={n.id}><time>{dt(n.created_at, false).slice(5)}</time><Link to={`/posts/${n.id}`}>{n.title}</Link></li>)}</ul>
              : <Empty title="공지가 없습니다" />}
          </Card>
          <Card title="포인트·배지">
            <div className="stat"><span className="value">Lv.{d.points.level}</span><span className="sub">{d.points.points}P{d.points.next_level_at && ` · 다음 레벨까지 ${d.points.next_level_at - d.points.points}P`}</span></div>
            <div className="row" style={{ marginTop: 8 }}>{d.points.badges.map((b) => <span key={b.key} className="badge brand" title={b.description}>🏅 {b.name}</span>)}</div>
          </Card>
        </div>
      </div>
    </Page>
  );
}
