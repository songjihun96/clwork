// 관리자: 강의·차시·자료·담당 강사·선수 강의·수정 이력, 교육과정, 수강 배정·현황.
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, Confirm, DataTable, Embedded, Empty, ErrorBox, FormModal, Loading, Modal, Page, Pager, Progress, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { Assignments, Exams } from "./Assess";
import { Comments, Distribution } from "../learn/CourseFeedback";
import { api, download, qs, withTenant } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dt, hms, LEVELS, rel, won } from "../../lib/format";
import { Uploader } from "./Videos";

// 영상 하나 올리면 강의·차시·공개까지 한 번에(강의 목록·강의 화면에서 같이 쓴다)
function UploadModal({ courseId, coursePublished, lessonCount, onClose, onDone }) {
  return (
    <Modal title={courseId ? "영상 올려 차시 추가" : "영상 올리기"} onClose={onClose}>
      <Uploader courseId={courseId} coursePublished={coursePublished} lessonCount={lessonCount} onDone={onDone} />
      <p className="small muted" style={{ marginTop: 10 }}>창을 닫거나 연결이 끊겨도 같은 파일을 다시 고르면 이어서 올립니다.</p>
    </Modal>
  );
}

const COURSE_FIELDS = (cats) => [
  { name: "title", label: "강의명", required: true, full: true }, { name: "summary", label: "한 줄 소개", full: true },
  { name: "description", label: "설명", type: "textarea", full: true }, { name: "objectives", label: "학습 목표", type: "list", full: true, placeholder: "학습 목표 한 가지", addLabel: "목표 추가" },
  { name: "category_id", label: "분류", type: "select", number: true, options: (cats || []).map((c) => [c.id, c.name]) },
  { name: "level", label: "난이도", type: "select", placeholder: false, options: Object.entries(LEVELS) },
  { name: "visibility", label: "공개 범위", type: "select", placeholder: false, options: [["tenant", "기관 전체(누구나 신청)"], ["assigned", "배정된 사람만"]] },
  { name: "price", label: "가격(원, 0=무료)", type: "number", min: 0 }, { name: "max_playback_rate", label: "최대 배속", type: "select", number: true, placeholder: false,
    options: [[1, "1배속만"], [1.25, "1.25배"], [1.5, "1.5배"], [2, "2배"], [3, "3배"]] },
  { name: "enroll_days", label: "신청 후 수강 기간(일)", type: "number" }, { name: "estimated_minutes", label: "예상 학습 시간(분)", type: "number" },
  { name: "publish_at", label: "공개 예약", type: "datetime" }, { name: "close_at", label: "자동 종료", type: "datetime" },
];

