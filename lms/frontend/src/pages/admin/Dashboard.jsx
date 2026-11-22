// 관리자: 대시보드·학습 통계·히트맵·조직 비교·보고서·학습 중단/이탈 위험.
import { useState } from "react";
import { Link } from "react-router-dom";
import { BarsChart, Donut, HeatStrip, LinesChart } from "../../components/charts";
import { Card, DataTable, Empty, ErrorBox, Loading, Page, Progress, Stat, Status, useAction, useAsync } from "../../components/ui";
import { api, download, qs } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dt, hms, num, pct, rel } from "../../lib/format";
import { InstructorHome } from "./InstructorHome";

// 강사 기관(연회비)은 '강사 홈', 계약 기관은 기존 학습 통계 대시보드
export function Dashboard() {
  const { tenant } = useAuth();
  return tenant?.billing ? <InstructorHome /> : <StatsDashboard />;
}

function StatsDashboard() {
  const { can, tenant } = useAuth();
  const ov = useAsync(() => (can("analytics.read") ? api.get("/api/admin/analytics/overview") : Promise.resolve(null)), []);
  const tr = useAsync(() => (can("analytics.read") ? api.get("/api/admin/analytics/trends?months=6") : Promise.resolve(null)), []);
  const cs = useAsync(() => (can("analytics.read") ? api.get("/api/admin/analytics/courses") : Promise.resolve(null)), []);
  if (!can("analytics.read")) return <Page title={`${tenant?.name} 관리`}><Card><p>왼쪽 메뉴에서 맡은 일을 고르세요.</p></Card></Page>;
  if (ov.loading) return <Page title="대시보드"><Loading /></Page>;
  if (ov.error) return <Page title="대시보드"><ErrorBox error={ov.error} /></Page>;
  const o = ov.data;
  return (
    <Page title="대시보드" desc="모든 숫자는 실제 수강·시청 기록에서 계산합니다.">
      <div className="grid c4" style={{ marginBottom: 14 }}>
        <Stat label="활성 사용자" value={num(o.users)} sub={`최근 7일 접속 ${num(o.active_users_7d)}`} />
        <Stat label="수강 건수" value={num(o.enrollments)} sub={`완료율 ${pct(o.completion_rate)}`} />
        <Stat label="평균 진행률" value={pct(o.average_progress)} sub={`마감 지난 미완료 ${o.overdue}건`} />
        <Stat label="총 학습 시간" value={`${o.total_watch_hours}시간`} sub={`강의 ${o.courses} · 과정 ${o.curricula}`} />
      </div>
      <div className="grid c3">
        <Card title="수강 상태"><Donut centerLabel="수강" parts={[{ label: "완료", value: o.completed }, { label: "수강 중", value: o.in_progress },
          { label: "미수강", value: o.not_started }, { label: "만료", value: o.expired }]} /></Card>
        <Card title="월별 수강·완료" className="span2" >
          {tr.data ? <LinesChart data={tr.data.monthly} x="month" series={[{ key: "enrolled", label: "수강 시작" }, { key: "completed", label: "완료" }]} /> : <Loading />}
        </Card>
      </div>
      <div className="grid c2" style={{ marginTop: 14 }}>
        <Card title="강의별 수강자 상위" actions={<Link to="/admin/analytics">자세히</Link>}>
          {cs.data ? <BarsChart layout="vertical" height={260} data={cs.data.items.slice(0, 8).map((c) => ({ title: c.title.slice(0, 14), learners: c.learners, completed: c.completed }))}
                                x="title" series={[{ key: "learners", label: "수강자" }, { key: "completed", label: "완료" }]} /> : <Loading />}
        </Card>
        <Card title="최근 학습 활동">
          {o.recent_activity.length ? <ul className="timeline">{o.recent_activity.map((a, i) => <li key={i}><time>{rel(a.at)}</time><span>{a.title}</span></li>)}</ul> : <Empty />}
        </Card>
      </div>
    </Page>
  );
}

