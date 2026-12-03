// 관리자: 영상 업로드(조각·이어 올리기), 변환 상태, 자막(올리기·편집·AI 자동 생성·번역), 챕터, 영상 퀴즈, AI 요약.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, cleanQuestion, DataTable, Empty, ErrorBox, FormModal, Loading, Modal, Page, Pager, Progress, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download, qs, withTenant } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { bytes, dt, hms, rel } from "../../lib/format";
import { VideoHeatmap } from "./Dashboard";

const RESUME_KEY = "lms_uploads";
const saveResume = (file, uid) => { try { const m = JSON.parse(localStorage.getItem(RESUME_KEY) || "{}"); m[`${file.name}:${file.size}`] = uid; localStorage.setItem(RESUME_KEY, JSON.stringify(m)); } catch { /* */ } };
const findResume = (file) => { try { return JSON.parse(localStorage.getItem(RESUME_KEY) || "{}")[`${file.name}:${file.size}`]; } catch { return null; } };
const dropResume = (file) => { try { const m = JSON.parse(localStorage.getItem(RESUME_KEY) || "{}"); delete m[`${file.name}:${file.size}`]; localStorage.setItem(RESUME_KEY, JSON.stringify(m)); } catch { /* */ } };

// 큰 영상을 조각으로 나눠 올린다. 끊기면 서버가 받은 위치부터 이어서 올린다(같은 파일을 다시 고르면 자동으로 이어짐).
// 차시 칸을 여러 개 만들어 칸마다 영상 파일을 넣고, 올리기 한 번으로 칸 순서대로 차시가 붙는다.
// courseId 를 주면 그 강의 뒤쪽 차시로 바로 넣는다(강의 화면의 '영상 올려 차시 추가').
// videoId 를 주면 기존 영상 파일만 바꾼다(강의 배치 없음, 한 개).
const nameOf = (f) => f.name.replace(/\.[^.]+$/, "");

async function sendFile(file, title, videoId, signal, onProgress, onNote) {
  let uid = findResume(file);
  let off = 0, chunk = 8 * 1024 * 1024;
  if (uid) {
    try {
      const st = await api.get(`/api/admin/uploads/${uid}`);
      if (st.status !== "open") uid = null; else { off = st.received; if (off) onNote(`${file.name}: ${bytes(off)}부터 이어서 올립니다.`); }
    } catch { uid = null; }
  }
  if (!uid) {
    const r = await api.post("/api/admin/uploads", { filename: file.name, size: file.size, mime: file.type, title, video_id: videoId || null });
    uid = r.uid;
    chunk = r.chunk_size;
    saveResume(file, uid);
  }
  let fails = 0;
  while (off < file.size) {
    try {
      const r = await api.put(`/api/admin/uploads/${uid}?offset=${off}`, file.slice(off, off + chunk), { signal });
      off = r.received;
      fails = 0;
      onProgress(off);
    } catch (e) {
      if (e.name === "AbortError") throw e;
      if (e.code === "offset_mismatch") { off = e.details.received; continue; }
      if (++fails > 5) throw e;
      onNote(`연결이 불안정합니다. ${fails}번째 다시 시도…`);
      await new Promise((r) => setTimeout(r, 1500 * fails));
    }
  }
  return uid;
}

let rowSeq = 0;
// placed: 영상이 차시로 붙은 결과 { course_id, lesson_id } — 자료를 올리다 끊겨도 영상을 다시 올리지 않게
const emptyRow = () => ({ key: `row${++rowSeq}`, file: null, title: "", sent: 0, state: "wait", materials: [], matDone: 0, placed: null });
const MATERIAL_ACCEPT = ".pdf,.ppt,.pptx,.doc,.docx,.xls,.xlsx,.hwp,.hwpx,.png,.jpg,.jpeg,.gif,.webp,.zip,.txt,.csv,.md";