export function Courses() {
  const { can } = useAuth();
  const nav = useNavigate();
  const cats = useAsync(() => api.get("/api/categories"), []);
  const list = usePagedList((f) => api.get(`/api/admin/courses${qs({ ...f, size: 30 })}`), { q: "", status: "" });
  const [form, setForm] = useState(false);
  const [cat, setCat] = useState(false);
  const [up, setUp] = useState(false);
  return (
    <Page title="강의" desc="영상을 올리면서 강의·차시·공개를 한 번에 정할 수 있습니다." actions={<>
      {can("course.manage") && <><button className="btn" onClick={() => setCat(true)}>분류 관리</button><button className="btn" onClick={() => setForm(true)}>빈 강의 만들기</button></>}
      <button className="btn primary" onClick={() => setUp(true)}>영상 올리기</button></>}>
      <div className="toolbar"><input className="input grow" placeholder="강의 검색" value={list.filters.q} onChange={(e) => list.setFilters({ ...list.filters, q: e.target.value })} aria-label="검색" />
        <select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태">
          <option value="">모든 상태</option><option value="draft">초안</option><option value="published">공개</option><option value="closed">종료</option></select></div>
      <DataTable rows={list.data?.items} onRowClick={(r) => nav(`/admin/courses/${r.id}`)} columns={[
        { key: "title", label: "강의" }, { key: "category", label: "분류", render: (r) => r.category || "-" }, { key: "level", label: "난이도", render: (r) => LEVELS[r.level] },
        { key: "lesson_count", label: "차시", num: true }, { key: "total", label: "길이", render: (r) => hms(r.total_seconds) },
        { key: "instructors", label: "강사", render: (r) => r.instructors.map((i) => i.name).join(", ") || "-" },
        { key: "status", label: "상태", render: (r) => <>{<Status value={r.status} />}{r.status === "published" && !r.live && <span className="badge warn">예약/종료</span>}</> },
        { key: "price", label: "가격", num: true, render: (r) => (r.price ? won(r.price) : "무료") }, { key: "updated_at", label: "수정", render: (r) => rel(r.updated_at) }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {form && <FormModal title="빈 강의 만들기" wide onClose={() => setForm(false)} initial={{ level: "basic", visibility: "tenant", price: 0, max_playback_rate: 2, objectives: [] }}
        fields={COURSE_FIELDS(cats.data?.items)} onSubmit={async (v) => { const c = await api.post("/api/admin/courses", v); nav(`/admin/courses/${c.id}`); }} />}
      {cat && <Categories cats={cats} onClose={() => setCat(false)} />}
      {up && <UploadModal onClose={() => { setUp(false); list.reload(); }} onDone={(v, r) => { setUp(false); if (r?.course_id) nav(`/admin/courses/${r.course_id}`); else nav(`/admin/videos/${v.id}`); }} />}
    </Page>
  );
}

function Categories({ cats, onClose }) {
  const [name, setName] = useState("");
  const [run] = useAction();
  return (
    <Modal title="분류" onClose={onClose}>
      <form className="row" onSubmit={(e) => { e.preventDefault(); run(async () => { await api.post("/api/admin/categories", { name }); setName(""); cats.reload(); }); }}>
        <input className="input" style={{ flex: 1 }} value={name} onChange={(e) => setName(e.target.value)} required aria-label="분류 이름" /><button className="btn primary">추가</button></form>
      <ul>{(cats.data?.items || []).map((c) => <li key={c.id} className="row between">{c.name}<button className="btn ghost sm" onClick={() => run(async () => { await api.del(`/api/admin/categories/${c.id}`); cats.reload(); })}>삭제</button></li>)}</ul>
    </Modal>
  );
}

// 필수 구간: 줄마다 시작~끝(분:초 또는 초). 폼 저장은 숨은 칸(segments)으로 넘긴다.
const toSec = (t) => { const p = String(t).trim().split(":").map(Number); return p.some(Number.isNaN) ? NaN : p.reduce((a, x) => a * 60 + x, 0); };
const toMs = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
function SegmentsField({ initial }) {
  const [rows, setRows] = useState(initial.length ? initial.map(([a, b]) => [toMs(a), toMs(b)]) : [["", ""]]);
  const ok = rows.map(([a, b]) => [toSec(a), toSec(b)]).filter(([a, b]) => a >= 0 && b > a);
  const set = (i, k, v) => setRows(rows.map((r, j) => (j === i ? (k ? [r[0], v] : [v, r[1]]) : r)));
  return (
    <div className="list-editor">
      <input type="hidden" name="segments" value={ok.map(([a, b]) => `${a}-${b}`).join(",")} />
      {rows.map(([a, b], i) => (
        <div key={i} className="list-row">
          <input className="input" style={{ maxWidth: 110 }} placeholder="시작 0:00" value={a} onChange={(e) => set(i, 0, e.target.value)} aria-label={`${i + 1}번 구간 시작`} />
          <span>~</span>
          <input className="input" style={{ maxWidth: 110 }} placeholder="끝 1:00" value={b} onChange={(e) => set(i, 1, e.target.value)} aria-label={`${i + 1}번 구간 끝`} />
          <button type="button" className="btn ghost sm" disabled={rows.length === 1} onClick={() => setRows(rows.filter((_, j) => j !== i))} aria-label={`${i + 1}번 구간 지우기`}>✕</button>
        </div>))}
      <button type="button" className="btn sm" onClick={() => setRows([...rows, ["", ""]])}>+ 구간 추가</button>
    </div>
  );
}

const RULE_TYPES = [["coverage", "실제 시청 구간 비율"], ["chapters", "필수 챕터 모두 시청"], ["segments", "지정 구간 시청"]];

export function CourseEditor() {
  const { id } = useParams();
  const nav = useNavigate();
  const { can } = useAuth();
  const { data: c, loading, error, reload } = useAsync(() => api.get(`/api/admin/courses/${id}`), [id]);
  const cats = useAsync(() => api.get("/api/categories"), []);
  const [tab, setTab] = useState("lessons");
  const [edit, setEdit] = useState(false);
  const [lesson, setLesson] = useState(null);
  const [upload, setUpload] = useState(false);
  const [assign, setAssign] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [run] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const move = (i, d) => {
    const ids = c.lessons.map((l) => l.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    run(async () => { await api.put(`/api/admin/courses/${id}/lessons/order`, { ids }); reload(); });
  };
  const rule = c.completion_rule || {};
  return (
    <Page title={c.title} desc={<><Status value={c.status} /> v{c.version} · 수정 {rel(c.updated_at)}</>} actions={<>
      <Link className="btn" to={`/courses/${id}`}>학습자 화면</Link>
      <button className="btn" onClick={() => setEdit(true)}>정보 수정</button>
      {can("course.manage") && <>
        <button className="btn" onClick={() => run(async () => { const r = await api.post(`/api/admin/courses/${id}/clone`); nav(`/admin/courses/${r.id}`); }, "복제했습니다.")}>복제</button>
        {c.status !== "published" ? <button className="btn primary" onClick={() => run(async () => { await api.patch(`/api/admin/courses/${id}`, { status: "published", change_note: "공개" }); reload(); }, "공개했습니다.")}>공개</button>
          : <button className="btn" onClick={() => run(async () => { await api.patch(`/api/admin/courses/${id}`, { status: "draft", change_note: "비공개" }); reload(); }, "비공개로 바꿨습니다.")}>비공개</button>}
        <button className="btn danger" onClick={() => setConfirm(true)}>삭제</button></>}</>}>
      <Tabs value={tab} onChange={setTab} tabs={[["lessons", "차시"], ["materials", "자료"], ["assess", "시험·과제"], ["learners", "수강생"], ["feedback", "학습자 의견"], ["rule", "완료 기준"], ["people", "강사·선수 강의"], ["versions", "수정 이력"]]} />
      {tab === "assess" && <Embedded><div className="stack">
        <Card><Exams courseId={id} /></Card>
        <Card><Assignments courseId={id} /></Card>
      </div></Embedded>}
      {tab === "learners" && <Embedded><Card>
        <Enrollments courseId={id} actions={can("enrollment.manage") && <button className="btn primary sm" onClick={() => setAssign(true)}>수강 배정</button>} />
      </Card></Embedded>}
      {tab === "feedback" && <LearnerFeedback courseId={id} title={c.title} />}
      {assign && <AssignModal target={{ course_id: Number(id) }} title={c.title} onClose={() => setAssign(false)} />}
      {tab === "lessons" && <Card title="차시" actions={<><button className="btn primary sm" onClick={() => setUpload(true)}>영상 올려 차시 추가</button><button className="btn sm" onClick={() => setLesson({ kind: "video", required: true })}>차시 직접 추가</button></>}>
        {c.lessons.length ? <DataTable rows={c.lessons} columns={[
          { key: "sort", label: "순서", render: (l) => { const i = c.lessons.indexOf(l); return <span className="row"><button className="btn ghost sm" disabled={i === 0} onClick={() => move(i, -1)} aria-label="위로">↑</button>
            <button className="btn ghost sm" disabled={i === c.lessons.length - 1} onClick={() => move(i, 1)} aria-label="아래로">↓</button></span>; } },
          { key: "title", label: "제목", render: (l) => <>{l.title} {!l.required && <span className="badge">선택</span>}</> },
          { key: "kind", label: "종류", render: (l) => ({ video: "영상", external: "외부 영상", document: "문서", scorm: "SCORM" }[l.kind]) },
          { key: "media", label: "내용", render: (l) => l.kind === "video" ? (l.video_id ? <Link to={`/admin/videos/${l.video_id}`}>영상 #{l.video_id} <Status value={l.video_status} /></Link> : <span className="badge warn">영상 없음</span>)
            : l.kind === "external" ? <span className="small">{l.external_provider} · {hms(l.external_seconds)}</span> : l.kind === "scorm" ? `패키지 #${l.scorm_package_id || "-"}` : "-" },
          { key: "len", label: "길이", render: (l) => hms(l.seconds) },
          { key: "act", label: "", render: (l) => <span className="row"><button className="btn sm" onClick={() => setLesson(l)}>수정</button>
            <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/lessons/${l.id}`); reload(); }, "삭제했습니다.")}>삭제</button></span> }]} />
          : <Empty title="차시가 없습니다" />}
      </Card>}
      {tab === "materials" && <Materials c={c} reload={reload} />}
      {tab === "rule" && <Card title="완료 기준">
        <p className="small muted">영상 차시는 '실제로 재생된 구간'으로만 판정합니다. 재생바를 끝으로 옮겨도 완료되지 않습니다.
          '순서대로 시청'을 켜 두면(기본) 처음부터 이어서 본 부분만 진도로 치고, 학습자는 아직 안 본 곳으로 건너뛸 수 없습니다.</p>
        <form onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.target); const type = fd.get("type");
          const r = type === "coverage" ? { type, threshold: Number(fd.get("threshold")) / 100 } : type === "segments"
            ? { type, segments: fd.get("segments").split(",").map((x) => x.split("-").map(Number)).filter((x) => x.length === 2) } : { type };
          run(async () => { await api.patch(`/api/admin/courses/${id}`, { completion_rule: { ...r, sequential: fd.get("sequential") === "on", require_exams_passed: fd.get("exams") === "on" }, change_note: "완료 기준 변경" }); reload(); }, "저장했습니다."); }}>
          <div className="form-grid">
            <label className="field"><span>방식</span><select name="type" className="input" defaultValue={rule.type || "coverage"}>{RULE_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <label className="field"><span>시청 구간 비율(%)</span><input name="threshold" type="number" min={10} max={100} className="input" defaultValue={Math.round((rule.threshold || 0.9) * 100)} /></label>
            <div className="field full"><span>필수 구간('지정 구간 시청' 방식일 때)</span><SegmentsField initial={rule.segments || []} /></div>
            <label className="check full"><input type="checkbox" name="sequential" defaultChecked={rule.sequential !== false} />순서대로 시청 — 처음부터 이어서 본 부분만 진도로 치고, 아직 안 본 곳으로 건너뛰기 막기</label>
            <label className="check full"><input type="checkbox" name="exams" defaultChecked={rule.require_exams_passed} />강의의 공개 시험에 합격해야 강의 완료</label>
          </div>
          <p className="small muted">'필수 챕터' 방식은 영상 화면에서 챕터에 '필수'를 표시해 정합니다. 영상 중간 '통과 필수' 퀴즈가 있으면 맞혀야 완료됩니다.</p>
          <button className="btn primary">저장</button></form></Card>}
      {tab === "people" && <People c={c} reload={reload} />}
      {tab === "versions" && <Card title="수정 이력">{c.versions.length ? <ul className="timeline">{c.versions.map((v) => <li key={v.version}><time>v{v.version}</time><span>{v.note} <span className="muted small">{dt(v.at)}</span></span></li>)}</ul> : <Empty />}</Card>}
      {edit && <FormModal title="정보 수정" wide initial={c} onClose={() => setEdit(false)} fields={COURSE_FIELDS(cats.data?.items)}
        onSubmit={async (v) => { const keys = COURSE_FIELDS([]).map((f) => f.name); await api.patch(`/api/admin/courses/${id}`, Object.fromEntries(keys.map((k) => [k, v[k]]))); reload(); }}>
        {() => <ThumbUpload id={id} reload={reload} has={!!c.thumbnail_url} />}</FormModal>}
      {lesson && <LessonForm courseId={id} lesson={lesson} onClose={() => setLesson(null)} reload={reload} />}
      {upload && <UploadModal courseId={id} coursePublished={c.status === "published"} lessonCount={c.lessons.length} onClose={() => { setUpload(false); reload(); }} onDone={() => { setUpload(false); reload(); }} />}
      {confirm && <Confirm danger text="강의를 삭제할까요? 수강 기록은 남고, 강의는 목록에서 사라집니다." onNo={() => setConfirm(null)} onYes={() => run(async () => { await api.del(`/api/admin/courses/${id}`); nav("/admin/courses"); }, "삭제했습니다.")} />}
    </Page>
  );
}

function ThumbUpload({ id, reload, has }) {
  const [run] = useAction();
  return <label className="field"><span>썸네일(PNG·JPG·WEBP, 5MB){has && " — 등록됨"}</span><input type="file" accept="image/png,image/jpeg,image/webp"
    onChange={(e) => { const fd = new FormData(); fd.append("file", e.target.files[0]); run(async () => { await api.post(`/api/admin/courses/${id}/thumbnail`, fd); reload(); }, "썸네일을 올렸습니다."); }} /></label>;
}

function LessonForm({ courseId, lesson, onClose, reload }) {
  const videos = useAsync(() => api.get("/api/admin/videos?size=200"), []);
  const scorm = useAsync(() => api.get("/api/admin/scorm"), []);
  return (
    <FormModal title={lesson.id ? "차시 수정" : "차시 추가"} initial={lesson} onClose={onClose}
      onSubmit={async (v) => {
        const body = { title: v.title, description: v.description, kind: v.kind, video_id: v.video_id || null, external_url: v.external_url || null,
          external_seconds: v.external_seconds || null, scorm_package_id: v.scorm_package_id || null, required: !!v.required, allow_download: !!v.allow_download,
          max_playback_rate: v.max_playback_rate || null };
        if (lesson.id) await api.patch(`/api/admin/lessons/${lesson.id}`, body); else await api.post(`/api/admin/courses/${courseId}/lessons`, body);
        reload();
      }}
      fields={[{ name: "title", label: "제목", required: true, full: true }, { name: "kind", label: "종류", type: "select", placeholder: false,
        options: [["video", "영상(업로드)"], ["external", "외부 영상(YouTube 등)"], ["document", "문서 읽기"], ["scorm", "SCORM 콘텐츠"]] },
        { name: "video_id", label: "영상", type: "select", number: true, show: (v) => v.kind === "video", options: (videos.data?.items || []).map((x) => [x.id, `${x.title} (${x.status})`]) },
        { name: "external_url", label: "외부 영상 주소(https)", show: (v) => v.kind === "external", full: true, hint: "YouTube 는 재생 위치를 읽어 진행도를 기록합니다. 그 외는 기록되지 않습니다." },
        { name: "external_seconds", label: "외부 영상 길이(초)", type: "number", show: (v) => v.kind === "external" },
        { name: "scorm_package_id", label: "SCORM 패키지", type: "select", number: true, show: (v) => v.kind === "scorm", options: (scorm.data?.items || []).map((x) => [x.id, `${x.title} (SCORM ${x.version})`]) },
        { name: "description", label: "설명", type: "textarea", full: true }, { name: "max_playback_rate", label: "이 차시 최대 배속(비우면 강의 설정)", type: "number", step: 0.25 },
        { name: "required", label: "필수 차시", type: "checkbox" }, { name: "allow_download", label: "자료 내려받기 허용", type: "checkbox" }]} />
  );
}

function Materials({ c, reload }) {
  const [run, busy] = useAction();
  const upload = (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    fd.set("downloadable", e.target.downloadable.checked ? "true" : "false");
    run(async () => { await api.post(`/api/admin/courses/${c.id}/materials`, fd); e.target.reset(); reload(); }, "자료를 올렸습니다.");
  };
  return (
    <Card title="강의 자료">
      <form className="row" onSubmit={upload}>
        <input type="file" name="file" required aria-label="파일" accept=".pdf,.ppt,.pptx,.hwp,.hwpx,.doc,.docx,.xls,.xlsx,.png,.jpg,.jpeg,.gif,.webp,.zip,.txt,.csv,.md" />
        <input className="input" name="title" placeholder="표시 이름(선택)" style={{ width: 200 }} aria-label="표시 이름" />
        <select name="lesson_id" className="input" style={{ width: "auto" }} aria-label="차시"><option value="">강의 전체</option>{c.lessons.map((l) => <option key={l.id} value={l.id}>{l.title}</option>)}</select>
        <label className="check"><input type="checkbox" name="downloadable" value="true" defaultChecked />내려받기 허용</label>
        <button className="btn primary" disabled={busy}>올리기</button>
      </form>
      <p className="small muted">PDF·PPT(X)·HWP(X)·DOC(X)·XLS(X)·이미지·ZIP·텍스트. 문서는 글자를 뽑아 AI 학습 도우미의 근거로 씁니다(HWP 바이너리 제외).</p>
      <DataTable rows={c.materials} columns={[{ key: "title", label: "이름" }, { key: "filename", label: "파일" }, { key: "size", label: "크기", num: true, render: (m) => `${Math.round(m.size / 1024)}KB` },
        { key: "downloadable", label: "내려받기", render: (m) => (m.downloadable ? "허용" : "미리보기만") },
        { key: "act", label: "", render: (m) => <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/materials/${m.id}`); reload(); }, "삭제했습니다.")}>삭제</button> }]} />
    </Card>
  );
}

function People({ c, reload }) {
  const [q, setQ] = useState("");
  const users = useAsync(() => (q ? api.get(`/api/admin/users${qs({ q, size: 10 })}`) : Promise.resolve({ items: [] })), [q]);
  const all = useAsync(() => api.get("/api/admin/courses?size=200"), []);
  const [run] = useAction();
  const setIns = (ids) => run(async () => { await api.put(`/api/admin/courses/${c.id}/instructors`, { user_ids: ids }); reload(); }, "저장했습니다.");
  return (
    <div className="grid c2">
      <Card title="담당 강사">
        {c.instructors.map((i) => <div key={i.id} className="row between">{i.name}<button className="btn ghost sm" onClick={() => setIns(c.instructors.filter((x) => x.id !== i.id).map((x) => x.id))}>빼기</button></div>)}
        <input className="input" placeholder="사용자 검색해 추가" value={q} onChange={(e) => setQ(e.target.value)} style={{ marginTop: 10 }} aria-label="강사 검색" />
        {(users.data?.items || []).map((u) => <div key={u.id} className="row between"><span>{u.name} <span className="muted small">{u.login_id}</span></span>
          <button className="btn sm" onClick={() => setIns([...c.instructors.map((x) => x.id), u.id])}>추가</button></div>)}
        <p className="small muted">강사 역할을 가진 사람이 담당 강의만 관리할 수 있습니다.</p>
      </Card>
      <Card title="선수 강의">
        {c.prerequisites.map((p) => <div key={p.id} className="row between"><span>{p.title} <span className="badge">{p.mode === "hard" ? "필수 선수" : "추천"}</span></span>
          <button className="btn ghost sm" onClick={() => run(async () => { await api.del(`/api/admin/courses/${c.id}/prerequisites/${p.id}`); reload(); })}>빼기</button></div>)}
        <form className="row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.target);
          run(async () => { await api.post(`/api/admin/courses/${c.id}/prerequisites`, { required_course_id: Number(fd.get("cid")), mode: fd.get("mode") }); reload(); }, "추가했습니다."); }}>
          <select name="cid" className="input" style={{ flex: 1 }} aria-label="선수 강의">{(all.data?.items || []).filter((x) => x.id !== c.id).map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>
          <select name="mode" className="input" style={{ width: "auto" }} aria-label="방식"><option value="hard">끝내야 수강</option><option value="soft">추천만</option></select><button className="btn">추가</button></form>
      </Card>
    </div>
  );
}

// ── 교육과정 ────────────────────────────────────────────────
const CUR_FIELDS = [{ name: "title", label: "교육과정명", required: true, full: true }, { name: "description", label: "설명", type: "textarea", full: true },
  { name: "level", label: "난이도", type: "select", placeholder: false, options: Object.entries(LEVELS) }, { name: "default_due_days", label: "배정 후 마감(일)", type: "number" },
  { name: "start_at", label: "교육 시작", type: "datetime" }, { name: "end_at", label: "교육 종료(지나면 미완료는 만료)", type: "datetime" },
  { name: "price", label: "가격(원)", type: "number" }, { name: "sequential", label: "앞 강의를 끝내야 다음 강의", type: "checkbox" },
  { name: "is_template", label: "템플릿으로 보관", type: "checkbox" }];

export function Curricula() {
  const nav = useNavigate();
  const list = usePagedList((f) => api.get(`/api/admin/curricula${qs({ ...f, size: 30 })}`), { q: "" });
  const [form, setForm] = useState(false);
  return (
    <Page title="교육과정" actions={<button className="btn primary" onClick={() => setForm(true)}>교육과정 만들기</button>}>
      <div className="toolbar"><input className="input grow" placeholder="검색" value={list.filters.q} onChange={(e) => list.setFilters({ q: e.target.value })} aria-label="검색" /></div>
      <DataTable rows={list.data?.items} onRowClick={(r) => nav(`/admin/curricula/${r.id}`)} columns={[{ key: "title", label: "교육과정", render: (r) => <>{r.title} {r.is_template && <span className="badge">템플릿</span>}</> },
        { key: "items", label: "강의", num: true, render: (r) => r.items.length }, { key: "enrolled", label: "수강자", num: true }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
        { key: "period", label: "기간", render: (r) => (r.start_at || r.end_at ? `${dt(r.start_at, false)} ~ ${dt(r.end_at, false)}` : "-") }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {form && <FormModal title="교육과정 만들기" wide onClose={() => setForm(false)} initial={{ level: "basic" }} fields={CUR_FIELDS}
        onSubmit={async (v) => { const c = await api.post("/api/admin/curricula", v); nav(`/admin/curricula/${c.id}`); }} />}
    </Page>
  );
}

export function CurriculumEditor() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: c, loading, error, reload } = useAsync(() => api.get(`/api/admin/curricula/${id}`), [id]);
  const courses = useAsync(() => api.get("/api/admin/courses?size=200"), []);
  const [edit, setEdit] = useState(false);
  const [assign, setAssign] = useState(false);
  const [run] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const move = (i, d) => { const ids = c.items.map((x) => x.id); [ids[i], ids[i + d]] = [ids[i + d], ids[i]]; run(async () => { await api.put(`/api/admin/curricula/${id}/items/order`, { ids }); reload(); }); };
  return (
    <Page title={c.title} desc={<><Status value={c.status} /> 수강자 {c.enrolled}명</>} actions={<>
      <button className="btn" onClick={() => setEdit(true)}>설정</button>
      <button className="btn" onClick={() => run(async () => { const r = await api.post(`/api/admin/curricula/${id}/clone`); nav(`/admin/curricula/${r.id}`); }, "복제했습니다.")}>복제</button>
      <button className="btn" onClick={() => run(async () => { await api.post(`/api/admin/curricula/${id}/clone?as_template=true`); }, "템플릿으로 저장했습니다.")}>템플릿 저장</button>
      {c.status !== "published" ? <button className="btn" onClick={() => run(async () => { await api.patch(`/api/admin/curricula/${id}`, { status: "published" }); reload(); }, "공개했습니다.")}>공개</button> : null}
      <button className="btn primary" onClick={() => setAssign(true)}>수강 배정</button>
      <Link className="btn" to={`/admin/grades?curriculum=${id}`}>성적</Link><Link className="btn" to={`/admin/attendance?curriculum=${id}`}>출석</Link></>}>
      <Card title="구성 강의">
        <DataTable rows={c.items} columns={[{ key: "o", label: "순서", render: (it) => { const i = c.items.indexOf(it); return <span className="row"><button className="btn ghost sm" disabled={!i} onClick={() => move(i, -1)} aria-label="위로">↑</button><button className="btn ghost sm" disabled={i === c.items.length - 1} onClick={() => move(i, 1)} aria-label="아래로">↓</button></span>; } },
          { key: "title", label: "강의", render: (it) => <Link to={`/admin/courses/${it.course_id}`}>{it.title}</Link> },
          { key: "stage", label: "단계", render: (it) => <input className="input" style={{ width: 110, height: 30 }} defaultValue={it.stage || ""} aria-label="단계" onBlur={(e) => e.target.value !== (it.stage || "") && run(async () => { await api.patch(`/api/admin/curricula/${id}/items/${it.id}`, { stage: e.target.value }); reload(); })} /> },
          { key: "required", label: "필수", render: (it) => <input type="checkbox" checked={it.required} aria-label="필수 강의" onChange={(e) => run(async () => { await api.patch(`/api/admin/curricula/${id}/items/${it.id}`, { required: e.target.checked }); reload(); })} /> },
          { key: "days", label: "수강 기간(일)", render: (it) => <input className="input" type="number" style={{ width: 80, height: 30 }} defaultValue={it.available_days || ""} aria-label="수강 기간" onBlur={(e) => run(async () => { await api.patch(`/api/admin/curricula/${id}/items/${it.id}`, { available_days: e.target.value ? Number(e.target.value) : null }); })} /> },
          { key: "st", label: "강의 상태", render: (it) => <Status value={it.course_status} /> },
          { key: "x", label: "", render: (it) => <button className="btn sm" onClick={() => run(async () => { await api.del(`/api/admin/curricula/${id}/items/${it.id}`); reload(); })}>빼기</button> }]} empty="강의를 추가하세요" />
        <form className="row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.target); run(async () => { await api.post(`/api/admin/curricula/${id}/items`, { course_id: Number(fd.get("c")), stage: fd.get("stage") || null }); reload(); }); }}>
          <select name="c" className="input" style={{ flex: 1 }} aria-label="추가할 강의">{(courses.data?.items || []).filter((x) => !c.items.some((it) => it.course_id === x.id)).map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select>
          <input name="stage" className="input" placeholder="단계(기초/중급/심화)" style={{ width: 170 }} aria-label="단계" /><button className="btn">강의 추가</button></form>
        <p className="small muted">완료 조건: 필수 강의 모두 완료{c.completion_rule?.min_optional ? ` + 선택 ${c.completion_rule.min_optional}개` : ""}{c.completion_rule?.min_grade != null ? ` + 종합 성적 ${c.completion_rule.min_grade}점 이상` : ""}.</p>
      </Card>
      {edit && <FormModal title="교육과정 설정" wide initial={{ ...c, min_optional: c.completion_rule?.min_optional || 0, min_grade: c.completion_rule?.min_grade ?? null }} onClose={() => setEdit(false)}
        fields={[...CUR_FIELDS, { name: "min_optional", label: "완료에 필요한 선택 강의 수", type: "number" }, { name: "min_grade", label: "완료에 필요한 종합 성적(비우면 없음)", type: "number" }]}
        onSubmit={async (v) => { const keys = CUR_FIELDS.map((f) => f.name); const body = Object.fromEntries(keys.map((k) => [k, v[k]]));
          body.completion_rule = { required_courses: "all", min_optional: v.min_optional || 0, min_grade: v.min_grade ?? null }; await api.patch(`/api/admin/curricula/${id}`, body); reload(); }} />}
      {assign && <AssignModal target={{ curriculum_id: Number(id) }} title={c.title} onClose={() => { setAssign(false); reload(); }} />}
    </Page>
  );
}

// 강의별 학습자 의견: 만족도 분포·기록지 모아 보기(내려받기)·댓글 관리
function LearnerFeedback({ courseId, title }) {
  const fb = useAsync(() => api.get(`/api/admin/courses/${courseId}/feedback`), [courseId]);
  const [open, setOpen] = useState(null);
  const [run] = useAction();
  if (fb.loading) return <Loading />;
  if (fb.error) return <ErrorBox error={fb.error} />;
  const s = fb.data.satisfaction;
  const refl = fb.data.reflections;
  return (
    <div className="stack">
      <div className="grid c2">
        <Card title={`만족도 ${s.count}명${s.average ? ` · 평균 ${s.average}점` : ""}`}>
          {s.count ? <Distribution dist={s.distribution} count={s.count} /> : <Empty title="아직 응답이 없습니다" />}
        </Card>
        <Card title={`기록지 ${refl.length}장`} actions={refl.length > 0 && <span className="row">
          <button className="btn sm" onClick={() => run(() => download(`/api/admin/courses/${courseId}/reflections/export?format=xlsx`, `학습기록지_${title}.xlsx`))}>엑셀로 받기</button>
          <button className="btn sm" onClick={() => run(() => download(`/api/admin/courses/${courseId}/reflections/export?format=pdf`, `학습기록지_${title}.pdf`))}>PDF로 받기</button></span>}>
          {refl.length ? <DataTable rows={refl} onRowClick={setOpen} columns={[{ key: "name", label: "이름", render: (r) => r.user.name },
            { key: "dept", label: "소속", render: (r) => r.user.department || "-" },
            { key: "imp", label: "느낀 점", render: (r) => <span className="small">{(r.impressions || "").slice(0, 40)}{(r.impressions || "").length > 40 ? "…" : ""}</span> },
            { key: "at", label: "작성", render: (r) => rel(r.updated_at) }]} /> : <Empty title="아직 기록지가 없습니다" />}
        </Card>
      </div>
      <Comments courseId={courseId} />
      {open && <Modal title={`${open.user.name}의 기록지`} onClose={() => setOpen(null)}>
        <h4>느낀 점</h4><p style={{ whiteSpace: "pre-wrap" }}>{open.impressions || "(작성하지 않음)"}</p>
        <h4>앞으로 실천할 내용</h4><p style={{ whiteSpace: "pre-wrap" }}>{open.action_plan || "(작성하지 않음)"}</p>
        <p className="small muted">마지막 저장 {dt(open.updated_at)}</p></Modal>}
    </div>
  );
}

export function AssignModal({ target, title, onClose }) {
  const depts = useAsync(() => api.get("/api/admin/departments"), []);
  const [q, setQ] = useState("");
  const users = useAsync(() => (q ? api.get(`/api/admin/users${qs({ q, size: 20 })}`) : Promise.resolve({ items: [] })), [q]);
  const [sel, setSel] = useState([]);
  const [deptSel, setDeptSel] = useState([]);
  const [due, setDue] = useState("");
  const [res, setRes] = useState(null);
  const [run, busy] = useAction();
  return (
    <Modal title={`수강 배정 · ${title}`} onClose={onClose} wide footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn primary" disabled={busy || (!sel.length && !deptSel.length)} onClick={() => run(async () => setRes(await api.post("/api/admin/enrollments", { ...target, user_ids: sel.map((u) => u.id), department_ids: deptSel, due_at: due ? new Date(due).toISOString() : null })))}>배정</button></>}>
      {res && <div className="alert good">새로 배정 {res.created}명 · 이미 배정 {res.skipped}명{res.denied ? ` · 권한 밖 ${res.denied}명` : ""}. 배정 알림을 보냈습니다.</div>}
      <div className="grid c2">
        <div><b>부서 단위(하위 부서 포함)</b>{(depts.data?.items || []).map((d) => <label key={d.id} className="check" style={{ display: "flex" }}><input type="checkbox" checked={deptSel.includes(d.id)}
          onChange={(e) => setDeptSel(e.target.checked ? [...deptSel, d.id] : deptSel.filter((x) => x !== d.id))} />{d.name} <span className="muted small">({d.members}명)</span></label>)}</div>
        <div><b>개인</b><input className="input" placeholder="이름·아이디 검색" value={q} onChange={(e) => setQ(e.target.value)} aria-label="사용자 검색" />
          {(users.data?.items || []).map((u) => <label key={u.id} className="check" style={{ display: "flex" }}><input type="checkbox" checked={sel.some((x) => x.id === u.id)}
            onChange={(e) => setSel(e.target.checked ? [...sel, u] : sel.filter((x) => x.id !== u.id))} />{u.name} <span className="muted small">{u.department}</span></label>)}
          {sel.length > 0 && <p className="small">선택: {sel.map((u) => u.name).join(", ")}</p>}</div>
      </div>
      <label className="field"><span>마감(비우면 교육과정 기본값)</span><input type="datetime-local" className="input" value={due} onChange={(e) => setDue(e.target.value)} style={{ maxWidth: 260 }} /></label>
    </Modal>
  );
}

export function Enrollments({ courseId, actions }) {
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const depts = useAsync(() => api.get("/api/admin/departments"), []);
  const list = usePagedList((f) => api.get(`/api/admin/enrollments${qs({ ...f, course_id: courseId || "", size: 30 })}`),
    { curriculum_id: "", status: "", department_id: "", q: "", inactive_days: "", due_within_days: "", min_progress: "", max_progress: "" });
  const [edit, setEdit] = useState(null);
  const f = list.filters;
  const set = (k) => (e) => list.setFilters({ ...f, [k]: e.target.value });
  return (
    <Page title={courseId ? "수강생" : "수강 현황"} actions={actions}>
      <div className="toolbar">
        <input className="input grow" placeholder="이름·아이디" value={f.q} onChange={set("q")} aria-label="검색" />
        {!courseId && <select className="input" value={f.curriculum_id} onChange={set("curriculum_id")} aria-label="교육과정"><option value="">모든 교육과정</option>{(curs.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select>}
        <select className="input" value={f.department_id} onChange={set("department_id")} aria-label="부서"><option value="">모든 부서</option>{(depts.data?.items || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
        <select className="input" value={f.status} onChange={set("status")} aria-label="상태"><option value="">모든 상태</option>{[["not_started", "미수강"], ["in_progress", "수강 중"], ["completed", "완료"], ["expired", "만료"], ["canceled", "배정 취소"]].map(([s, l]) => <option key={s} value={s}>{l}</option>)}</select>
        <select className="input" value={f.max_progress} onChange={set("max_progress")} aria-label="진행률"><option value="">진행률 전체</option><option value="0.25">25% 이하</option><option value="0.5">50% 이하</option><option value="0.99">미완료</option></select>
        <select className="input" value={f.inactive_days} onChange={set("inactive_days")} aria-label="미학습"><option value="">최근 학습 전체</option>{[3, 7, 14].map((d) => <option key={d} value={d}>{d}일 이상 학습 없음</option>)}</select>
        <select className="input" value={f.due_within_days} onChange={set("due_within_days")} aria-label="마감"><option value="">마감 전체</option>{[1, 3, 7].map((d) => <option key={d} value={d}>{d}일 안 마감</option>)}<option value="0">마감 지남</option></select>
      </div>
      <DataTable rows={list.data?.items} columns={[{ key: "user", label: "이름", render: (r) => <Link to={`/admin/users/${r.user.id}`}>{r.user.name}</Link> }, { key: "login", label: "아이디", render: (r) => r.user.login_id },
        { key: "dept", label: "부서", render: (r) => r.user.department || "-" }, { key: "title", label: "교육" }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> },
        { key: "progress", label: "진행", render: (r) => <Progress value={r.progress} /> }, { key: "last", label: "최근 학습", render: (r) => rel(r.last_activity_at) },
        { key: "due", label: "마감", render: (r) => dt(r.due_at, false) }, { key: "act", label: "", render: (r) => <button className="btn sm" onClick={() => setEdit(r)}>변경</button> }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {edit && <FormModal title={`${edit.user.name} · ${edit.title}`} initial={{ due_at: edit.due_at, status: edit.status }} onClose={() => setEdit(null)}
        onSubmit={async (v) => { await api.patch(`/api/admin/enrollments/${edit.id}`, v); list.reload(); }}
        fields={[{ name: "due_at", label: "마감", type: "datetime" }, { name: "status", label: "상태", type: "select", placeholder: false,
          options: [["not_started", "미수강"], ["in_progress", "수강 중"], ["completed", "완료(기록 수정 권한)"], ["expired", "만료"], ["canceled", "배정 취소"]] },
          { name: "reason", label: "변경 사유(감사 기록)", full: true }]} />}
    </Page>
  );
}