export function Analytics() {
  const tr = useAsync(() => api.get("/api/admin/analytics/trends?months=12"), []);
  const cs = useAsync(() => api.get("/api/admin/analytics/courses"), []);
  const [sel, setSel] = useState(null);
  return (
    <Page title="학습 통계">
      <div className="grid c2">
        <Card title="일별 학습 시간(분)">{tr.data ? <LinesChart data={tr.data.daily_minutes} x="day" series={[{ key: "minutes", label: "학습 시간" }]} unit="분" /> : <Loading />}</Card>
        <Card title="시간대별 접속(재생 시작)">{tr.data ? <BarsChart data={tr.data.hour_of_day.map((v, h) => ({ hour: `${h}시`, count: v }))} x="hour" series={[{ key: "count", label: "재생 시작" }]} /> : <Loading />}</Card>
      </div>
      <Card title="강의별 분석" className="mt">
        <DataTable rows={cs.data?.items} rowKey="course_id" onRowClick={(r) => setSel(r.course_id)} columns={[
          { key: "title", label: "강의" }, { key: "learners", label: "수강자", num: true }, { key: "completion_rate", label: "완료율", num: true, render: (r) => pct(r.completion_rate) },
          { key: "average_progress", label: "평균 진행", num: true, render: (r) => pct(r.average_progress) }, { key: "dropout_rate", label: "중도 이탈", num: true, render: (r) => pct(r.dropout_rate) },
          { key: "avg_watch_minutes", label: "평균 시청(분)", num: true }, { key: "avg_days_to_complete", label: "완료까지(일)", num: true },
          { key: "exam_average", label: "시험 평균", num: true }, { key: "rating", label: "만족도", num: true, render: (r) => (r.rating ? `★ ${r.rating}` : "-") }]} />
        <p className="small muted">행을 누르면 차시별 분석과 영상 히트맵을 봅니다. 이탈률 = 시작했지만 완료하지 않은 비율.</p>
      </Card>
      {sel && <CourseAnalytics id={sel} />}
    </Page>
  );
}

function CourseAnalytics({ id }) {
  const { data, loading } = useAsync(() => api.get(`/api/admin/analytics/courses/${id}`), [id]);
  const [vid, setVid] = useState(null);
  if (loading) return <Loading />;
  return (
    <Card title={`${data.title} · 차시별`}>
      <DataTable rows={data.lessons} rowKey="lesson_id" columns={[{ key: "title", label: "차시" }, { key: "viewers", label: "시청자", num: true },
        { key: "completed", label: "완료", num: true }, { key: "avg_ratio", label: "평균 시청 구간", num: true, render: (r) => pct(r.avg_ratio) },
        { key: "avg_watch_minutes", label: "평균 재생(분)", num: true }, { key: "flagged", label: "의심", num: true },
        { key: "hm", label: "", render: (r) => r.video_id && <button className="btn sm" onClick={() => setVid(r.video_id)}>히트맵</button> }]} />
      {vid && <VideoHeatmap videoId={vid} />}
    </Card>
  );
}

export function VideoHeatmap({ videoId }) {
  const { data, loading, error } = useAsync(() => api.get(`/api/admin/analytics/videos/${videoId}/heatmap?bins=80`), [videoId]);
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const h = data.highlights;
  return (
    <div className="stack" style={{ marginTop: 14 }}>
      <p className="small muted">시청자 {data.viewers}명 · 한 칸 {data.bin_seconds}초. {data.note}</p>
      <HeatStrip bins={data.bins} metric="plays" label="많이 재생된 구간" fmt={hms} />
      <HeatStrip bins={data.bins} metric="replays" label="반복 재생" fmt={hms} />
      <HeatStrip bins={data.bins} metric="seeks_from" label="탐색(건너뛰기) 출발" fmt={hms} />
      <HeatStrip bins={data.bins} metric="exits" label="시청 중단(이탈)" fmt={hms} />
      <HeatStrip bins={data.bins} metric="retention" label="남아 있는 시청자 비율" fmt={hms} />
      <dl className="kv"><dt>가장 많이 재생</dt><dd>{h.most_played.map(hms).join(", ") || "-"}</dd><dt>반복 재생</dt><dd>{h.most_replayed.map(hms).join(", ") || "-"}</dd>
        <dt>이탈 많은 곳</dt><dd>{h.most_exits.map(hms).join(", ") || "-"}</dd><dt>시청자 급감</dt><dd>{h.biggest_dropoff.map(hms).join(", ") || "-"}</dd></dl>
    </div>
  );
}

