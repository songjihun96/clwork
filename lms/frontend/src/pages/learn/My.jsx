import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Card, DataTable, Empty, ErrorBox, Loading, Page, Pager, Progress, Stat, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, qs } from "../../lib/api";
import { dt, hms, minutes, pct } from "../../lib/format";
import { EnrollmentCard } from "./Home";

const ACT_ICON = { "video.open": "▶", "video.milestone": "◔", "lesson.completed": "✓", "enrollment.completed": "🏁", "exam.started": "📝",
  "exam.submitted": "📝", "quiz.answered": "❓", "assignment.submitted": "📎", "attendance.checkin": "🙋", "enrollment.started": "➕" };

export function My() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "courses";
  return (
    <Page title="내 학습">
      <Tabs value={tab} onChange={(t) => setSp({ tab: t })} tabs={[["courses", "수강"], ["timeline", "학습 타임라인"], ["history", "시청 이력"],
        ["results", "시험·과제·성적"], ["attendance", "출석"], ["calendar", "학습 달력"], ["plan", "학습 계획"], ["points", "포인트"], ["coach", "학습 상담"]]} />
      {tab === "courses" && <Courses />}
      {tab === "timeline" && <Timeline />}
      {tab === "history" && <History />}
      {tab === "results" && <Results />}
      {tab === "attendance" && <Attendance />}
      {tab === "calendar" && <CalendarView />}
      {tab === "plan" && <Plan />}
      {tab === "points" && <Points />}
      {tab === "coach" && <Coach />}
    </Page>
  );
}

function Courses() {
  const [status, setStatus] = useState("");
  const { data, loading, error } = useAsync(() => api.get(`/api/learn/my${qs({ status })}`), [status]);
  return (
    <>
      <div className="toolbar">{[["", "전체"], ["in_progress", "수강 중"], ["not_started", "미수강"], ["completed", "수강 완료"], ["expired", "기간 만료"]].map(([k, l]) =>
        <button key={k} className={`btn sm ${status === k ? "primary" : ""}`} onClick={() => setStatus(k)} aria-pressed={status === k}>{l}</button>)}</div>
      <ErrorBox error={error} />
      {loading ? <Loading /> : data.items.length ? <div className="grid auto">{data.items.map((e) => <EnrollmentCard key={e.id} e={e} />)}</div> : <Empty title="해당하는 교육이 없습니다" />}
    </>
  );
}

function Timeline() {
  const [day, setDay] = useState("");
  const list = usePagedList((f) => api.get(`/api/learn/timeline${qs({ ...f, day, size: 100 })}`), {}, [day]);
  return (
    <Card title="학습 타임라인" actions={<input type="date" className="input" value={day} onChange={(e) => setDay(e.target.value)} aria-label="날짜" />}>
      {list.loading ? <Loading /> : list.data.items.length ? (
        <ul className="timeline">{list.data.items.map((a) => (
          <li key={a.id}><time>{dt(a.at).slice(5)}</time><span><span aria-hidden="true">{ACT_ICON[a.kind] || "•"}</span> {a.title}</span></li>))}</ul>
      ) : <Empty title="기록이 없습니다" />}
      {list.data && <Pager page={list.page} size={100} total={list.data.total} onPage={list.setPage} />}
    </Card>
  );
}

