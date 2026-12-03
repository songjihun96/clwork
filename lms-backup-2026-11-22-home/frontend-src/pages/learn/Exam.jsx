// 시험 안내·응시(남은 시간, 자동 임시 저장, 제출 전 확인, 화면 이탈 기록)·결과, 과제 제출.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, Confirm, Empty, ErrorBox, Loading, Page, Status, useAction, useAsync } from "../../components/ui";
import { api } from "../../lib/api";
import { dt, hms, QTYPES } from "../../lib/format";

export function ExamPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: e, error, loading } = useAsync(() => api.get(`/api/exams/${id}`), [id]);
  const [run, busy] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const start = () => run(async () => { const a = await api.post(`/api/exams/${id}/attempts`); nav(`/attempts/${a.attempt_id}`); });
  return (
    <Page title={e.title}>
      <div className="grid c2">
        <Card title="시험 안내">
          <p style={{ whiteSpace: "pre-wrap" }}>{e.description || "시험을 시작하면 제한 시간이 흐릅니다."}</p>
          <dl className="kv"><dt>문항</dt><dd>{e.question_count}문항 · {e.total_points}점 만점(100점 환산)</dd>
            <dt>제한 시간</dt><dd>{e.time_limit_minutes ? `${e.time_limit_minutes}분` : "없음"}</dd>
            <dt>응시 기간</dt><dd>{dt(e.open_at)} ~ {dt(e.close_at)}</dd><dt>합격 점수</dt><dd>{e.pass_score}점</dd>
            <dt>응시 가능</dt><dd>{e.attempts_left}회 남음(총 {e.max_attempts}회)</dd></dl>
          <p className="small muted" style={{ marginTop: 10 }}>답안은 몇 초마다 자동 저장됩니다. 시험 중 다른 창으로 이동한 기록은 관리자 검토용으로 남습니다.</p>
          {e.window_problem && <div className="alert warn">{e.window_problem}</div>}
          {e.in_progress ? <Link className="btn primary lg" to={`/attempts/${e.in_progress}`}>이어서 응시</Link>
            : <button className="btn primary lg" disabled={busy || !!e.window_problem || e.attempts_left < 1} onClick={start}>응시 시작</button>}
        </Card>
        <Card title="응시 이력">
          {e.attempts.length ? <ul className="timeline">{e.attempts.map((a) => <li key={a.id}><time>{a.number}회차</time>
            <span><Link to={`/attempts/${a.id}`}>{a.score != null ? `${a.score}점` : "진행 중"}</Link> {a.passed != null && (a.passed ? <span className="badge good">✓ 합격</span> : <span className="badge bad">× 미달</span>)}
              {a.status === "submitted" && <Status value="submitted" label="채점 대기" />} <span className="muted small">{dt(a.submitted_at)}</span></span></li>)}</ul> : <Empty title="응시 기록이 없습니다" />}
        </Card>
      </div>
    </Page>
  );
}

function Question({ it, value, onChange, locked }) {
  const toggle = (v) => onChange(it.qtype === "multi" ? (value.includes(v) ? value.filter((x) => x !== v) : [...value, v]) : [v]);
  return (
    <fieldset className="card" style={{ border: "1px solid var(--border)" }}>
      <legend className="sr-only">{it.no}번 문제</legend>
      <div className="row between"><b>{it.no}. <span style={{ whiteSpace: "pre-wrap" }}>{it.body}</span></b><span className="badge">{QTYPES[it.qtype]} · {it.points}점</span></div>
      <div style={{ marginTop: 10 }}>
        {it.qtype === "ox" && <div className="row">{[["true", "O"], ["false", "X"]].map(([v, l]) => <button type="button" key={v} disabled={locked}
          className={`btn lg ${value[0] === v ? "primary" : ""}`} aria-pressed={value[0] === v} onClick={() => toggle(v)}>{l}</button>)}</div>}
        {(it.qtype === "single" || it.qtype === "multi") && <div className="stack">{it.options.map((o) => (
          <label key={o.index} className="check"><input disabled={locked} type={it.qtype === "multi" ? "checkbox" : "radio"} name={`q${it.exam_question_id}`}
            checked={value.includes(String(o.index))} onChange={() => toggle(String(o.index))} />{o.text}</label>))}</div>}
        {it.qtype === "short" && <input className="input" disabled={locked} value={value[0] || ""} onChange={(e) => onChange([e.target.value])} aria-label="답" />}
        {(it.qtype === "essay" || it.qtype === "subjective") && <textarea className="input" disabled={locked} rows={6} value={value[0] || ""} onChange={(e) => onChange([e.target.value])} aria-label="답" />}
      </div>
      {it.answer && <div className={`alert ${it.correct === false ? "bad" : it.correct ? "good" : "info"}`} style={{ marginTop: 10, display: "block" }}>
        <b>{it.correct == null ? `${it.score ?? 0}점` : it.correct ? "✓ 정답" : "× 오답"}</b>
        {it.qtype !== "essay" && <> · 정답: {it.qtype === "single" || it.qtype === "multi" ? it.answer.map((a) => it.options.find((o) => String(o.index) === String(a))?.text).join(", ") : it.answer.join(" / ")}</>}
        {it.explanation && <div className="small">해설: {it.explanation}</div>}{it.feedback && <div className="small">채점 의견: {it.feedback}</div>}</div>}
    </fieldset>
  );
}