// 차시 칸 하나: 이름 + 그 칸의 영상 파일 + (선택) 첨부 자료
function LessonSlot({ row, no, label, locked, single, allowMaterials, onChange, onRemove, onMove, first, last }) {
  const input = useRef(null);
  const matInput = useRef(null);
  const badge = { wait: null, up: ["올리는 중", "info"], done: ["완료", "good"], error: ["실패", "bad"] }[row.state];
  const editable = !locked && row.state !== "done";
  return (
    <li className={row.file ? "" : "empty"}>
      <span className="upload-no">{label}</span>
      <div className="grow">
        {!single && <input className="input" value={row.title} disabled={!editable} placeholder={row.file ? nameOf(row.file) : `${no}차시 이름`}
          onChange={(e) => onChange({ title: e.target.value })} aria-label={`${label} 이름`} />}
        <div className="row" style={{ marginTop: single ? 0 : 6, gap: 6, flexWrap: "nowrap" }}>
          <input ref={input} type="file" hidden accept="video/mp4,video/quicktime,video/webm,video/x-matroska,.mkv,.avi,.m4v"
            onChange={(e) => { const f = e.target.files[0]; if (f) onChange({ file: f, sent: 0, state: "wait" }); e.target.value = ""; }} />
          <button type="button" className="btn sm" disabled={!editable} onClick={() => input.current?.click()}>{row.file ? "파일 바꾸기" : "파일 선택"}</button>
          <span className="small muted file-name">
            {row.file ? <>{row.file.name} · {bytes(row.file.size)}
              {row.state === "up" && ` · ${Math.floor((row.sent / row.file.size) * 100)}%`}
              {row.state === "wait" && findResume(row.file) && " · 이어 올릴 수 있음"}</> : "영상 파일을 넣어 주세요"}
          </span>
        </div>
        {allowMaterials && (
          <div className="row" style={{ marginTop: 6, gap: 6, alignItems: "flex-start" }}>
            <input ref={matInput} type="file" hidden multiple accept={MATERIAL_ACCEPT}
              onChange={(e) => { const add = [...e.target.files]; if (add.length) onChange({ materials: [...row.materials, ...add] }); e.target.value = ""; }} />
            <button type="button" className="btn ghost sm" disabled={!editable} onClick={() => matInput.current?.click()}>📎 자료 첨부(선택)</button>
            {row.materials.length > 0 && <span className="mat-chips">
              {row.materials.map((m, i) => (
                <span key={i} className={`badge ${i < row.matDone ? "good" : ""}`} title={`${m.name} · ${bytes(m.size)}`}>
                  {i < row.matDone ? "✓ " : ""}{m.name}
                  {editable && i >= row.matDone && <button type="button" className="chip-x" aria-label={`${m.name} 빼기`}
                    onClick={() => onChange({ materials: row.materials.filter((_, j) => j !== i) })}>✕</button>}
                </span>
              ))}
            </span>}
          </div>
        )}
      </div>
      {badge && <span className={`badge ${badge[1]}`}>{badge[0]}</span>}
      {!single && editable && <span className="row" style={{ gap: 2, flexWrap: "nowrap" }}>
        <button type="button" className="btn ghost sm" disabled={first} onClick={() => onMove(-1)} aria-label="위로">↑</button>
        <button type="button" className="btn ghost sm" disabled={last} onClick={() => onMove(1)} aria-label="아래로">↓</button>
        <button type="button" className="btn ghost sm" disabled={first && last} onClick={onRemove} aria-label="이 칸 지우기">✕</button>
      </span>}
    </li>
  );
}

