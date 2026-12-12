// 관리자: 문제은행(AI 출제 포함)·시험·채점·과제 평가·종합 성적·출석(온라인 판정·QR).
import QRCode from "qrcode";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { BarsChart } from "../../components/charts";
import { Card, cleanQuestion, DataTable, Empty, ErrorBox, FormFields, FormModal, Loading, Modal, Page, Pager, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download, qs } from "../../lib/api";
import { dt, pct, QTYPES, rel } from "../../lib/format";

function useCourses() { return useAsync(() => api.get("/api/admin/courses?size=200"), []); }
const courseOpts = (c) => (c.data?.items || []).map((x) => [x.id, x.title]);

const Q_FIELDS = (courses) => [
  { name: "course_id", label: "강의", type: "select", number: true, options: courseOpts(courses) },
  { name: "qtype", label: "유형", type: "select", placeholder: false, options: Object.entries(QTYPES) },
  { name: "body", label: "문제", type: "textarea", required: true, full: true },
  { name: "answer", label: "보기·정답", type: "answer", full: true, show: (v) => !["essay", "subjective"].includes(v.qtype) },
  { name: "rubric", label: "채점 기준(서술형·주관식)", type: "textarea", full: true, show: (v) => ["essay", "subjective"].includes(v.qtype) },
  { name: "explanation", label: "해설", type: "textarea", full: true }, { name: "points", label: "배점", type: "number" },
  { name: "difficulty", label: "난이도", type: "select", placeholder: false, options: [["easy", "쉬움"], ["medium", "보통"], ["hard", "어려움"]] },
  { name: "category", label: "분류(취약 영역 추천에 씀)" },
  { name: "status", label: "상태", type: "select", placeholder: false, options: [["approved", "승인(출제 가능)"], ["draft", "초안"], ["archived", "보관"]] },
];

