// 관리자: 영상 업로드(조각·이어 올리기), 변환 상태, 자막(올리기·편집·AI 자동 생성·번역), 챕터, 영상 퀴즈, AI 요약.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, DataTable, Empty, ErrorBox, FormModal, Loading, Modal, Page, Pager, Progress, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download, qs, withTenant } from "../../lib/api";
import { bytes, dt, hms, rel } from "../../lib/format";
import { VideoHeatmap } from "./Dashboard";

const RESUME_KEY = "lms_uploads";
const saveResume = (file, uid) => { try { const m = JSON.parse(localStorage.getItem(RESUME_KEY) || "{}"); m[`${file.name}:${file.size}`] = uid; localStorage.setItem(RESUME_KEY, JSON.stringify(m)); } catch { /* */ } };
const findResume = (file) => { try { return JSON.parse(localStorage.getItem(RESUME_KEY) || "{}")[`${file.name}:${file.size}`]; } catch { return null; } };
const dropResume = (file) => { try { const m = JSON.parse(localStorage.getItem(RESUME_KEY) || "{}"); delete m[`${file.name}:${file.size}`]; localStorage.setItem(RESUME_KEY, JSON.stringify(m)); } catch { /* */ } };

// 큰 영상을 조각으로 나눠 올린다. 끊기면 서버가 받은 위치부터 이어서 올린다(같은 파일을 다시 고르면 자동으로 이어짐).
function Uploader({ videoId, onDone }) {
  const [file, setFile] = useState(null);
  const [title, setTitle] = useState("");
  const [prog, setProg] = useState(null);
  const [msg, setMsg] = useState(null);
  const [state, setState] = useState("idle");
  const abort = useRef(null);

  const start = async () => {
    setState("uploading");
    setMsg(null);
    const ctl = new AbortController();
    abort.current = ctl;
    try {
      let uid = findResume(file);
      let off = 0, chunk;
      if (uid) {
        try {
          const st = await api.get(`/api/admin/uploads/${uid}`);
          if (st.status !== "open") uid = null; else { off = st.received; chunk = 8 * 1024 * 1024; setMsg(`이전 업로드를 ${bytes(off)}부터 이어서 올립니다.`); }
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
        const part = file.slice(off, off + chunk);
        try {
          const r = await api.put(`/api/admin/uploads/${uid}?offset=${off}`, part, { signal: ctl.signal });
          off = r.received;
          fails = 0;
          setProg(off / file.size);
        } catch (e) {
          if (e.name === "AbortError") throw e;
          if (e.code === "offset_mismatch") { off = e.details.received; continue; }
          if (++fails > 5) throw e;
          setMsg(`연결이 불안정합니다. ${fails}번째 다시 시도…`);
          await new Promise((r) => setTimeout(r, 1500 * fails));
        }
      }
      const done = await api.post(`/api/admin/uploads/${uid}/complete`, { title: title || file.name.replace(/\.[^.]+$/, "") });
      dropResume(file);
      setState("done");
      setMsg("업로드 완료. 서버에서 화질별로 변환합니다(작업 큐).");
      onDone?.(done.video);
    } catch (e) {
      setState(e.name === "AbortError" ? "paused" : "error");
      setMsg(e.name === "AbortError" ? "일시 중지했습니다. '이어서 올리기'로 계속하세요." : e.message);
    }
  };
  const cancelAll = async () => {
    abort.current?.abort();
    const uid = file && findResume(file);
    if (uid) await api.del(`/api/admin/uploads/${uid}`).catch(() => {});
    if (file) dropResume(file);
    setProg(null);
    setState("idle");
    setMsg("업로드를 취소했습니다.");
  };
  return (
    <div className="stack">
      <input type="file" accept="video/mp4,video/quicktime,video/webm,video/x-matroska,.mkv,.avi,.m4v" onChange={(e) => { setFile(e.target.files[0]); setProg(null); setState("idle"); }} aria-label="영상 파일" />
      {!videoId && <input className="input" placeholder="영상 제목(비우면 파일 이름)" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="영상 제목" />}
      {file && <p className="small muted">{file.name} · {bytes(file.size)}{findResume(file) && " · 이어 올릴 수 있는 기록 있음"}</p>}
      {prog != null && <Progress value={prog} label="업로드 진행률" />}
      {msg && <div className={`alert ${state === "error" ? "bad" : "info"}`}>{msg}</div>}
      <div className="row">
        {state === "uploading" ? <button className="btn" onClick={() => abort.current?.abort()}>일시 중지</button>
          : <button className="btn primary" disabled={!file || state === "done"} onClick={start}>{state === "paused" || state === "error" ? "이어서 올리기" : "올리기"}</button>}
        {file && state !== "done" && <button className="btn danger" onClick={cancelAll}>업로드 취소</button>}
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
        <Uploader onDone={(v) => { setUp(false); nav(`/admin/videos/${v.id}`); }} />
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
        const body = { at: x.at, qtype: x.qtype, prompt: x.prompt, options: x.options || [], answer: x.answer || [], explanation: x.explanation, must_pass: !!x.must_pass };
        if (form.id) await api.patch(`/api/admin/video-quizzes/${form.id}`, body); else await api.post(`/api/admin/videos/${v.id}/quizzes`, body); reload(); }}
        fields={[{ name: "at", label: "나올 시각(초)", type: "number", required: true }, { name: "qtype", label: "유형", type: "select", placeholder: false, options: [["ox", "OX"], ["single", "객관식"], ["multi", "복수 선택"], ["short", "단답형"]] },
          { name: "prompt", label: "문제", type: "textarea", required: true, full: true }, { name: "options", label: "보기(쉼표로 구분)", type: "list", full: true, show: (x) => ["single", "multi"].includes(x.qtype) },
          { name: "answer", label: "정답(OX: true/false, 객관식: 보기 번호 0부터, 단답: 허용 답)", type: "list", full: true },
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