export function Uploader({ videoId, courseId, coursePublished, lessonCount = 0, onDone }) {
  const { can } = useAuth();
  const [rows, setRows] = useState(() => [emptyRow()]);   // 차시 칸들 { key, file, title, sent, state: wait|up|done|error }
  // 어디에 쓸지: new(새 강의) | <강의 번호>(기존 강의) | ""(영상만 보관)
  const [where, setWhere] = useState(courseId ? String(courseId) : (videoId ? "" : (can("course.manage") ? "new" : "")));
  const [courseTitle, setCourseTitle] = useState("");
  const [visibility, setVisibility] = useState("tenant");
  const [publish, setPublish] = useState(can("course.manage"));
  const courses = useAsync(() => (videoId || courseId ? Promise.resolve(null) : api.get("/api/admin/courses?size=100").catch(() => ({ items: [] }))), []);
  const picked = (courses.data?.items || []).find((c) => String(c.id) === where);
  const alreadyPublic = courseId ? coursePublished : picked?.status === "published";
  const [msg, setMsg] = useState(null);
  const [state, setState] = useState("idle");   // idle|uploading|paused|error|done
  const abort = useRef(null);
  const madeCourse = useRef(null);   // 첫 파일로 만든 새 강의(일시 중지 뒤 이어 올려도 강의가 둘이 되지 않게)
  const busy = state === "uploading" || state === "done";
  const startNo = courseId ? lessonCount : (picked ? picked.lesson_count : 0);
  const single = !!videoId;
  const missing = rows.findIndex((r) => !r.file);
  const needCourseName = where === "new" && rows.length > 1 && !courseTitle.trim() && !madeCourse.current;

  const patch = (key, p) => setRows((cur) => cur.map((r) => (r.key === key ? { ...r, ...p } : r)));
  const move = (idx, d) => setRows((cur) => { const n = [...cur]; [n[idx], n[idx + d]] = [n[idx + d], n[idx]]; return n; });

  const start = async () => {
    setState("uploading");
    setMsg(null);
    const ctl = new AbortController();
    abort.current = ctl;
    let last = null;
    let mats = 0;
    const todo = rows.filter((r) => r.state !== "done");
    try {
      for (const [n, it] of todo.entries()) {
        patch(it.key, { state: "up" });
        const title = it.title.trim() || nameOf(it.file);
        let placed = it.placed;
        if (!placed) {
          const uid = await sendFile(it.file, title, videoId, ctl.signal, (sent) => patch(it.key, { sent }), setMsg);
          const target = madeCourse.current || (where && where !== "new" ? Number(where) : null);
          const place = videoId || !where ? {} : {
            course_id: target,
            new_course_title: target ? null : (courseTitle.trim() || title),
            visibility, lesson_title: title,
            // 마지막 칸까지 다 붙은 뒤에 공개한다(올리는 도중 반쯤 빈 강의가 보이지 않게)
            publish: n === todo.length - 1 && !alreadyPublic && publish,
          };
          placed = await api.post(`/api/admin/uploads/${uid}/complete`, { title, ...place });
          if (placed.course_id) madeCourse.current = placed.course_id;
          dropResume(it.file);
          patch(it.key, { placed, sent: it.file.size });
        }
        last = placed;
        // 이 차시의 첨부 자료(선택) — 차시에 묶어 올린다
        if (placed.course_id && it.materials.length > it.matDone) {
          for (let i = it.matDone; i < it.materials.length; i++) {
            setMsg(`${title}: 자료 ${it.materials[i].name} 올리는 중…`);
            const fd = new FormData();
            fd.append("file", it.materials[i]);
            fd.append("lesson_id", String(placed.lesson_id));
            await api.post(`/api/admin/courses/${placed.course_id}/materials`, fd, { signal: ctl.signal });
            patch(it.key, { matDone: i + 1 });
            mats += 1;
          }
          setMsg(null);
        }
        patch(it.key, { state: "done" });
      }
      setState("done");
      const pub = last?.course_status === "published";
      setMsg(last?.course_id
        ? `${todo.length}개 차시${mats ? `와 자료 ${mats}개` : ""}를 강의에 넣었습니다${pub ? "(공개됨)" : "(비공개)"}. 화질별 변환이 끝나는 대로 학습자가 볼 수 있습니다.`
        : "업로드 완료. 서버에서 화질별로 변환합니다.");
      onDone?.(last?.video, last);
    } catch (e) {
      setRows((cur) => cur.map((r) => (r.state === "up" ? { ...r, state: e.name === "AbortError" ? "wait" : "error" } : r)));
      setState(e.name === "AbortError" ? "paused" : "error");
      setMsg(e.name === "AbortError" ? "일시 중지했습니다. '이어서 올리기'로 남은 칸을 계속 올립니다." : e.message);
    }
  };
  const cancelAll = async () => {
    abort.current?.abort();
    for (const r of rows.filter((x) => x.file && x.state !== "done")) {
      const uid = findResume(r.file);
      if (uid) await api.del(`/api/admin/uploads/${uid}`).catch(() => {});
      dropResume(r.file);
    }
    setRows((cur) => cur.map((r) => (r.state === "done" ? r : { ...r, sent: 0, state: "wait" })));
    setState("idle");
    setMsg("올리던 것을 취소했습니다. 칸은 그대로 남아 있습니다.");
  };
  const total = rows.reduce((a, r) => a + (r.file?.size || 0), 0);
  const sent = rows.reduce((a, r) => a + r.sent, 0);
  const doneCount = rows.filter((r) => r.state === "done").length;
  const label = (idx) => (single ? "새 파일" : where ? `${startNo + idx + 1}차시` : `영상 ${idx + 1}`);

  return (
    <div className="stack">
      {!videoId && (
        <fieldset className="stack" disabled={busy || doneCount > 0} style={{ border: 0, padding: 0, margin: 0 }}>
          {!courseId && (
            <label className="field"><span>어느 강의에 넣을까요?</span>
              <select className="input" value={where} onChange={(e) => setWhere(e.target.value)}>
                {can("course.manage") && <option value="new">새 강의 만들기</option>}
                {(courses.data?.items || []).map((c) => <option key={c.id} value={c.id}>{c.title} ({c.lesson_count}차시{c.status === "published" ? "·공개" : ""}) 뒤에 이어 붙이기</option>)}
                <option value="">강의에 넣지 않기(영상만 보관)</option>
              </select></label>
          )}
          {where === "new" && <>
            <label className="field"><span>새 강의 이름</span>
              <input className="input" placeholder={rows.length === 1 ? (rows[0].title || (rows[0].file ? nameOf(rows[0].file) : "예: 2026 산업안전 교육")) : "예: 2026 산업안전 교육"}
                value={courseTitle} onChange={(e) => setCourseTitle(e.target.value)} /></label>
            <label className="field"><span>누가 볼 수 있나요?</span>
              <select className="input" value={visibility} onChange={(e) => setVisibility(e.target.value)}>
                <option value="tenant">기관의 모든 학습자(누구나 신청)</option><option value="assigned">배정한 사람만</option></select></label>
          </>}
        </fieldset>
      )}

      {!single && <div className="field" style={{ marginBottom: 0 }}><span>{where ? "차시" : "영상"}</span></div>}
      <ol className="upload-list">
        {rows.map((r, idx) => (
          <LessonSlot key={r.key} row={r} no={startNo + idx + 1} label={label(idx)} locked={busy} single={single} allowMaterials={!single && !!where}
            first={idx === 0} last={idx === rows.length - 1}
            onChange={(p) => patch(r.key, p)} onMove={(d) => move(idx, d)}
            onRemove={() => setRows((cur) => cur.filter((x) => x.key !== r.key))} />
        ))}
      </ol>
      {!single && !busy && <button type="button" className="btn block" onClick={() => setRows((cur) => [...cur, emptyRow()])}>+ {where ? "차시" : "영상"} 추가</button>}

      {!videoId && where && can("course.manage") && !alreadyPublic && (
        <label className="check"><input type="checkbox" checked={publish} disabled={busy || doneCount > 0} onChange={(e) => setPublish(e.target.checked)} />
          {" "}{where === "new" ? "다 올리면 바로 학습자에게 공개" : "다 올리면 이 강의도 공개"}(변환이 끝나는 대로 볼 수 있음)</label>
      )}

      {state !== "idle" && total > 0 && <Progress value={sent / total} label={`전체 ${doneCount}/${rows.length}개`} />}
      {msg && <div className={`alert ${state === "error" ? "bad" : "info"}`}>{msg}</div>}
      <div className="row">
        {state === "uploading" ? <button className="btn" onClick={() => abort.current?.abort()}>일시 중지</button>
          : <button className="btn primary" disabled={missing >= 0 || state === "done" || needCourseName} onClick={start}>
            {state === "paused" || state === "error" ? "이어서 올리기" : rows.length > 1 ? `${rows.length}개 한 번에 올리기` : "올리기"}</button>}
        {rows.some((r) => r.file && r.state !== "done") && (state === "uploading" || state === "paused" || state === "error") && <button className="btn danger" onClick={cancelAll}>업로드 취소</button>}
        {missing >= 0 && rows.some((r) => r.file) && <span className="small muted">{label(missing)}에 영상 파일을 넣어 주세요.</span>}
        {missing < 0 && needCourseName && <span className="small muted">새 강의 이름을 넣어 주세요.</span>}
      </div>
    </div>
  );
}