export function Organizations() {
  const curs = useAsync(() => api.get("/api/admin/curricula?size=100"), []);
  const [cur, setCur] = useState("");
  const { data, loading } = useAsync(() => api.get(`/api/admin/analytics/organizations${qs({ curriculum_id: cur })}`), [cur]);
  return (
    <Page title="조직별 비교" desc="부서 단위 집계입니다. 개인 정보는 나오지 않습니다.">
      <div className="toolbar"><select className="input" value={cur} onChange={(e) => setCur(e.target.value)} aria-label="교육과정">
        <option value="">모든 교육</option>{(curs.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select></div>
      {loading ? <Loading /> : <>
        <Card title="부서별 완료율·평균 진행률(%)"><BarsChart data={data.items.map((d) => ({ dept: d.department, done: Math.round(d.completion_rate * 100), prog: Math.round(d.average_progress * 100) }))}
                                         x="dept" series={[{ key: "done", label: "완료율" }, { key: "prog", label: "평균 진행률" }]} unit="%" /></Card>
        <Card><DataTable rows={data.items} rowKey="department" columns={[{ key: "department", label: "부서" }, { key: "users", label: "인원", num: true },
          { key: "enrollments", label: "수강", num: true }, { key: "completion_rate", label: "완료율", num: true, render: (r) => pct(r.completion_rate) },
          { key: "not_started", label: "미수강", num: true }, { key: "watch_hours", label: "학습 시간", num: true }, { key: "exam_average", label: "시험 평균", num: true },
          { key: "pass_rate", label: "합격률", num: true, render: (r) => pct(r.pass_rate) }, { key: "attendance_rate", label: "출석률", num: true, render: (r) => pct(r.attendance_rate) }]} />
          <p className="small muted">{data.note}</p></Card></>}
    </Page>
  );
}

const COLS = { name: "이름", login_id: "아이디", department: "부서", title: "교육", status: "수강 상태", progress: "진행률", watch_minutes: "누적 시청",
  due_at: "마감", started_at: "시작", completed_at: "완료", last_activity_at: "최근 학습", exam_best: "시험 최고점", assignment_avg: "과제 평균" };

export function Reports() {
  const [cols, setCols] = useState(Object.keys(COLS));
  const [f, setF] = useState({ curriculum_id: "", status: "", department_id: "" });
  const curs = useAsync(() => api.get("/api/admin/curricula?size=100"), []);
  const depts = useAsync(() => api.get("/api/admin/departments"), []);
  const [user, setUser] = useState("");
  const users = useAsync(() => (user.length > 0 ? api.get(`/api/admin/users${qs({ q: user, size: 10 })}`) : Promise.resolve({ items: [] })), [user]);
  const [run, busy] = useAction();
  const go = (fmt) => run(() => download(`/api/admin/analytics/report${qs({ fmt, columns: cols.join(","), ...f })}`, `report.${fmt}`), "내려받았습니다.");
  return (
    <Page title="보고서">
      <Card title="수강 현황 보고서">
        <div className="row" style={{ marginBottom: 10 }}>
          <select className="input" style={{ width: "auto" }} value={f.curriculum_id} onChange={(e) => setF({ ...f, curriculum_id: e.target.value })} aria-label="교육과정">
            <option value="">모든 교육과정</option>{(curs.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select>
          <select className="input" style={{ width: "auto" }} value={f.department_id} onChange={(e) => setF({ ...f, department_id: e.target.value })} aria-label="부서">
            <option value="">모든 부서</option>{(depts.data?.items || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          <select className="input" style={{ width: "auto" }} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label="상태">
            <option value="">모든 상태</option>{["not_started", "in_progress", "completed", "expired"].map((s) => <option key={s} value={s}>{s}</option>)}</select>
        </div>
        <fieldset style={{ border: 0, padding: 0 }}><legend className="small muted">보고서에 넣을 항목</legend>
          <div className="row">{Object.entries(COLS).map(([k, l]) => <label key={k} className="check"><input type="checkbox" checked={cols.includes(k)}
            onChange={(e) => setCols(e.target.checked ? [...cols, k] : cols.filter((c) => c !== k))} />{l}</label>)}</div></fieldset>
        <div className="row" style={{ marginTop: 12 }}>{["xlsx", "csv", "pdf"].map((x) => <button key={x} className="btn" disabled={busy || !cols.length} onClick={() => go(x)}>{x.toUpperCase()} 내려받기</button>)}</div>
      </Card>
      <Card title="교육 이수 기록 보고서(개인)">
        <p className="small muted">사용자별 시청 구간·누적 시간·시험·과제·출석·최종 진행률을 담은 학습 기록 통계입니다. 수료증이나 인증서가 아닙니다.</p>
        <input className="input" style={{ maxWidth: 300 }} placeholder="이름·아이디 검색" value={user} onChange={(e) => setUser(e.target.value)} aria-label="사용자 검색" />
        <div className="stack" style={{ marginTop: 8 }}>{(users.data?.items || []).map((u) => (
          <div key={u.id} className="row between"><span>{u.name} <span className="muted small">{u.login_id} · {u.department || "-"}</span></span>
            <span className="row">{["pdf", "xlsx", "csv"].map((x) => <button key={x} className="btn sm" onClick={() => run(() => download(`/api/admin/analytics/evidence/${u.id}?fmt=${x}`, `기록_${u.name}.${x}`))}>{x.toUpperCase()}</button>)}</span></div>))}</div>
      </Card>
      <AiReport />
    </Page>
  );
}

function AiReport() {
  const [rep, setRep] = useState(null);
  const [run, busy] = useAction();
  return (
    <Card title="AI 학습 현황 보고" actions={<button className="btn" disabled={busy} onClick={() => run(async () => setRep(await api.post("/api/admin/analytics/ai-report")))}>{busy ? "작성 중…" : "보고서 만들기"}</button>}>
      <p className="small muted">부서·강의 단위 집계 숫자만 AI 에 보냅니다(이름·아이디 제외). 표본이 적은 항목은 '판단 보류'로 표시합니다.</p>
      {rep && <div className="stack">
        <p style={{ whiteSpace: "pre-wrap" }}>{rep.report.overview}</p>
        {[["dropoff_points", "주요 이탈 구간"], ["department_notes", "부서별"], ["improvements", "개선 제안"], ["caveats", "주의(판단 보류)"]].map(([k, l]) =>
          rep.report[k]?.length > 0 && <div key={k}><b>{l}</b><ul>{rep.report[k].map((x, i) => <li key={i}>{x}</li>)}</ul></div>)}
      </div>}
    </Card>
  );
}

export function Risk() {
  const [min, setMin] = useState(0.4);
  const { data, loading } = useAsync(() => api.get(`/api/admin/analytics/risk?min_score=${min}`), [min]);
  const [days, setDays] = useState(7);
  const inactive = useAsync(() => api.get(`/api/admin/enrollments${qs({ inactive_days: days, size: 50 })}`), [days]);
  return (
    <Page title="학습 중단·이탈 위험">
      <Card title="장기 미학습" actions={<select className="input" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="기준">
        {[3, 7, 14, 30].map((d) => <option key={d} value={d}>{d}일 이상 학습 없음</option>)}</select>}>
        <DataTable rows={inactive.data?.items} columns={[{ key: "user", label: "이름", render: (r) => <Link to={`/admin/users/${r.user.id}`}>{r.user.name}</Link> },
          { key: "dept", label: "부서", render: (r) => r.user.department || "-" }, { key: "title", label: "교육" }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
          { key: "progress", label: "진행", render: (r) => <Progress value={r.progress} /> }, { key: "last", label: "최근 학습", render: (r) => rel(r.last_activity_at) },
          { key: "due", label: "마감", render: (r) => dt(r.due_at, false) }]} empty="해당하는 사용자가 없습니다" />
        <p className="small muted">알림 → 자동 알림에서 'n일 미접속 독려' 규칙을 켜면 자동으로 안내합니다.</p>
      </Card>
      <Card title="이탈 위험(추정)" actions={<label className="row small">기준 점수<input type="range" min={0} max={1} step={0.1} value={min} onChange={(e) => setMin(Number(e.target.value))} />{min}</label>}>
        {loading ? <Loading /> : <>
          <div className="alert info">{data.basis.method} 신뢰도: <b>{data.basis.confidence === "low" ? "낮음(참고용)" : "보통"}</b> · 마감 지난 수강 {data.basis.closed_enrollments}건의 실제 완료율 {pct(data.basis.historical_completion_rate)}</div>
          <DataTable rows={data.items} rowKey="enrollment_id" columns={[{ key: "user", label: "이름", render: (r) => <Link to={`/admin/users/${r.user.id}`}>{r.user.name}</Link> },
            { key: "dept", label: "부서", render: (r) => r.user.department || "-" }, { key: "title", label: "교육" }, { key: "progress", label: "진행", render: (r) => pct(r.progress) },
            { key: "score", label: "위험", num: true, render: (r) => <span className={`badge ${r.score >= 0.7 ? "bad" : "warn"}`}>{r.score >= 0.7 ? "높음" : "주의"} {r.score}</span> },
            { key: "reasons", label: "근거", render: (r) => <span className="small">{r.reasons.join(" · ")}</span> }]} empty="기준 이상인 수강이 없습니다" /></>}
      </Card>
    </Page>
  );
}