export function Questions() {
  const courses = useCourses();
  const list = usePagedList((f) => api.get(`/api/admin/questions${qs({ ...f, size: 30 })}`), { q: "", course_id: "", qtype: "", status: "", source: "", category: "" });
  const [form, setForm] = useState(null);
  const [gen, setGen] = useState(false);
  const [run] = useAction();
  const f = list.filters;
  const set = (k) => (e) => list.setFilters({ ...f, [k]: e.target.value });
  return (
    <Page title="문제은행" actions={<><button className="btn" onClick={() => setGen(true)}>AI 로 문제 만들기</button>
      <button className="btn primary" onClick={() => setForm({ qtype: "single", points: 1, difficulty: "medium", status: "approved", options: [], answer: [] })}>문제 등록</button></>}>
      <div className="toolbar">
        <input className="input grow" placeholder="문제 내용 검색" value={f.q} onChange={set("q")} aria-label="검색" />
        <select className="input" value={f.course_id} onChange={set("course_id")} aria-label="강의"><option value="">모든 강의</option>{courseOpts(courses).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="input" value={f.qtype} onChange={set("qtype")} aria-label="유형"><option value="">모든 유형</option>{Object.entries(QTYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select className="input" value={f.status} onChange={set("status")} aria-label="상태"><option value="">모든 상태</option><option value="draft">초안(검토 필요)</option><option value="approved">승인</option><option value="archived">보관</option></select>
        <select className="input" value={f.source} onChange={set("source")} aria-label="출처"><option value="">모든 출처</option><option value="ai">AI 생성</option><option value="manual">직접</option></select>
        <select className="input" value={f.category} onChange={set("category")} aria-label="분류"><option value="">모든 분류</option>{(list.data?.categories || []).map((c) => <option key={c} value={c}>{c}</option>)}</select>
      </div>
      <DataTable rows={list.data?.items} columns={[{ key: "body", label: "문제", render: (q) => <span>{q.source === "ai" && <span className="badge info">AI</span>} {q.body.slice(0, 80)}</span> },
        { key: "qtype", label: "유형", render: (q) => QTYPES[q.qtype] }, { key: "category", label: "분류", render: (q) => q.category || "-" }, { key: "points", label: "배점", num: true },
        { key: "status", label: "상태", render: (q) => <Status value={q.status} /> },
        { key: "act", label: "", render: (q) => <span className="row">{q.status === "draft" && <button className="btn sm primary" onClick={() => run(async () => { await api.patch(`/api/admin/questions/${q.id}`, { status: "approved" }); list.reload(); }, "승인했습니다.")}>승인</button>}
          <button className="btn sm" onClick={() => setForm(q)}>수정</button>
          <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/questions/${q.id}/clone`); list.reload(); }, "복제했습니다.")}>복제</button>
          <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/questions/${q.id}`); list.reload(); })}>삭제</button></span> }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {form && <FormModal title={form.id ? "문제 수정" : "문제 등록"} wide initial={form} fields={Q_FIELDS(courses)} onClose={() => setForm(null)}
        onSubmit={async (v) => { const keys = [...Q_FIELDS([]).map((x) => x.name), "options"]; const body = cleanQuestion(Object.fromEntries(keys.map((k) => [k, v[k]])));
          if (form.id) await api.patch(`/api/admin/questions/${form.id}`, body); else await api.post("/api/admin/questions", body); list.reload(); }} />}
      {gen && <GenerateModal courses={courses} onClose={() => { setGen(false); list.reload(); }} />}
    </Page>
  );
}

function GenerateModal({ courses, onClose }) {
  const [v, setV] = useState({ count: 5, types: ["single", "ox"], difficulty: "medium" });
  const [res, setRes] = useState(null);
  const [run, busy] = useAction();
  const go = () => run(async () => setRes(await api.post("/api/admin/questions/generate", v)));
  return (
    <Modal title="AI 문제 만들기" onClose={onClose} footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn primary" disabled={busy || !v.course_id} onClick={go}>{busy ? "만드는 중…" : "만들기"}</button></>}>
      <FormFields value={v} onChange={setV} fields={[{ name: "course_id", label: "강의(자막·자료를 근거로 만듭니다)", type: "select", number: true, required: true, options: courseOpts(courses) },
        { name: "topic", label: "주제(선택)" }, { name: "count", label: "문제 수", type: "number", min: 1, max: 20 },
        { name: "difficulty", label: "난이도", type: "select", placeholder: false, options: [["easy", "쉬움"], ["medium", "보통"], ["hard", "어려움"]] },
        { name: "types", label: "유형", type: "list", full: true, choices: ["single", "multi", "ox", "short"].map((k) => [k, QTYPES[k]]) }]} />
      {res && <div className="alert info" style={{ display: "block" }}>초안 {res.created.length}개를 문제은행에 넣었습니다. 검토 후 '승인'해야 시험에 쓸 수 있습니다.
        {res.skipped.length > 0 && <ul>{res.skipped.map((x, i) => <li key={i} className="small">제외: {x.reason} — {x.body.slice(0, 40)}</li>)}</ul>}</div>}
    </Modal>
  );
}

export function Exams({ courseId }) {
  const courses = useCourses();
  const nav = useNavigate();
  const [cid, setCid] = useState(courseId ? String(courseId) : "");
  const { data, loading } = useAsync(() => api.get(`/api/admin/exams${qs({ course_id: cid })}`), [cid]);
  const [form, setForm] = useState(false);
  return (
    <Page title="시험" actions={<button className="btn primary" onClick={() => setForm(true)}>시험 만들기</button>}>
      {!courseId && <div className="toolbar"><select className="input" value={cid} onChange={(e) => setCid(e.target.value)} aria-label="강의"><option value="">모든 강의</option>{courseOpts(courses).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>}
      {loading ? <Loading /> : <DataTable rows={data.items} empty="시험이 없습니다" onRowClick={(r) => nav(`/admin/exams/${r.id}`)} columns={[{ key: "title", label: "시험" }, { key: "status", label: "상태", render: (e) => <Status value={e.status} /> },
        { key: "question_count", label: "문항", num: true }, { key: "time", label: "제한", render: (e) => (e.time_limit_minutes ? `${e.time_limit_minutes}분` : "-") },
        { key: "period", label: "기간", render: (e) => `${dt(e.open_at)} ~ ${dt(e.close_at)}` }, { key: "max_attempts", label: "응시 횟수", num: true }, { key: "pass_score", label: "합격", num: true }]} />}
      {form && <FormModal title="시험 만들기" wide onClose={() => setForm(false)} initial={{ max_attempts: 1, pass_score: 60, show_answers: true, course_id: courseId ? Number(courseId) : undefined }} onSubmit={async (v) => { const e = await api.post("/api/admin/exams", v); nav(`/admin/exams/${e.id}`); }}
        fields={EXAM_FIELDS(courses)} />}
    </Page>
  );
}

const EXAM_FIELDS = (courses) => [{ name: "course_id", label: "강의", type: "select", number: true, required: true, options: courseOpts(courses) },
  { name: "title", label: "시험명", required: true }, { name: "description", label: "안내", type: "textarea", full: true },
  { name: "time_limit_minutes", label: "제한 시간(분)", type: "number" }, { name: "max_attempts", label: "응시 가능 횟수", type: "number", min: 1 },
  { name: "open_at", label: "응시 시작", type: "datetime" }, { name: "close_at", label: "응시 종료(자동 종료)", type: "datetime" },
  { name: "pass_score", label: "합격 점수(100점 환산)", type: "number" }, { name: "random_count", label: "무작위 출제 문항 수(비우면 전체)", type: "number" },
  { name: "shuffle_questions", label: "문제 순서 섞기", type: "checkbox" }, { name: "shuffle_options", label: "보기 순서 섞기", type: "checkbox" },
  { name: "show_answers", label: "제출 후 정답·해설 공개", type: "checkbox" }];

export function ExamEditor() {
  const { id } = useParams();
  const courses = useCourses();
  const { data: e, loading, error, reload } = useAsync(() => api.get(`/api/admin/exams/${id}`), [id]);
  const stats = useAsync(() => api.get(`/api/admin/exams/${id}/stats`), [id]);
  const attempts = usePagedList((f) => api.get(`/api/admin/exams/${id}/attempts${qs({ ...f, size: 50 })}`), { needs_review: "" }, [id]);
  const [tab, setTab] = useState("questions");
  const [edit, setEdit] = useState(false);
  const [pick, setPick] = useState(false);
  const [run] = useAction();
  const nav = useNavigate();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  return (
    <Page title={e.title} desc={<><Status value={e.status} /> {e.question_count}문항 · {e.total_points}점</>} actions={<>
      <button className="btn" onClick={() => setEdit(true)}>설정</button>
      {e.status !== "published" ? <button className="btn primary" onClick={() => run(async () => { await api.patch(`/api/admin/exams/${id}`, { status: "published" }); reload(); }, "공개하고 수강생에게 시험 안내를 보냈습니다.")}>공개</button>
        : <button className="btn" onClick={() => run(async () => { await api.patch(`/api/admin/exams/${id}`, { status: "closed" }); reload(); }, "종료했습니다.")}>종료</button>}</>}>
      <Tabs value={tab} onChange={setTab} tabs={[["questions", "문제"], ["attempts", `응시·채점${stats.data?.pending_review ? ` (${stats.data.pending_review})` : ""}`], ["stats", "통계"]]} />
      {tab === "questions" && <Card actions={<button className="btn sm primary" onClick={() => setPick(true)}>문제은행에서 추가</button>}>
        <DataTable rows={e.questions} columns={[{ key: "sort", label: "#", num: true }, { key: "body", label: "문제", render: (q) => q.question.body.slice(0, 90) },
          { key: "type", label: "유형", render: (q) => QTYPES[q.question.qtype] }, { key: "points", label: "배점", num: true, render: (q) => q.points ?? q.question.points },
          { key: "status", label: "상태", render: (q) => <Status value={q.question.status} /> },
          { key: "x", label: "", render: (q) => <button className="btn sm" onClick={() => run(async () => { await api.del(`/api/admin/exams/${id}/questions/${q.id}`); reload(); })}>빼기</button> }]} empty="문제를 추가하세요" /></Card>}
      {tab === "attempts" && <Card actions={<label className="check small"><input type="checkbox" checked={attempts.filters.needs_review === "true"} onChange={(ev) => attempts.setFilters({ needs_review: ev.target.checked ? "true" : "" })} />채점 대기만</label>}>
        <DataTable rows={attempts.data?.items} onRowClick={(a) => nav(`/admin/attempts/${a.id}`)} columns={[{ key: "user", label: "응시자", render: (a) => `${a.user.name} (${a.user.login_id})` },
          { key: "number", label: "회차", num: true }, { key: "status", label: "상태", render: (a) => (a.needs_review && a.status === "submitted" ? <span className="badge warn">채점 필요</span> : <Status value={a.status} />) },
          { key: "score", label: "점수", num: true }, { key: "passed", label: "결과", render: (a) => (a.passed == null ? "-" : a.passed ? "합격" : "미달") },
          { key: "integrity", label: "의심 기록", render: (a) => Object.entries(a.integrity).map(([k, n]) => <span key={k} className="badge warn" style={{ marginRight: 3 }}>{k} {n}</span>) },
          { key: "submitted_at", label: "제출", render: (a) => dt(a.submitted_at) }]} />
        <p className="small muted">의심 기록(화면 이탈·빠른 제출·동시 접속)은 검토용입니다. 이것만으로 부정행위를 판정하지 않습니다.</p></Card>}
      {tab === "stats" && (stats.loading ? <Loading /> : <ExamStats s={stats.data} />)}
      {edit && <FormModal title="시험 설정" wide initial={e} fields={EXAM_FIELDS(courses)} onClose={() => setEdit(false)}
        onSubmit={async (v) => { const keys = EXAM_FIELDS([]).map((x) => x.name).filter((k) => k !== "course_id"); await api.patch(`/api/admin/exams/${id}`, Object.fromEntries(keys.map((k) => [k, v[k]]))); reload(); }} />}
      {pick && <PickQuestions exam={e} onClose={() => { setPick(false); reload(); }} />}
    </Page>
  );
}

function ExamStats({ s }) {
  return (
    <div className="stack">
      <div className="grid c4">{[["응시", s.attempts], ["평균", s.average ?? "-"], ["최고 / 최저", `${s.max ?? "-"} / ${s.min ?? "-"}`], ["합격률", pct(s.pass_rate)]].map(([l, v]) =>
        <div key={l} className="card stat"><span className="label">{l}</span><span className="value">{v}</span></div>)}</div>
      <Card title="문제별 정답률(%)"><BarsChart data={s.questions.map((q, i) => ({ q: `${i + 1}번`, right: q.correct_rate == null ? 0 : Math.round(q.correct_rate * 100) }))} x="q" series={[{ key: "right", label: "정답률" }]} unit="%" /></Card>
      <Card><DataTable rows={s.questions} rowKey="exam_question_id" columns={[{ key: "body", label: "문제" }, { key: "category", label: "분류" }, { key: "answered", label: "응답", num: true },
        { key: "correct_rate", label: "정답률", num: true, render: (q) => pct(q.correct_rate) }, { key: "wrong_rate", label: "오답률", num: true, render: (q) => pct(q.wrong_rate) },
        { key: "opts", label: "보기 선택", render: (q) => Object.entries(q.option_counts).map(([k, n]) => `${Number(k) + 1}번 ${n}`).join(" · ") }]} /></Card>
    </div>
  );
}

function PickQuestions({ exam, onClose }) {
  const list = usePagedList((f) => api.get(`/api/admin/questions${qs({ ...f, course_id: exam.course_id, size: 50 })}`), { q: "" });
  const [sel, setSel] = useState([]);
  const [run, busy] = useAction();
  const have = new Set(exam.questions.map((q) => q.question_id));
  return (
    <Modal title="문제 추가" wide onClose={onClose} footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn primary" disabled={!sel.length || busy} onClick={() => run(async () => { await api.post(`/api/admin/exams/${exam.id}/questions`, { question_ids: sel }); onClose(); })}>{sel.length}개 추가</button></>}>
      <input className="input" placeholder="검색" value={list.filters.q} onChange={(e) => list.setFilters({ q: e.target.value })} aria-label="검색" />
      <div className="stack" style={{ marginTop: 10 }}>{(list.data?.items || []).filter((q) => !have.has(q.id)).map((q) => (
        <label key={q.id} className="check"><input type="checkbox" checked={sel.includes(q.id)} onChange={(e) => setSel(e.target.checked ? [...sel, q.id] : sel.filter((x) => x !== q.id))} />
          <span>{q.status !== "approved" && <span className="badge warn">{q.status}</span>} [{QTYPES[q.qtype]}] {q.body.slice(0, 100)}</span></label>))}</div>
    </Modal>
  );
}

export function AttemptGrading() {
  const { id } = useParams();
  const { data: a, loading, error, reload } = useAsync(() => api.get(`/api/admin/attempts/${id}`), [id]);
  const [run] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  return (
    <Page title={`${a.title} · ${a.user.name}`} desc={<>{a.number}회차 · <Status value={a.status} /> {a.score != null && `· ${a.score}점`}</>}>
      {a.integrity_events.length > 0 && <Card title="의심 기록(검토용)"><ul className="timeline">{a.integrity_events.map((e, i) => <li key={i}><time>{dt(e.at).slice(11)}</time><span>{e.kind} {e.detail}</span></li>)}</ul></Card>}
      <div className="stack">{a.items.map((it) => (
        <Card key={it.exam_question_id} title={`${it.no}. ${QTYPES[it.qtype]} · ${it.points}점`}>
          <p style={{ whiteSpace: "pre-wrap" }}>{it.body}</p>
          <div className="alert" style={{ display: "block" }}><b>응답:</b> {it.options.length ? it.response.map((r) => it.options.find((o) => String(o.index) === String(r))?.text || r).join(", ") : <span style={{ whiteSpace: "pre-wrap" }}>{it.response.join(" ") || "(무응답)"}</span>}</div>
          {["essay", "subjective"].includes(it.qtype) ? <EssayGrade it={it} reload={reload} run={run} />
            : <p>{it.correct ? "✓ 정답" : "× 오답"} · 자동 채점 {it.auto_score ?? 0}점</p>}
        </Card>))}</div>
    </Page>
  );
}

function EssayGrade({ it, reload, run }) {
  const [score, setScore] = useState(it.score ?? "");
  const [fb, setFb] = useState(it.feedback || "");
  return (
    <div className="stack">
      {it.ai_score != null && <div className="alert info" style={{ display: "block", whiteSpace: "pre-wrap" }}><b>AI 채점 제안 {it.ai_score}점</b> (최종 점수가 아닙니다){"\n"}{it.ai_rationale}
        <div><button className="btn sm" onClick={() => setScore(it.ai_score)}>제안 점수 가져오기</button></div></div>}
      <div className="row">
        <button className="btn" onClick={() => run(async () => { await api.post(`/api/admin/answers/${it.answer_id}/ai-grade`); reload(); }, "AI 채점 제안을 받았습니다.")} disabled={!it.answer_id}>AI 채점 제안</button>
        <input className="input" type="number" style={{ width: 100 }} min={0} max={it.points} value={score} onChange={(e) => setScore(e.target.value)} aria-label="점수" />
        <input className="input" style={{ flex: 1 }} placeholder="채점 의견(학습자에게 보임)" value={fb} onChange={(e) => setFb(e.target.value)} aria-label="채점 의견" />
        <button className="btn primary" disabled={score === "" || !it.answer_id} onClick={() => run(async () => { await api.post(`/api/admin/answers/${it.answer_id}/grade`, { score: Number(score), feedback: fb, reason: it.ai_score != null ? `AI 제안 ${it.ai_score} 검토` : "직접 채점" }); reload(); }, "점수를 확정했습니다.")}>점수 확정</button>
      </div>
      {it.graded_by && <span className="small muted">확정됨: {it.score}점</span>}
    </div>
  );
}

// ── 과제 ────────────────────────────────────────────────────
const A_FIELDS = (courses) => [{ name: "course_id", label: "강의", type: "select", number: true, required: true, options: courseOpts(courses) },
  { name: "title", label: "과제명", required: true }, { name: "description", label: "안내", type: "textarea", full: true },
  { name: "open_at", label: "제출 시작", type: "datetime" }, { name: "due_at", label: "마감", type: "datetime" }, { name: "late_until", label: "지각 제출 허용 끝", type: "datetime" },
  { name: "max_score", label: "만점", type: "number" }, { name: "allowed_ext", label: "허용 확장자(비우면 기본 문서·이미지)", type: "list", placeholder: "예: pdf", addLabel: "확장자 추가" },
  { name: "max_files", label: "최대 파일 수", type: "number" }, { name: "max_file_mb", label: "파일당 최대(MB)", type: "number" },
  { name: "rubric", label: "평가 기준(AI 피드백에도 씀)", type: "textarea", full: true },
  { name: "allow_text", label: "글 제출 허용", type: "checkbox" }, { name: "allow_files", label: "파일 제출 허용", type: "checkbox" }, { name: "allow_withdraw", label: "마감 전 제출 취소 허용", type: "checkbox" }];

export function Assignments({ courseId }) {
  const courses = useCourses();
  const nav = useNavigate();
  const { data, loading, reload } = useAsync(() => api.get(`/api/admin/assignments${qs({ course_id: courseId || "" })}`), [courseId]);
  const [form, setForm] = useState(null);
  const [run] = useAction();
  return (
    <Page title="과제" actions={<button className="btn primary" onClick={() => setForm({ allow_text: true, allow_files: true, allow_withdraw: true, max_files: 3, max_file_mb: 20, max_score: 100, allowed_ext: [], course_id: courseId ? Number(courseId) : undefined })}>과제 만들기</button>}>
      {loading ? <Loading /> : <DataTable rows={data.items} empty="과제가 없습니다" columns={[{ key: "title", label: "과제", render: (a) => <Link to={`/admin/assignments/${a.id}`}>{a.title}</Link> },
        { key: "status", label: "상태", render: (a) => <Status value={a.status} /> }, { key: "due_at", label: "마감", render: (a) => dt(a.due_at) },
        { key: "submitted", label: "제출", num: true }, { key: "graded", label: "평가 완료", num: true },
        { key: "act", label: "", render: (a) => <span className="row"><button className="btn sm" onClick={() => setForm(a)}>수정</button>
          {a.status !== "published" && <button className="btn sm primary" onClick={() => run(async () => { await api.patch(`/api/admin/assignments/${a.id}`, { status: "published" }); reload(); }, "공개했습니다.")}>공개</button>}</span> }]} />}
      {form && <FormModal title={form.id ? "과제 수정" : "과제 만들기"} wide initial={form} fields={A_FIELDS(courses)} onClose={() => setForm(null)}
        onSubmit={async (v) => { const keys = A_FIELDS([]).map((x) => x.name); const body = Object.fromEntries(keys.map((k) => [k, v[k]])); body.allowed_ext = body.allowed_ext || [];
          if (form.id) { delete body.course_id; await api.patch(`/api/admin/assignments/${form.id}`, body); } else await api.post("/api/admin/assignments", body); reload(); }} />}
    </Page>
  );
}

export function AssignmentReview() {
  const { id } = useParams();
  const { data, loading, error, reload } = useAsync(() => api.get(`/api/admin/assignments/${id}/submissions`), [id]);
  const stats = useAsync(() => api.get(`/api/admin/assignments/${id}/stats`), [id]);
  const [sel, setSel] = useState(null);
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const s = stats.data;
  return (
    <Page title="과제 평가">
      {s && <div className="grid c4" style={{ marginBottom: 14 }}>{[["수강자", s.enrolled], ["제출", `${s.submitted} (${pct(s.submission_rate)})`], ["미제출", s.missing], ["평균", s.average ?? "-"]].map(([l, v]) =>
        <div key={l} className="card stat"><span className="label">{l}</span><span className="value">{v}</span></div>)}</div>}
      <div className="grid c2">
        <Card title="제출물"><DataTable rows={data.items} onRowClick={setSel} columns={[{ key: "user", label: "이름", render: (r) => r.user.name }, { key: "dept", label: "부서", render: (r) => r.user.department || "-" },
          { key: "status", label: "상태", render: (r) => <Status value={r.status} /> }, { key: "late", label: "지각", render: (r) => (r.late ? <span className="badge warn">지각</span> : "") },
          { key: "score", label: "점수", num: true }, { key: "submitted_at", label: "제출", render: (r) => rel(r.submitted_at) }]} empty="제출물이 없습니다" /></Card>
        <Card title={`미제출 ${data.missing.length}명`}><DataTable rows={data.missing} columns={[{ key: "name", label: "이름" }, { key: "login_id", label: "아이디" }, { key: "department", label: "부서" }]} empty="모두 제출했습니다" /></Card>
      </div>
      {sel && <ReviewModal sub={sel} onClose={() => { setSel(null); reload(); stats.reload(); }} />}
    </Page>
  );
}

function ReviewModal({ sub, onClose }) {
  const [score, setScore] = useState(sub.score ?? "");
  const [fb, setFb] = useState(sub.feedback || "");
  const [ai, setAi] = useState(sub.ai_feedback || "");
  const [run, busy] = useAction();
  return (
    <Modal title={`${sub.user.name} · ${sub.version}판`} wide onClose={onClose} footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn" disabled={busy} onClick={() => run(async () => { await api.post(`/api/admin/submissions/${sub.id}/review`, { action: "resubmit", feedback: fb }); onClose(); }, "재제출을 요청했습니다.")}>재제출 요청</button>
      <button className="btn primary" disabled={busy || score === ""} onClick={() => run(async () => {
        if (ai && ai !== sub.ai_feedback) await api.put(`/api/admin/submissions/${sub.id}/ai-feedback`, { text: ai, status: "released" });
        await api.post(`/api/admin/submissions/${sub.id}/review`, { score: Number(score), feedback: fb, release_ai_feedback: !!ai }); onClose(); }, "평가했습니다.")}>평가 저장</button></>}>
      {sub.text && <div className="card" style={{ whiteSpace: "pre-wrap", maxHeight: 280, overflow: "auto" }}>{sub.text}</div>}
      <div className="row" style={{ margin: "8px 0" }}>{sub.files.map((f) => <button key={f.id} className="btn sm" onClick={() => run(() => download(f.url, f.filename))}>📎 {f.filename}</button>)}</div>
      <div className="form-grid">
        <label className="field"><span>점수</span><input className="input" type="number" value={score} onChange={(e) => setScore(e.target.value)} /></label>
        <label className="field full"><span>피드백(학습자에게 보임)</span><textarea className="input" value={fb} onChange={(e) => setFb(e.target.value)} /></label>
        <label className="field full"><span>AI 피드백 초안 — 검토·수정하면 함께 전달됩니다</span><textarea className="input" rows={6} value={ai} onChange={(e) => setAi(e.target.value)} /></label>
      </div>
      <button className="btn" disabled={busy} onClick={() => run(async () => { const r = await api.post(`/api/admin/submissions/${sub.id}/ai-feedback`); setAi(r.ai_feedback); if (score === "") setScore(r.suggested_score); }, "AI 피드백 초안을 만들었습니다.")}>AI 피드백 초안 만들기</button>
      <p className="small muted">외부 AI 에는 제출 글과 첨부 문서의 글자만 보냅니다(이름·연락처 가림).</p>
    </Modal>
  );
}

// ── 종합 성적 ───────────────────────────────────────────────
export function Grades() {
  const [sp, setSp] = useSearchParams();
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const cid = sp.get("curriculum") || "";
  const gb = useAsync(() => (cid ? api.get(`/api/admin/curricula/${cid}/gradebook`) : Promise.resolve(null)), [cid]);
  const [scheme, setScheme] = useState(false);
  const [ov, setOv] = useState(null);
  const [run] = useAction();
  return (
    <Page title="종합 성적" actions={cid && <><button className="btn" onClick={() => setScheme(true)}>평가 기준</button>
      <button className="btn" onClick={() => run(() => download(`/api/admin/curricula/${cid}/gradebook/export?fmt=xlsx`, "성적표.xlsx"))}>Excel 내보내기</button></>}>
      <div className="toolbar"><select className="input" value={cid} onChange={(e) => setSp({ curriculum: e.target.value })} aria-label="교육과정">
        <option value="">교육과정 선택</option>{(curs.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select></div>
      {!cid ? <Empty title="교육과정을 고르세요" /> : gb.loading ? <Loading /> : gb.data && <>
        <p className="small muted">영상 {gb.data.scheme.weight_video}% · 시험 {gb.data.scheme.weight_exam}% · 과제 {gb.data.scheme.weight_assignment}% · 출석 {gb.data.scheme.weight_attendance}% · 기준 {gb.data.scheme.pass_score}점.
          해당 항목이 없는 과정은 그 비중을 빼고 다시 나눕니다. 평균 {gb.data.summary.average ?? "-"} · 기준 충족 {pct(gb.data.summary.pass_rate)}</p>
        <DataTable rows={gb.data.items} rowKey="result_id" columns={[{ key: "name", label: "이름", render: (r) => r.user.name }, { key: "dept", label: "부서", render: (r) => r.user.department || "-" },
          { key: "video", label: "영상", num: true }, { key: "exam", label: "시험", num: true }, { key: "assignment", label: "과제", num: true }, { key: "attendance", label: "출석", num: true },
          { key: "total", label: "계산", num: true }, { key: "final", label: "최종", num: true, render: (r) => <>{r.final ?? "-"}{r.override_total != null && <span className="badge warn" title="수정됨">수정</span>}</> },
          { key: "passed", label: "결과", render: (r) => (r.passed ? <span className="badge good">✓ 충족</span> : <span className="badge">미달</span>) },
          { key: "act", label: "", render: (r) => <button className="btn sm" onClick={() => setOv(r)}>수정</button> }]} />
        <Card title="부서별 평균" className="mt"><DataTable rows={gb.data.by_department} rowKey="department" columns={[{ key: "department", label: "부서" }, { key: "count", label: "인원", num: true }, { key: "average", label: "평균", num: true }]} /></Card></>}
      {scheme && <FormModal title="평가 기준(합 100)" initial={gb.data.scheme} onClose={() => setScheme(false)} onSubmit={async (v) => { await api.put(`/api/admin/curricula/${cid}/grading`, v); gb.reload(); }}
        fields={[{ name: "weight_video", label: "영상 시청률(%)", type: "number" }, { name: "weight_exam", label: "시험(%)", type: "number" }, { name: "weight_assignment", label: "과제(%)", type: "number" },
          { name: "weight_attendance", label: "출석(%)", type: "number" }, { name: "pass_score", label: "기준 점수", type: "number" }]} />}
      {ov && <FormModal title={`${ov.user.name} 성적 수정`} initial={{ total: ov.override_total ?? ov.total }} onClose={() => setOv(null)} onSubmit={async (v) => { await api.post(`/api/admin/grade-results/${ov.result_id}/override`, v); gb.reload(); }}
        fields={[{ name: "total", label: "최종 점수(비우면 계산값)", type: "number" }, { name: "reason", label: "수정 사유(이력에 남음)", required: true, full: true }]} />}
    </Page>
  );
}

// ── 출석 ────────────────────────────────────────────────────
// 교육과정에 든 강의들의 차시 목록(출석 '그날 필수 차시' 고르기)
function useCurriculumLessons(cid) {
  return useAsync(async () => {
    if (!cid) return [];
    const cur = await api.get(`/api/admin/curricula/${cid}`);
    const out = [];
    for (const it of cur.items) {
      const c = await api.get(`/api/admin/courses/${it.course_id}`).catch(() => null);
      (c?.lessons || []).forEach((l, i) => out.push([l.id, `${it.title} · ${i + 1}차시 ${l.title}`]));
    }
    return out;
  }, [cid]);
}

export function Attendance() {
  const [sp, setSp] = useSearchParams();
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const cid = sp.get("curriculum") || "";
  const sessions = useAsync(() => (cid ? api.get(`/api/admin/curricula/${cid}/attendance-sessions`) : Promise.resolve(null)), [cid]);
  const stats = useAsync(() => (cid ? api.get(`/api/admin/curricula/${cid}/attendance-stats`) : Promise.resolve(null)), [cid]);
  const lessonChoices = useCurriculumLessons(cid);
  const [policy, setPolicy] = useState(null);
  const [form, setForm] = useState(false);
  const [open, setOpen] = useState(null);
  const [run] = useAction();
  return (
    <Page title="출석" desc="온라인 출석은 로그인만으로 인정하지 않습니다. 실제 학습 기록으로 판정합니다." actions={cid && <>
      <button className="btn" onClick={() => run(async () => setPolicy(await api.get(`/api/admin/curricula/${cid}/attendance-policy`)))}>출석 기준</button>
      <button className="btn" onClick={() => run(() => download(`/api/admin/curricula/${cid}/attendance-export?fmt=xlsx`, "출석부.xlsx"))}>출석부 Excel</button>
      <button className="btn primary" onClick={() => setForm(true)}>교육일 추가</button></>}>
      <div className="toolbar"><select className="input" value={cid} onChange={(e) => setSp({ curriculum: e.target.value })} aria-label="교육과정">
        <option value="">교육과정 선택</option>{(curs.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select></div>
      {!cid ? <Empty title="교육과정을 고르세요" /> : <>
        <Card title="교육일"><DataTable rows={sessions.data?.items} columns={[{ key: "day", label: "날짜" }, { key: "kind", label: "구분", render: (s) => (s.kind === "online" ? "온라인" : "오프라인(QR)") },
          { key: "title", label: "이름", render: (s) => s.title || "-" }, { key: "counts", label: "출석/지각/결석/미정", render: (s) => `${s.counts.present || 0} / ${s.counts.late || 0} / ${s.counts.absent || 0} / ${s.counts.pending || 0}` },
          { key: "act", label: "", render: (s) => <span className="row"><button className="btn sm" onClick={() => setOpen(s)}>출석부</button>
            {s.kind === "online" ? <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/attendance-sessions/${s.id}/evaluate`); sessions.reload(); stats.reload(); }, "학습 기록으로 판정했습니다.")}>지금 판정</button>
              : <><Link className="btn sm primary" to={`/admin/attendance/qr/${s.id}`} target="_blank">QR 띄우기</Link>
                <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/attendance-sessions/${s.id}/close`); sessions.reload(); }, "마감했습니다.")}>마감</button></>}</span> }]} empty="교육일이 없습니다" /></Card>
        {stats.data && <Card title="출석 통계" className="mt">
          <BarsChart data={stats.data.per_day.map((d) => ({ day: String(d.day).slice(5), present: d.present, late: d.late, absent: d.absent }))} x="day"
                     series={[{ key: "present", label: "출석" }, { key: "late", label: "지각" }, { key: "absent", label: "결석" }]} />
          <div className="grid c2" style={{ marginTop: 10 }}>
            <DataTable rows={stats.data.per_user} rowKey="user_id" columns={[{ key: "name", label: "이름" }, { key: "department", label: "부서" }, { key: "present", label: "출석", num: true },
              { key: "late", label: "지각", num: true }, { key: "absent", label: "결석", num: true }, { key: "rate", label: "출석률", num: true, render: (r) => pct(r.rate) }]} />
            <DataTable rows={stats.data.by_department} rowKey="department" columns={[{ key: "department", label: "부서" }, { key: "count", label: "인원", num: true }, { key: "rate", label: "출석률", num: true, render: (r) => pct(r.rate) }]} />
          </div></Card>}</>}
      {policy && <FormModal title="온라인 출석 인정 기준(모두 만족해야 출석)" initial={policy} onClose={() => setPolicy(null)} onSubmit={(v) => api.put(`/api/admin/curricula/${cid}/attendance-policy`, v)}
        fields={[{ name: "min_watch_minutes", label: "그날 실제 재생 시간(분) 이상", type: "number" }, { name: "min_progress_ratio", label: "지정 차시 진행률(0~1)", type: "number", step: 0.05 },
          { name: "window_start", label: "인정 시간 시작(HH:MM)" }, { name: "window_end", label: "인정 시간 끝(HH:MM)" }, { name: "late_after", label: "이 시각 이후 첫 학습은 지각(HH:MM)" },
          { name: "timezone", label: "시간대" }, { name: "require_activity", label: "퀴즈·시험·과제 같은 학습 활동 필요", type: "checkbox" }]} />}
      {form && <FormModal title="교육일 추가" initial={{ kind: "online", qr_rotate_seconds: 30, required_lesson_ids: [] }} onClose={() => setForm(false)}
        onSubmit={async (v) => { await api.post(`/api/admin/curricula/${cid}/attendance-sessions`, { ...v, required_lesson_ids: (v.required_lesson_ids || []).map(Number) }); sessions.reload(); }}
        fields={[{ name: "day", label: "날짜", type: "date", required: true }, { name: "kind", label: "구분", type: "select", placeholder: false, options: [["online", "온라인(학습 기록으로 판정)"], ["offline", "오프라인 집합교육(QR)"]] },
          { name: "title", label: "이름" }, { name: "location", label: "장소", show: (v) => v.kind === "offline" },
          { name: "opens_at", label: "출석 시작", type: "datetime", show: (v) => v.kind === "offline" }, { name: "late_at", label: "이후 지각", type: "datetime", show: (v) => v.kind === "offline" },
          { name: "closes_at", label: "출석 마감", type: "datetime", show: (v) => v.kind === "offline" }, { name: "qr_rotate_seconds", label: "QR 바뀌는 간격(초)", type: "number", show: (v) => v.kind === "offline" },
          { name: "required_lesson_ids", label: "그날 꼭 들어야 하는 차시(고르지 않으면 그날 학습 활동만 봅니다)", type: "list", full: true, choices: lessonChoices.data || [], show: (v) => v.kind === "online" }]} />}
      {open && <Roster s={open} onClose={() => { setOpen(null); sessions.reload(); stats.reload(); }} />}
    </Page>
  );
}

function Roster({ s, onClose }) {
  const { data, loading, reload } = useAsync(() => api.get(`/api/admin/attendance-sessions/${s.id}/records`), [s.id]);
  const [run] = useAction();
  return (
    <Modal title={`출석부 · ${s.day}`} wide onClose={onClose}>
      {loading ? <Loading /> : <DataTable rows={data.items} columns={[{ key: "name", label: "이름", render: (r) => r.user.name }, { key: "dept", label: "부서", render: (r) => r.user.department || "-" },
        { key: "status", label: "상태", render: (r) => <Status value={r.status} /> }, { key: "method", label: "방법", render: (r) => ({ auto: "자동", qr: "QR", manual: "수동" }[r.method]) },
        { key: "ev", label: "근거", render: (r) => <span className="small">{r.evidence?.played_minutes != null ? `재생 ${r.evidence.played_minutes}분` : ""}</span> },
        { key: "act", label: "수정", render: (r) => <select className="input" style={{ width: 110, height: 30 }} value="" aria-label="상태 수정" onChange={(e) => { const reason = prompt("수정 사유"); if (reason) run(async () => { await api.patch(`/api/admin/attendance-records/${r.id}`, { status: e.target.value, reason }); reload(); }, "수정했습니다(이력 기록)."); }}>
          <option value="">바꾸기…</option>{[["present", "출석"], ["late", "지각"], ["absent", "결석"], ["excused", "인정"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> }]} />}
    </Modal>
  );
}

// 집합교육장 화면에 띄우는 QR(정해진 간격마다 바뀐다)
export function QrScreen() {
  const { sid } = useParams();
  const canvas = useRef(null);
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let t;
    const tick = async () => {
      try {
        const q = await api.get(`/api/admin/attendance-sessions/${sid}/qr`);
        setInfo(q);
        await QRCode.toCanvas(canvas.current, q.url, { width: 420, margin: 1 });
        t = setTimeout(tick, Math.max(2, q.expires_in) * 1000);
      } catch (e) { setErr(e.message); }
    };
    tick();
    return () => clearTimeout(t);
  }, [sid]);
  return (
    <main className="auth-wrap" id="main"><div className="qr-big">
      <h1>휴대폰 카메라로 찍어 출석하세요</h1>
      {err && <div className="alert bad">{err}</div>}
      <canvas ref={canvas} aria-label="출석 QR 코드" />
      {info && <p style={{ fontSize: 20 }}>출석 {info.present} / {info.total}명 · {info.expires_in}초 뒤 새 코드</p>}
      <p className="muted">코드는 계속 바뀌어 사진으로 전달해도 곧 쓸 수 없습니다. 한 사람은 한 번만 출석됩니다.</p>
    </div></main>
  );
}