export function Videos() {
  const nav = useNavigate();
  const list = usePagedList((f) => api.get(`/api/admin/videos${qs({ ...f, size: 30 })}`), { q: "", status: "" });
  const [up, setUp] = useState(false);
  useEffect(() => {
    if (!list.data?.items.some((v) => v.status === "processing")) return undefined;
    const t = setTimeout(list.reload, 5000);
    return () => clearTimeout(t);
  }, [list.data]); // eslint-disable-line
  return (
    <Page title="영상·자막" actions={<button className="btn primary" onClick={() => setUp(true)}>영상 올리기</button>}>
      <div className="toolbar"><input className="input grow" placeholder="영상 검색" value={list.filters.q} onChange={(e) => list.setFilters({ ...list.filters, q: e.target.value })} aria-label="검색" />
        <select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태">
          <option value="">모든 상태</option><option value="ready">준비됨</option><option value="processing">변환 중</option><option value="failed">실패</option></select></div>
      <DataTable rows={list.data?.items} onRowClick={(r) => nav(`/admin/videos/${r.id}`)} columns={[
        { key: "thumb", label: "", render: (r) => (r.thumbnail_url ? <img src={withTenant(r.thumbnail_url)} alt="" style={{ width: 80, borderRadius: 6 }} /> : null) },
        { key: "title", label: "제목" }, { key: "status", label: "상태", render: (r) => <Status value={r.status} /> }, { key: "duration", label: "길이", render: (r) => hms(r.duration) },
        { key: "res", label: "화질", render: (r) => (r.renditions || []).map((x) => `${x.height}p`).join(" · ") || "-" },
        { key: "size", label: "원본", num: true, render: (r) => bytes(r.original_size) }, { key: "created_at", label: "올린 날", render: (r) => rel(r.created_at) }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {up && <Modal title="영상 올리기" onClose={() => { setUp(false); list.reload(); }}>
        <Uploader onDone={(v, r) => { setUp(false); nav(r?.course_id ? `/admin/courses/${r.course_id}` : `/admin/videos/${v.id}`); }} />
        <p className="small muted" style={{ marginTop: 10 }}>파일은 8MB 조각으로 나눠 보냅니다. 창을 닫거나 연결이 끊겨도 같은 파일을 다시 고르면 이어서 올립니다.</p></Modal>}
    </Page>
  );
}

export function VideoDetail() {
  const { id } = useParams();
  const { data: v, loading, error, reload } = useAsync(() => api.get(`/api/admin/videos/${id}`), [id]);
  const [tab, setTab] = useState("subs");
  const [run] = useAction();
  const [replace, setReplace] = useState(false);
  useEffect(() => {
    if (!v || !(v.status === "processing" || v.jobs.some((j) => ["queued", "running"].includes(j.status)))) return undefined;
    const t = setTimeout(reload, 4000);
    return () => clearTimeout(t);
  }, [v]); // eslint-disable-line
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  return (
    <Page title={v.title} desc={<><Status value={v.status} /> {hms(v.duration)} · {v.width}×{v.height} · {(v.renditions || []).map((r) => `${r.height}p`).join(", ")}</>}
      actions={<><button className="btn" onClick={() => setReplace(true)}>원본 교체</button><button className="btn" onClick={() => run(async () => { await api.post(`/api/admin/videos/${id}/reprocess`); reload(); }, "다시 변환합니다.")}>다시 변환</button></>}>
      {v.error && <div className="alert bad">{v.error}</div>}
      {v.lessons.length > 0 && <p className="small">쓰는 곳: {v.lessons.map((l) => <Link key={l.id} to={`/admin/courses/${l.course_id}`} style={{ marginRight: 8 }}>{l.title}</Link>)}</p>}
      <Tabs value={tab} onChange={setTab} tabs={[["subs", "자막"], ["chapters", "챕터"], ["quiz", "영상 퀴즈"], ["summary", "AI 요약·목차"], ["jobs", "처리 작업"], ["heat", "히트맵"]]} />
      {tab === "subs" && <Subtitles v={v} reload={reload} />}
      {tab === "chapters" && <Chapters v={v} reload={reload} />}
      {tab === "quiz" && <Quizzes v={v} reload={reload} />}
      {tab === "summary" && <SummaryEditor v={v} reload={reload} />}
      {tab === "jobs" && <Card><DataTable rows={v.jobs} columns={[{ key: "kind", label: "작업" }, { key: "status", label: "상태", render: (j) => <Status value={j.status} /> },
        { key: "progress", label: "진행", render: (j) => <Progress value={j.progress} /> }, { key: "attempts", label: "시도", num: true }, { key: "error", label: "오류", render: (j) => <span className="small">{j.error}</span> },
        { key: "created_at", label: "시작", render: (j) => dt(j.created_at) }]} /></Card>}
      {tab === "heat" && <Card><VideoHeatmap videoId={id} /></Card>}
      {replace && <Modal title="원본 교체" onClose={() => setReplace(false)}><Uploader videoId={Number(id)} onDone={() => { setReplace(false); reload(); }} /></Modal>}
    </Page>
  );
}

function Subtitles({ v, reload }) {
  const [run, busy] = useAction();
  const [edit, setEdit] = useState(null);
  const upload = (e) => {
    e.preventDefault();
    run(async () => { await api.post(`/api/admin/videos/${v.id}/subtitles`, new FormData(e.target)); e.target.reset(); reload(); }, "자막을 올렸습니다.");
  };
  return (
    <Card title="자막">
      <DataTable rows={v.subtitles} columns={[{ key: "label", label: "자막" }, { key: "lang", label: "언어" },
        { key: "source", label: "출처", render: (s) => ({ manual: "직접", ai_stt: "AI 음성 인식", ai_translate: "AI 번역" }[s.source]) },
        { key: "status", label: "상태", render: (s) => s.status === "draft" ? <span className="badge warn">검토 필요(학습자 미공개)</span> : <Status value={s.status} /> },
        { key: "cue_count", label: "줄", num: true },
        { key: "act", label: "", render: (s) => <span className="row"><button className="btn sm" onClick={() => setEdit(s)}>편집</button>
          <button className="btn sm" onClick={() => run(() => download(`/api/admin/subtitles/${s.id}/download?fmt=srt`, `${s.lang}.srt`))}>SRT</button>
          <TranslateBtn s={s} reload={reload} />
          <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/subtitles/${s.id}`); reload(); })}>삭제</button></span> }]} empty="자막이 없습니다" />
      <hr />
      <form className="row" onSubmit={upload}>
        <input name="lang" className="input" style={{ width: 80 }} placeholder="ko" required aria-label="언어 코드" defaultValue="ko" />
        <input name="label" className="input" style={{ width: 140 }} placeholder="한국어" required aria-label="표시 이름" defaultValue="한국어" />
        <input name="file" type="file" accept=".srt,.vtt" required aria-label="자막 파일" /><button className="btn" disabled={busy}>SRT/VTT 올리기</button>
      </form>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn" onClick={() => run(async () => { await api.post(`/api/admin/videos/${v.id}/stt`, { lang: "ko" }); reload(); }, "음성 인식을 작업 큐에 넣었습니다.")}>AI 자동 자막 만들기</button>
        <span className="small muted">영상을 10분 단위로 나눠 음성 인식하고, 결과는 '검토 필요' 상태로 들어옵니다(OpenAI 음성 인식 키 필요).</span>
      </div>
      {edit && <CueEditor sub={edit} onClose={() => { setEdit(null); reload(); }} />}
    </Card>
  );
}

function TranslateBtn({ s, reload }) {
  const [run] = useAction();
  return <button className="btn sm" onClick={() => { const t = prompt("번역할 언어 코드(예: en, ja, zh, vi)", "en"); if (t) run(async () => { await api.post(`/api/admin/subtitles/${s.id}/translate`, { target: t, label: `${t}(번역)` }); reload(); }, "번역 작업을 넣었습니다."); }}>번역</button>;
}

function CueEditor({ sub, onClose }) {
  const { data, loading } = useAsync(() => api.get(`/api/admin/subtitles/${sub.id}`), [sub.id]);
  const [cues, setCues] = useState(null);
  const [run, busy] = useAction();
  const list = cues || data?.cues || [];
  const set = (i, k, val) => { const c = [...list]; c[i] = { ...c[i], [k]: k === "text" ? val : Number(val) }; setCues(c); };
  return (
    <Modal title={`자막 편집 · ${sub.label}`} wide onClose={onClose} footer={<><button className="btn" onClick={onClose}>닫기</button>
      <button className="btn" disabled={busy} onClick={() => run(() => api.patch(`/api/admin/subtitles/${sub.id}`, { cues: list }), "저장했습니다.")}>저장</button>
      <button className="btn primary" disabled={busy} onClick={() => run(async () => { await api.patch(`/api/admin/subtitles/${sub.id}`, { cues: list, status: "ready" }); onClose(); }, "검토 완료 — 학습자에게 공개했습니다.")}>저장하고 공개</button></>}>
      {loading ? <Loading /> : <div className="stack" style={{ maxHeight: "60vh", overflow: "auto" }}>{list.map((c, i) => (
        <div key={i} className="row"><input className="input mono" style={{ width: 90 }} type="number" step="0.1" value={c.start} onChange={(e) => set(i, "start", e.target.value)} aria-label="시작(초)" />
          <input className="input mono" style={{ width: 90 }} type="number" step="0.1" value={c.end} onChange={(e) => set(i, "end", e.target.value)} aria-label="끝(초)" />
          <input className="input" style={{ flex: 1 }} value={c.text} onChange={(e) => set(i, "text", e.target.value)} aria-label="자막 내용" />
          <button className="btn ghost sm" onClick={() => setCues(list.filter((_, j) => j !== i))} aria-label="줄 삭제">✕</button></div>))}
        <button className="btn sm" onClick={() => setCues([...list, { start: list.at(-1)?.end || 0, end: (list.at(-1)?.end || 0) + 3, text: "" }])}>줄 추가</button></div>}
    </Modal>
  );
}

function Chapters({ v, reload }) {
  const [form, setForm] = useState(null);
  const [run] = useAction();
  return (
    <Card title="챕터(영상 목차)" actions={<button className="btn primary sm" onClick={() => setForm({ start: 0 })}>챕터 추가</button>}>
      <DataTable rows={v.chapters} columns={[{ key: "start", label: "시작", render: (c) => hms(c.start) }, { key: "end", label: "끝", render: (c) => hms(c.end) },
        { key: "title", label: "제목" }, { key: "required", label: "필수 시청", render: (c) => (c.required ? <span className="badge warn">필수</span> : "") },
        { key: "source", label: "출처", render: (c) => (c.source === "ai" ? "AI" : "직접") },
        { key: "act", label: "", render: (c) => <span className="row"><button className="btn sm" onClick={() => setForm(c)}>수정</button>
          <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/chapters/${c.id}`); reload(); })}>삭제</button></span> }]} empty="챕터가 없습니다" />
      {form && <FormModal title="챕터" initial={form} onClose={() => setForm(null)} onSubmit={async (x) => { const body = { start: x.start, end: x.end, title: x.title, summary: x.summary, required: !!x.required };
        if (form.id) await api.patch(`/api/admin/chapters/${form.id}`, body); else await api.post(`/api/admin/videos/${v.id}/chapters`, body); reload(); }}
        fields={[{ name: "title", label: "제목", required: true, full: true }, { name: "start", label: "시작(초)", type: "number", required: true }, { name: "end", label: "끝(초)", type: "number" },
          { name: "summary", label: "요약", type: "textarea", full: true }, { name: "required", label: "필수 시청 챕터(완료 기준이 '필수 챕터'일 때)", type: "checkbox" }]} />}
    </Card>
  );
}

