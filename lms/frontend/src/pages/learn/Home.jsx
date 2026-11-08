import { Link } from "react-router-dom";
import { Card, Empty, ErrorBox, Loading, Page, Progress, Stat, Status, useAsync } from "../../components/ui";
import { api, withTenant } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dt, hms, minutes, rel } from "../../lib/format";

export function EnrollmentCard({ e }) {
  const to = e.kind === "curriculum" ? `/curricula/${e.ref_id}` : `/courses/${e.ref_id}`;
  return (
    <Link to={to} className="card course-card" aria-label={`${e.title}, 진행률 ${Math.round(e.progress * 100)}%`}>
      <div className="meta">
        <div className="row between"><Status value={e.status} />{e.days_left != null && e.status !== "completed" &&
          <span className={`badge ${e.days_left <= 3 ? "bad" : e.days_left <= 7 ? "warn" : ""}`}>{e.days_left < 0 ? "마감 지남" : `D-${e.days_left}`}</span>}</div>
        <h3>{e.title}</h3>
        <span className="muted small">{e.kind === "curriculum" ? `교육과정 · 강의 ${e.courses.length}개` : "단일 강의"}{e.due_at && ` · 마감 ${dt(e.due_at, false)}`}</span>
        <Progress value={e.progress} label={`${e.title} 진행률`} />
      </div>
    </Link>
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
      <div className="grid c3">
        <div style={{ gridColumn: "span 2" }} className="stack">
          <Card title="내 교육" actions={<Link to="/my">전체 보기</Link>}>
            {d.enrollments.length ? <div className="grid auto">{d.enrollments.slice(0, 6).map((e) => <EnrollmentCard key={e.id} e={e} />)}</div>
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