export function AttemptPage() {
  const { id } = useParams();
  const { data, error, loading, setData } = useAsync(() => api.get(`/api/attempts/${id}`), [id]);
  const [answers, setAnswers] = useState({});
  const [left, setLeft] = useState(null);
  const [saved, setSaved] = useState(null);
  const [confirm, setConfirm] = useState(false);
  const [run, busy] = useAction();
  const dirty = useRef(false);
  const live = data?.status === "in_progress";

  useEffect(() => {
    if (data) setAnswers(Object.fromEntries(data.items.map((it) => [it.exam_question_id, it.response || []])));
    if (data?.remaining_seconds != null) setLeft(data.remaining_seconds);
  }, [data]);

  const save = useCallback(async () => {
    if (!dirty.current || !live) return;
    dirty.current = false;
    try {
      const r = await api.put(`/api/attempts/${id}/answers`, { answers: Object.entries(answers).map(([k, v]) => ({ exam_question_id: Number(k), response: v })) });
      setSaved(r.at);
    } catch (e) {
      dirty.current = true;
      if (e.status === 403) setData(await api.get(`/api/attempts/${id}`));
    }
  }, [answers, id, live, setData]);

  useEffect(() => { if (!live) return undefined; const t = setInterval(save, 5000); return () => clearInterval(t); }, [save, live]);
  useEffect(() => {
    if (!live || left == null) return undefined;
    const t = setInterval(() => setLeft((l) => {
      if (l <= 1) { clearInterval(t); submit(); return 0; }
      return l - 1;
    }), 1000);
    return () => clearInterval(t);
  }, [live, left == null]); // eslint-disable-line
  // 화면 이탈 '기록'(막지 않는다)
  useEffect(() => {
    if (!live) return undefined;
    const ev = (kind) => api.post(`/api/attempts/${id}/events`, { kind }).catch(() => {});
    const vis = () => document.visibilityState === "hidden" && ev("hidden");
    const blur = () => ev("blur");
    const paste = () => ev("paste");
    document.addEventListener("visibilitychange", vis);
    window.addEventListener("blur", blur);
    document.addEventListener("paste", paste);
    const leave = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", leave);
    return () => { document.removeEventListener("visibilitychange", vis); window.removeEventListener("blur", blur); document.removeEventListener("paste", paste); window.removeEventListener("beforeunload", leave); };
  }, [live, id]);

  const submit = async () => {
    setConfirm(false);
    dirty.current = true;
    await save();
    const r = await run(() => api.post(`/api/attempts/${id}/submit`), "제출했습니다.");
    if (r) setData(r);
  };
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const unanswered = data.items.filter((it) => !(answers[it.exam_question_id] || []).filter(Boolean).length).length;
  return (
    <Page title={data.title} desc={`${data.number}회차`}>
      {live && <div className="card" style={{ position: "sticky", top: 62, zIndex: 5, marginBottom: 12 }}>
        <div className="row between"><span>남은 시간 <b className="mono" style={{ fontSize: 18, color: left != null && left < 120 ? "var(--bad)" : undefined }} aria-live="polite">{left != null ? hms(left) : "제한 없음"}</b></span>
          <span className="small muted">{saved ? `자동 저장 ${dt(saved).slice(11)}` : "자동 저장 대기"} · 안 푼 문항 {unanswered}</span>
          <button className="btn primary" disabled={busy} onClick={() => setConfirm(true)}>제출</button></div></div>}
      {!live && <div className={`alert ${data.passed ? "good" : data.status === "submitted" ? "info" : "bad"}`}>
        {data.status === "submitted" ? "제출했습니다. 서술형 문항 채점이 끝나면 점수가 나옵니다." : <>점수 <b>{data.score}점</b> · {data.passed ? "✓ 합격" : "× 기준 미달"}</>}</div>}
      <div className="stack">
        {data.items.map((it) => <Question key={it.exam_question_id} it={it} locked={!live} value={answers[it.exam_question_id] || []}
                                          onChange={(v) => { dirty.current = true; setAnswers((a) => ({ ...a, [it.exam_question_id]: v })); }} />)}
      </div>
      {confirm && <Confirm text={unanswered ? `안 푼 문항이 ${unanswered}개 있습니다. 제출하면 고칠 수 없습니다. 제출할까요?` : "제출하면 고칠 수 없습니다. 제출할까요?"}
                           onYes={submit} onNo={() => setConfirm(false)} yes="제출" />}
    </Page>
  );
}