function Quizzes({ v, reload }) {
  const [form, setForm] = useState(null);
  const [run] = useAction();
  return (
    <Card title="영상 중간 퀴즈" actions={<button className="btn primary sm" onClick={() => setForm({ qtype: "ox", at: 0, options: [], answer: [] })}>퀴즈 추가</button>}>
      <DataTable rows={v.quizzes} columns={[{ key: "at", label: "시각", render: (q) => hms(q.at) }, { key: "prompt", label: "문제" }, { key: "qtype", label: "유형" },
        { key: "must_pass", label: "통과 필수", render: (q) => (q.must_pass ? <span className="badge warn">필수</span> : "") },
        { key: "act", label: "", render: (q) => <span className="row"><button className="btn sm" onClick={() => setForm(q)}>수정</button>
          <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/video-quizzes/${q.id}`); reload(); })}>삭제</button></span> }]} empty="퀴즈가 없습니다" />
      {form && <FormModal title="영상 퀴즈" initial={form} onClose={() => setForm(null)} onSubmit={async (x) => {
        const c = cleanQuestion(x);
        const body = { at: x.at, qtype: x.qtype, prompt: x.prompt, options: c.options, answer: c.answer, explanation: x.explanation, must_pass: !!x.must_pass };
        if (form.id) await api.patch(`/api/admin/video-quizzes/${form.id}`, body); else await api.post(`/api/admin/videos/${v.id}/quizzes`, body); reload(); }}
        fields={[{ name: "at", label: "나올 시각(초)", type: "number", required: true }, { name: "qtype", label: "유형", type: "select", placeholder: false, options: [["ox", "OX"], ["single", "객관식"], ["multi", "복수 선택"], ["short", "단답형"]] },
          { name: "prompt", label: "문제", type: "textarea", required: true, full: true },
          { name: "answer", label: "보기·정답", type: "answer", full: true },
          { name: "explanation", label: "해설", type: "textarea", full: true }, { name: "must_pass", label: "맞혀야 이어보기·완료 인정", type: "checkbox" }]} />}
    </Card>
  );
}

function SummaryEditor({ v, reload }) {
  const s = v.summary;
  const [run, busy] = useAction();
  const [text, setText] = useState(null);
  return (
    <Card title="AI 요약 노트·자동 목차" actions={<button className="btn" disabled={busy} onClick={() => run(async () => { await api.post(`/api/admin/videos/${v.id}/summary`); reload(); }, "요약 작업을 넣었습니다. 잠시 후 새로 고침 하세요.")}>{s ? "다시 만들기" : "자막으로 요약 만들기"}</button>}>
      {!s ? <Empty title="요약이 없습니다">자막이 있어야 만들 수 있습니다. 만든 요약은 검토 후 공개해야 학습자에게 보입니다.</Empty> : <div className="stack">
        <div className="row">{s.status === "published" ? <span className="badge good">✓ 공개됨</span> : <span className="badge warn">초안 — 검토 후 공개</span>} <span className="muted small">{s.model} · {dt(s.updated_at)}</span></div>
        <textarea className="input" rows={6} value={text ?? s.summary} onChange={(e) => setText(e.target.value)} aria-label="요약" />
        {s.key_points?.length > 0 && <><b>핵심</b><ul>{s.key_points.map((k, i) => <li key={i}>{k}</li>)}</ul></>}
        {s.timeline?.length > 0 && <><b>시간대별 목차</b><ul>{s.timeline.map((t, i) => <li key={i}><span className="mono">{hms(t.start)}</span> {t.title} — <span className="muted">{t.summary}</span></li>)}</ul></>}
        {s.terms?.length > 0 && <><b>용어</b><ul>{s.terms.map((t, i) => <li key={i}><b>{t.term}</b>: {t.definition}</li>)}</ul></>}
        {s.difficulty?.level && <p className="small">난이도 분석: {s.difficulty.level} · 예상 {s.difficulty.estimated_minutes}분 · 선수 지식 {(s.difficulty.prerequisites || []).join(", ") || "-"} — {s.difficulty.reason}</p>}
        <div className="row">
          <button className="btn" onClick={() => run(async () => { await api.patch(`/api/admin/summaries/${s.id}`, { summary: text ?? s.summary }); reload(); }, "저장했습니다.")}>저장</button>
          <button className="btn primary" onClick={() => run(async () => { await api.patch(`/api/admin/summaries/${s.id}`, { summary: text ?? s.summary, status: "published" }); reload(); }, "공개했습니다.")}>검토 완료·공개</button>
          <button className="btn" onClick={() => run(async () => { const r = await api.post(`/api/admin/summaries/${s.id}/import-chapters`); reload(); return r; }, "시간대별 목차를 챕터로 옮겼습니다.")}>목차를 챕터로</button>
        </div></div>}
    </Card>
  );
}