function History() {
  const list = usePagedList((f) => api.get(`/api/learn/history${qs({ ...f, size: 30 })}`));
  return (
    <>
      <DataTable rows={list.data?.items} columns={[
        { key: "started_at", label: "시작", render: (r) => dt(r.started_at) },
        { key: "lesson", label: "차시", render: (r) => <Link to={`/learn/${r.lesson_id}`}>{r.lesson}</Link> },
        { key: "device", label: "기기" },
        { key: "played", label: "인정된 재생", num: true, render: (r) => hms(r.played_seconds) },
        { key: "wall", label: "머문 시간", num: true, render: (r) => hms(r.wall_seconds) },
        { key: "segments", label: "본 구간", render: (r) => r.segments.map(([s, e]) => `${hms(s)}~${hms(e)}`).join(", ") || "-" },
        { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
      ]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
    </>
  );
}

function Results() {
  const { data, loading } = useAsync(() => api.get("/api/learn/results"), []);
  if (loading) return <Loading />;
  return (
    <div className="stack">
      <Card title="시험 결과"><DataTable rows={data.exams} rowKey="attempt_id" columns={[
        { key: "title", label: "시험", render: (r) => <Link to={`/attempts/${r.attempt_id}`}>{r.title}</Link> }, { key: "number", label: "회차", num: true },
        { key: "score", label: "점수", num: true, render: (r) => r.score ?? "-" }, { key: "passed", label: "결과", render: (r) => r.passed == null ? <Status value={r.status} /> : r.passed ? <span className="badge good">✓ 합격</span> : <span className="badge bad">× 미달</span> },
        { key: "submitted_at", label: "제출", render: (r) => dt(r.submitted_at) }]} /></Card>
      <Card title="과제"><DataTable rows={data.assignments} rowKey="submission_id" columns={[
        { key: "title", label: "과제", render: (r) => <Link to={`/assignments/${r.assignment_id}`}>{r.title}</Link> }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
        { key: "score", label: "점수", num: true, render: (r) => r.score ?? "-" }, { key: "late", label: "지각", render: (r) => (r.late ? "지각" : "") },
        { key: "submitted_at", label: "제출", render: (r) => dt(r.submitted_at) }]} /></Card>
      <Card title="종합 성적"><DataTable rows={data.grades} rowKey="curriculum_id" columns={[
        { key: "title", label: "교육과정" }, { key: "video", label: "영상", num: true }, { key: "exam", label: "시험", num: true }, { key: "assignment", label: "과제", num: true },
        { key: "attendance", label: "출석", num: true }, { key: "total", label: "최종", num: true }, { key: "passed", label: "결과", render: (r) => r.passed ? <span className="badge good">✓ 기준 충족</span> : <span className="badge">미달</span> }]} /></Card>
    </div>
  );
}

function Attendance() {
  const { data, loading } = useAsync(() => api.get("/api/learn/attendance"), []);
  if (loading) return <Loading />;
  return (
    <Card title={`출석 기록${data.rate != null ? ` · 출석률 ${pct(data.rate)}` : ""}`}>
      <DataTable rows={data.items} rowKey="day" columns={[{ key: "day", label: "날짜" }, { key: "title", label: "교육", render: (r) => r.title || "-" },
        { key: "kind", label: "구분", render: (r) => (r.kind === "online" ? "온라인" : "오프라인") }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
        { key: "checked_at", label: "확인 시각", render: (r) => dt(r.checked_at) }]} />
    </Card>
  );
}

function CalendarView() {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const { data, loading } = useAsync(() => api.get(`/api/learn/calendar?month=${month}`), [month]);
  const feed = useAsync(() => api.get("/api/learn/calendar-feed-url"), []);
  const [y, m] = month.split("-").map(Number);
  const first = new Date(y, m - 1, 1).getDay();
  const days = new Date(y, m, 0).getDate();
  const shift = (d) => { const dd = new Date(y, m - 1 + d, 1); setMonth(`${dd.getFullYear()}-${String(dd.getMonth() + 1).padStart(2, "0")}`); };
  const today = new Date().toISOString().slice(0, 10);
  return (
    <Card title={`${y}년 ${m}월`} actions={<><button className="btn sm" onClick={() => shift(-1)}>이전 달</button><button className="btn sm" onClick={() => shift(1)}>다음 달</button></>}>
      {loading ? <Loading /> : (
        <div className="calendar">
          {["일", "월", "화", "수", "목", "금", "토"].map((d) => <div key={d} className="h">{d}</div>)}
          {Array.from({ length: first }).map((_, i) => <div key={`e${i}`} />)}
          {Array.from({ length: days }).map((_, i) => {
            const key = `${month}-${String(i + 1).padStart(2, "0")}`;
            const d = data.days[key];
            return (
              <div key={key} className={`d ${key === today ? "today" : ""}`}>
                <div className="n">{i + 1}</div>
                {d?.watch_seconds > 0 && <div>⏱ {minutes(d.watch_seconds)}</div>}
                {d?.completed > 0 && <div>✓ {d.completed}개 완료</div>}
                {d?.events?.map((e, j) => <div key={j} className="small" style={{ color: "var(--bad)" }}>⏰ {e.title}</div>)}
              </div>);
          })}
        </div>)}
      {feed.data && <p className="small muted" style={{ marginTop: 10 }}>Google·Outlook 캘린더에 '주소로 추가'하면 마감 일정이 함께 보입니다:
        <input className="input mono" readOnly value={location.origin + feed.data.url} onFocus={(e) => e.target.select()} aria-label="일정 구독 주소" /></p>}
    </Card>
  );
}

function Plan() {
  const { data, loading, reload } = useAsync(() => api.get("/api/learn/plan"), []);
  const [daily, setDaily] = useState(30);
  const [weekdays, setWeekdays] = useState(false);
  const [useAi, setUseAi] = useState(false);
  const [run, busy] = useAction();
  if (loading) return <Loading />;
  const byDay = {};
  (data.items || []).forEach((i) => { (byDay[i.day] = byDay[i.day] || []).push(i); });
  return (
    <div className="stack">
      <Card title="학습 계획 자동 만들기">
        <div className="row">
          <label className="row">하루 <input className="input" type="number" min={5} max={600} style={{ width: 90 }} value={daily} onChange={(e) => setDaily(Number(e.target.value))} />분</label>
          <label className="check"><input type="checkbox" checked={weekdays} onChange={(e) => setWeekdays(e.target.checked)} />평일만</label>
          <label className="check"><input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />AI 조언 포함</label>
          <button className="btn primary" disabled={busy} onClick={() => run(async () => { await api.post("/api/learn/plan", { daily_minutes: daily, weekdays_only: weekdays, use_ai_note: useAi }); reload(); }, "계획을 만들었습니다.")}>
            {busy ? "만드는 중…" : "남은 학습으로 계획 만들기"}</button>
        </div>
        <p className="small muted">마감이 가까운 교육의 남은 필수 차시부터 날짜에 나눠 담습니다. 만든 뒤 날짜·시간을 고칠 수 있습니다.</p>
      </Card>
      {data.plan && <Card title="계획">
        {data.plan.note && <div className="alert info" style={{ whiteSpace: "pre-wrap" }}>{data.plan.note}</div>}
        <div className="row" style={{ marginBottom: 8 }}>{data.weeks.map((w) => <span key={w.week} className="badge">{w.week}주차 {w.done}/{w.items} · {w.done_minutes}/{w.minutes}분</span>)}</div>
        {Object.entries(byDay).map(([day, items]) => (
          <div key={day} style={{ marginBottom: 10 }}>
            <b>{day}</b>
            {items.map((i) => (
              <div key={i.id} className="row between" style={{ padding: "4px 0" }}>
                <label className="check"><input type="checkbox" checked={i.done} onChange={(e) => run(async () => { await api.patch(`/api/learn/plan/items/${i.id}`, { done: e.target.checked }); reload(); })} />
                  {i.lesson_id ? <Link to={`/learn/${i.lesson_id}`}>{i.title}</Link> : i.title}</label>
                <span className="row"><span className="muted small">{i.minutes}분</span>
                  <input type="date" className="input" style={{ width: 150, height: 30 }} defaultValue={i.day} aria-label="날짜 바꾸기"
                         onChange={(e) => run(async () => { await api.patch(`/api/learn/plan/items/${i.id}`, { day: e.target.value }); reload(); })} /></span>
              </div>))}
          </div>))}
      </Card>}
    </div>
  );
}

function Points() {
  const { data, loading } = useAsync(() => api.get("/api/learn/points"), []);
  if (loading) return <Loading />;
  const reasons = { lesson_complete: "차시 완료", course_complete: "강의 완료", curriculum_complete: "교육과정 완료", attendance: "출석", video_quiz_correct: "영상 퀴즈 정답",
    exam_pass: "시험 합격", assignment_submit: "과제 제출", qna_answer_accepted: "답변 채택", grant: "관리자 지급" };
  return (
    <div className="grid c3">
      <Stat label="레벨" value={`Lv.${data.level}`} sub={data.next_level_at ? `다음 레벨까지 ${data.next_level_at - data.points}P` : "최고 레벨"} />
      <Stat label="포인트" value={`${data.points}P`} />
      <Card title="배지">{data.badges.length ? <div className="row">{data.badges.map((b) => <span key={b.key} className="badge brand" title={b.description}>🏅 {b.name}</span>)}</div> : <Empty title="아직 배지가 없습니다" />}</Card>
      <Card title="최근 적립" className="full" ><ul className="timeline">{data.recent.map((r, i) => <li key={i}><time>+{r.points}P</time><span>{reasons[r.reason] || r.reason} <span className="muted small">{dt(r.at)}</span></span></li>)}</ul></Card>
    </div>
  );
}

function Coach() {
  const [q, setQ] = useState("");
  const [ans, setAns] = useState(null);
  const [run, busy] = useAction();
  return (
    <Card title="AI 학습 상담">
      <p className="small muted">내 진행률·시험 점수 같은 숫자만 AI 에 보냅니다. 이름이나 다른 사람의 기록은 보내지 않습니다.</p>
      <form className="row" onSubmit={(e) => { e.preventDefault(); run(async () => setAns(await api.post("/api/ai/coach", { question: q }))); }}>
        <input className="input" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="예: 마감까지 무엇부터 들어야 할까요?" aria-label="상담 질문" />
        <button className="btn primary" disabled={busy || q.length < 2}>{busy ? "생각 중…" : "물어보기"}</button>
      </form>
      {ans && <div className="alert info" style={{ marginTop: 12, display: "block" }}><p style={{ whiteSpace: "pre-wrap" }}>{ans.answer}</p>
        {ans.suggestions?.length > 0 && <ul>{ans.suggestions.map((s, i) => <li key={i}>{s}</li>)}</ul>}</div>}
    </Card>
  );
}