export function AssignmentPage() {
  const { id } = useParams();
  const { data: a, error, loading, reload } = useAsync(() => api.get(`/api/assignments/${id}`), [id]);
  const [text, setText] = useState(null);
  const [files, setFiles] = useState([]);
  const [keep, setKeep] = useState(null);
  const [run, busy] = useAction();
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} /></Page>;
  const s = a.submission;
  const keepIds = keep ?? (s?.files || []).map((f) => f.id);
  const submit = (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("text", text ?? s?.text ?? "");
    fd.append("keep_file_ids", keepIds.join(","));
    files.forEach((f) => fd.append("files", f));
    run(async () => { await api.post(`/api/assignments/${id}/submit`, fd); setFiles([]); setKeep(null); setText(null); reload(); }, "제출했습니다.");
  };
  const exts = a.allowed_ext?.length ? a.allowed_ext : null;
  return (
    <Page title={a.title} desc={a.due_at ? `마감 ${dt(a.due_at)}${a.late_until ? ` (지각 제출 ${dt(a.late_until)}까지)` : ""}` : "마감 없음"}>
      <div className="grid c2">
        <Card title="과제 안내"><p style={{ whiteSpace: "pre-wrap" }}>{a.description || "-"}</p>
          <p className="small muted">파일 {a.max_files}개·각 {a.max_file_mb}MB 까지{exts && ` · 형식: ${exts.join(", ")}`} · 만점 {a.max_score}점</p></Card>
        <Card title="내 제출" actions={s && <Status value={s.status} />}>
          {s && <p className="small muted">{s.version}번째 제출 · {dt(s.submitted_at)} {s.late && <span className="badge warn">지각</span>}</p>}
          {s?.score != null && <div className="alert good">점수 {s.score}점{s.feedback && <> · {s.feedback}</>}</div>}
          {s?.status === "resubmit" && <div className="alert warn">재제출 요청: {s.feedback}</div>}
          {s?.ai_feedback && <div className="alert info" style={{ display: "block", whiteSpace: "pre-wrap" }}><b>피드백(AI 초안을 강사가 검토함)</b>{"\n"}{s.ai_feedback}</div>}
          {a.window_problem ? <div className="alert warn">{a.window_problem}</div> : s?.status === "graded" ? null : (
            <form onSubmit={submit}>
              {a.allow_text && <label className="field"><span>내용</span><textarea className="input" rows={8} value={text ?? s?.text ?? ""} onChange={(e) => setText(e.target.value)} /></label>}
              {s?.files?.length > 0 && <div className="field"><span>이전 파일(남길 것 선택)</span>{s.files.map((f) => (
                <label key={f.id} className="check"><input type="checkbox" checked={keepIds.includes(f.id)} onChange={(e) => setKeep(e.target.checked ? [...keepIds, f.id] : keepIds.filter((x) => x !== f.id))} />{f.filename}</label>))}</div>}
              {a.allow_files && <label className="field"><span>파일 추가</span><input type="file" multiple accept={exts ? exts.map((x) => `.${x}`).join(",") : undefined}
                onChange={(e) => setFiles([...e.target.files])} /></label>}
              <div className="row"><button className="btn primary" disabled={busy}>{s ? "수정 제출" : "제출"}</button>
                {s && s.status !== "withdrawn" && a.allow_withdraw && <button type="button" className="btn danger" onClick={() => run(async () => { await api.post(`/api/assignments/${id}/withdraw`); reload(); }, "제출을 취소했습니다.")}>제출 취소</button>}</div>
            </form>)}
          {s?.history?.length > 0 && <><hr /><b className="small">제출 이력</b><ul className="small">{s.history.map((h) => <li key={h.version}>{h.version}판 · {dt(h.submitted_at)} · {h.status}</li>)}</ul></>}
        </Card>
      </div>
    </Page>
  );
}
