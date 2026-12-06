// 자기소개서 작성 (이직용) — 기록해 frontend-journal/src/pages/CoverLetters.jsx 를 옮긴 것(2026-12-06).
// 화면·문구는 기록해 그대로 두고, 이용권(402) 대신 출근해 학교 이용 기간 규칙을 따른다.
// 세 화면(목록·쓰기·면접 질문)이 함께 쓰는 것: API 묶음(cl), 화면 꾸밈(ClStyle), AI 동의 창(CoverAiConsent).
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../api.js";

/* ── API(API 약속 T-20261206-c89101) ── */
const B = "/s/cover-letters";
export const cl = {
  meta: () => api.get(`${B}/meta`),
  list: () => api.get(B),
  one: (id) => api.get(`${B}/${id}`),
  create: (body) => api.post(B, body),
  update: (id, body) => api.put(`${B}/${id}`, body),
  remove: (id) => api.del(`${B}/${id}`),
  materials: (topic, job) => api.get(`${B}/materials`, { topic, job }),
  record: (rid) => api.get(`${B}/records/${rid}`),
  // 기록 고르기 목록은 기존 기록 API(학교 이용 기간 안에만 열림)
  records: (kind) => api.get("/s/records", { kind, limit: 200 }),
  recordsMeta: () => api.get("/s/records/meta"),
  analyze: (rid) => api.ai(`${B}/records/${rid}/analyze`),
  generate: (body) => api.ai(`${B}/generate`, body),
  motive: (topic, job_category) => api.ai(`${B}/motive-questions`, { topic, job_category }),
  review: (fields, limit) => api.post(`${B}/review`, { fields, limit }),
  polish: (text) => api.post(`${B}/polish`, { text }),
  download: (id, fmt) => download(`${B}/${id}/download`, { fmt }, `자기소개서.${fmt}`),
  interview: (id) => api.get(`${B}/${id}/interview-questions`),
  makeInterview: (id) => api.ai(`${B}/${id}/interview-questions`),
  deleteInterview: (setId) => api.del(`/s/interview-questions/${setId}`),
  downloadInterview: (setId, fmt) => download(`/s/interview-questions/${setId}/download`, { fmt }, `면접질문.${fmt}`),
  // 자기소개서 AI 동의는 고민 게시판 AI 첫 답변(ai_ok)과 따로 받는다.
  setConsent: (on) => api.patch("/me", { cover_ai_ok: !!on }),
};

/** AI 를 쓸 수 없을 때 띄우는 말. 직접 쓰기는 그대로 된다. */
export const AI_DOWN = "AI를 쓸 수 없습니다. 직접 쓰기는 그대로 할 수 있어요.";
export function aiErrorText(e) {
  if (e?.status === 503 || e?.status === 502 || e?.code === "timeout") {
    return `AI를 쓸 수 없습니다. ${e.message || ""} 직접 쓰기는 그대로 할 수 있어요.`.replace(/\s+/g, " ").trim();
  }
  return e?.message || AI_DOWN;
}

// 기록해 guide/content.js AI_DRAFT_NOTE 와 같은 뜻(출근해 기록 이름에 맞춤)
export const AI_DRAFT_NOTE = "내 기록에 있는 내용으로 초안을 만들어요. 없는 경험은 쓰지 않아 기록이 적으면 초안도 짧아요. 꼭 읽고 고친 뒤 저장하세요.";

/** 자기소개서·면접 질문 AI 외부 전송 동의 창. 고민 게시판 AI 첫 답변 동의와 따로 받는다. */
export function CoverAiConsent({ open, onClose, onDone }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [more, setMore] = useState(false);
  const btnRef = useRef(null);
  // 부모가 다시 그려질 때마다 onClose 가 새로 만들어지므로 ref 로 들고 있는다.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!open) return undefined;
    setErr("");
    btnRef.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") closeRef.current(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  if (!open) return null;
  const agree = async () => {
    setBusy(true);
    setErr("");
    try {
      const me = await cl.setConsent(true);
      if (me && me.cover_ai_ok === false) throw new Error("동의를 저장하지 못했어요. 잠시 뒤에 다시 해 주세요.");
      onDone?.(me);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rv-backdrop" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="rv-dialog" role="dialog" aria-modal="true" aria-labelledby="cover-ai-title">
        <h3 id="cover-ai-title" style={{ margin: 0 }}>자기소개서 AI 사용 동의</h3>
        <div className="rv-body" style={{ fontSize: 14, lineHeight: 1.8 }}>
          <p style={{ margin: 0 }}>
            기록을 자기소개서에 쓸 수 있는 문장으로 다듬고, 초안과 예상 면접 질문을 만들어
            드립니다. <b>없는 경험이나 성과를 지어내지 않습니다.</b>
          </p>
          <p style={{ margin: "8px 0 0" }}>
            쓰려면 동의가 필요합니다. 분석을 위해{" "}
            <b>작성한 글이 국외(미국)의 AI 서비스로 전송</b>됩니다.
            이름·학교·회사·연락처는 전송 전에 가려서 보내고, 전송된 내용은
            AI 학습에 쓰이지 않습니다.
          </p>
          <p className="meta" style={{ margin: "8px 0 0" }}>
            고민 게시판 &lsquo;AI 첫 답변&rsquo; 동의와는 따로입니다.
          </p>
          <button type="button" className="btn btn-sm btn-ghost" style={{ marginTop: 4 }} onClick={() => setMore(!more)}>
            {more ? "접기" : "자세히"}
          </button>
          {more && (
            <p style={{ margin: "6px 0 0", color: "var(--steel)" }}>
              이전받는 자 Anthropic PBC · 이전 국가 미국 ·
              이전 항목 분석을 요청한 글의 본문(개인 식별 정보 제외) ·
              보유 기간 처리 완료 시까지. 동의하지 않아도 자기소개서 작성에
              불이익은 없고, <b>내 정보</b>에서 언제든 끌 수 있습니다.{" "}
              <Link to="/privacy" target="_blank" rel="noreferrer">개인정보 처리방침</Link>
            </p>
          )}
          {err && <div className="notice notice-error" role="alert" style={{ marginTop: 10 }}>{err}</div>}
        </div>
        <div className="rv-actions">
          <button ref={btnRef} type="button" className="btn btn-primary" disabled={busy} onClick={agree}>
            {busy ? "저장하는 중…" : "동의하고 AI 쓰기"}
          </button>
          <button type="button" className="btn btn-ghost" onClick={onClose}>동의하지 않음</button>
        </div>
      </div>
    </div>
  );
}

export default function CoverLetters() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    cl.list()
      .then((d) => setItems(Array.isArray(d) ? d : []))
      .catch((e) => { setError(e.message); setItems([]); });
  }, []);

  if (error) {
    return <div className="clw"><ClStyle /><div className="notice notice-error">{error}</div></div>;
  }
  if (!items) return <div className="clw"><ClStyle /><p>불러오는 중…</p></div>;

  return (
    <div className="clw">
      <ClStyle />
      <div className="row">
        <div>
          <span className="label">자기소개서</span>
          <h1 style={{ marginTop: 4 }}>내 자기소개서</h1>
        </div>
        <div className="spacer" />
        <Link to="/cover-letters/new" className="btn btn-primary">새로 쓰기</Link>
      </div>
      <p style={{ color: "var(--steel)", fontSize: 14, marginTop: 10, lineHeight: 1.8 }}>
        글을 쓸 때 그 항목에 맞는 <b>내 기록</b>(업무일지·자기개발일지)이 옆에 함께 나옵니다.
        막막하면 거기서 골라 넣고 내 말로 다듬으면 됩니다.
      </p>

      <div style={{ marginTop: 20 }}>
        {items.length === 0 ? (
          <div className="empty">
            <h3>아직 작성한 자기소개서가 없습니다</h3>
            <p>기록에 남긴 경험을 항목별로 정리해보세요. 항목을 고르면 그 카테고리를 단 내 기록이 재료로 먼저 나와요.</p>
            <Link className="btn btn-primary" to="/cover-letters/new" style={{ marginTop: 14 }}>첫 자기소개서 쓰기</Link>
          </div>
        ) : (
          items.map((it) => (
            <Link key={it.id} to={`/cover-letters/${it.id}`} className="entry">
              <h4>{it.title || "제목 없음"}</h4>
              <div className="meta">
                마지막 수정 {String(it.updated_at).slice(0, 10)}
                {it.job_label ? ` · ${it.job_label}` : ""}
              </div>
            </Link>
          ))
        )}
      </div>
    </div>
  );
}

/* ── 화면 꾸밈 ──
   기록해 styles.css 의 자기소개서 부분을 옮기고, 색은 출근해(mockup.css)에 맞췄다.
   공통 CSS 파일은 이 작업 담당이 아니라서, 모든 규칙을 .clw 안으로만 묶어 다른 화면에 번지지 않게 한다. */
const CSS = `
.clw{--color-text:#1A2238;--color-text-secondary:#5B6478;--color-text-muted:#6B7488;--color-border:#DDE1EA;--color-surface:#fff;
--color-accent:#2453D4;--color-accent-soft:#EEF2FF;--color-primary:#2453D4;--color-primary-hover:#1A3FA8;
--color-success:#4C6B12;--color-success-bg:#EEF7DA;--color-danger:#B42318;--color-danger-bg:#FDECEC;--color-warning:#A3470C;--color-warning-bg:#FFF1E3;
--raised:#F5F6FA;--steel:#5B6478;--steel-light:#6B7488;--line:#DDE1EA;--signal:#2453D4;--ink:#1A2238;
--radius-sm:10px;--radius-md:12px;--radius-lg:16px;--header-h:62px;
width:100%;max-width:1000px;font-size:15px}
.clw h1{margin:0}
.clw h3,.clw h4,.clw h5{margin:0}
.clw .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.clw .spacer{flex:1}
.clw .label{display:inline-block;font-size:12px;font-weight:700;color:var(--color-text-muted);letter-spacing:.02em}
.clw .meta{color:var(--color-text-secondary)}
.clw .panel{background:#fff;border-radius:var(--radius-lg);padding:20px}
.clw .panel+.panel{margin-top:12px}
.clw .field{display:block}
.clw .field>.label{display:block;margin-bottom:6px}
.clw .input{width:100%;height:46px;border:1px solid var(--color-border);border-radius:var(--radius-sm);padding:0 12px;background:#fff}
.clw .input:focus{outline:2px solid var(--color-accent);outline-offset:-1px}
.clw select{border:1px solid var(--color-border);border-radius:var(--radius-sm);height:40px;padding:0 10px;background:#fff}
.clw .btn{height:auto;min-height:44px;padding:8px 16px;background:#fff;border:1px solid var(--color-border);color:var(--color-text);font-weight:600;border-radius:var(--radius-md)}
.clw .btn:hover:not(:disabled){background:#F7F9FF;color:var(--color-text);border-color:#9AA3B5}
.clw .btn-primary{background:var(--color-primary);border-color:var(--color-primary);color:#fff}
.clw .btn-primary:hover:not(:disabled){background:var(--color-primary-hover);border-color:var(--color-primary-hover);color:#fff}
.clw .btn-ghost{background:transparent;border-color:transparent;color:var(--color-text-secondary);font-weight:500}
.clw .btn-ghost:hover:not(:disabled){background:var(--raised);border-color:transparent}
.clw .btn-sm{min-height:36px;padding:4px 12px;font-size:13px;border-radius:var(--radius-sm)}
.clw .btn:disabled{opacity:.45}
.clw .notice{border-radius:var(--radius-sm);padding:12px 14px;font-size:14px;background:var(--raised);border:1px solid var(--color-border);line-height:1.7}
.clw .notice-error{background:var(--color-danger-bg);border-color:#F3C7C2;color:var(--color-danger)}
.clw .notice-ok{background:var(--color-success-bg);border-color:#D5E8B5;color:var(--color-success)}
.clw .empty{text-align:center;padding:48px 16px;color:var(--color-text-secondary);background:#fff;border-radius:var(--radius-lg)}
.clw .empty h3{margin:0 0 6px;color:var(--color-text)}
.clw .entry{display:block;border-radius:var(--radius-md);background:#fff;padding:16px 18px;margin-bottom:10px;color:inherit;text-decoration:none;border:1px solid transparent}
.clw .entry:hover{border-color:#C9D6FA}
.clw .entry h4{margin:0 0 4px;font-size:15.5px;font-weight:700}
.clw .entry .meta{font-size:12.5px;color:var(--color-text-muted)}
.clw .ai-pre-note{font-size:12.5px;line-height:1.7;color:var(--steel);margin:6px 0 0}
.clw .cl-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
@media (max-width:560px){.clw .cl-actions>.btn-primary,.clw .cl-actions>.cl-review-btn{flex:1 1 40%}}
.cl-toast{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:3100;display:flex;align-items:center;gap:10px;max-width:calc(100vw - 32px);padding:12px 10px 12px 16px;background:#1A2238;color:#fff;border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.22);font-size:14px;line-height:1.5}
.cl-toast-icon{flex:none;display:grid;place-items:center;width:22px;height:22px;border-radius:50%;background:#2453D4;font-size:13px;font-weight:700}
.cl-toast-text{flex:1 1 auto}
.cl-toast-go{flex:none;background:transparent;border:1px solid rgba(255,255,255,.35);color:#fff;border-radius:8px;padding:5px 10px;font-size:13px}
.cl-toast-x{flex:none;background:transparent;border:0;color:rgba(255,255,255,.7);font-size:20px;line-height:1;padding:2px 6px}
.cl-toast-error{width:min(560px,calc(100vw - 32px));align-items:flex-start}
.cl-toast-error .cl-toast-icon{background:#d64545}
@media (max-width:560px){.cl-toast{bottom:16px;width:calc(100vw - 32px)}}
.clw .cl-item{border-top:1px solid var(--color-border);padding:18px 0 4px}
.clw .cl-item:first-of-type{border-top:0;padding-top:0}
.clw .cl-head{display:flex;align-items:baseline;gap:10px;margin-bottom:8px}
.clw .cl-no{flex-shrink:0;width:22px;height:22px;border-radius:50%;background:#E9ECF3;color:var(--color-text-secondary);font-size:11.5px;font-weight:700;display:grid;place-items:center}
.clw .cl-title{flex:1;min-width:0;font-size:14.5px;font-weight:700;line-height:1.55}
.clw .cl-count{flex-shrink:0;font-size:12px;color:var(--color-text-muted)}
.clw .cl-count.over{color:var(--color-danger);font-weight:700}
.clw .cl-item textarea{width:100%;border:1px solid var(--color-border);border-radius:var(--radius-sm);padding:12px 14px;font-size:15px;line-height:1.85;background:#fff;resize:vertical;min-height:96px}
.clw .cl-item textarea:focus{outline:2px solid var(--color-accent);outline-offset:-1px}
.clw .cl-tools{display:flex;gap:6px;margin-top:6px;flex-wrap:wrap}
.clw .cl-layout{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:16px;align-items:start}
.clw .cl-side{position:sticky;top:calc(var(--header-h) + 14px);max-height:calc(100vh - var(--header-h) - 28px);overflow-y:auto;overscroll-behavior:contain}
.clw .cl-quick{margin-top:10px;padding:10px;border-radius:var(--radius-md);background:#FFF1E3;border:1px solid #F5D9BF}
.clw .cl-quick-btn{width:100%;justify-content:center}
.clw .cl-quick-hint{margin:6px 0 0;font-size:12px;line-height:1.6;color:var(--steel)}
.clw .cl-batch{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;padding:10px 12px;margin-bottom:16px;border-radius:var(--radius-md);background:#FFF1E3;border:1px solid #F5D9BF}
.clw .cl-batch-text{flex:1 1 260px;min-width:0;display:flex;flex-direction:column;gap:2px}
.clw .cl-batch-text b{font-size:14px}
.clw .cl-batch-text span{font-size:12.5px;color:var(--steel);line-height:1.6}
.clw .cl-batch-tools{display:flex;flex-wrap:wrap;gap:6px}
.clw .cl-check{flex:none;display:inline-grid;place-items:center;width:30px;height:30px;margin:-6px -4px -6px -6px;cursor:pointer}
.clw .cl-check input{width:18px;height:18px;margin:0;cursor:pointer;accent-color:#2453D4}
.clw .cl-badge{flex:none;font-size:11.5px;font-weight:600;padding:2px 8px;border-radius:999px;background:var(--raised);color:var(--steel)}
.clw .cl-badge-run{background:#FFF1E3;color:#A3470C}
.clw .cl-badge-done{background:var(--color-success-bg);color:var(--color-success)}
.clw .cl-badge-skip,.clw .cl-badge-fail{background:var(--color-danger-bg);color:var(--color-danger)}
.clw .cl-batch-note{display:flex;align-items:center;gap:8px;margin:8px 0 0;font-size:12.5px;color:var(--color-danger)}
@media (max-width:900px){.clw .cl-layout{grid-template-columns:minmax(0,1fr)}.clw .cl-side{position:static;max-height:none;overflow:visible}
.clw .cl-folded{padding:0}.clw .cl-folded .cl-head{padding:13px 2px;margin:0;align-items:center}.clw .cl-folded .cl-title{font-size:14px;font-weight:500}.clw .cl-folded .cl-head:active{background:var(--raised)}}
@media (max-width:640px){.clw .panel{padding:16px}}
.clw .mat{border-top:1px solid var(--color-border);padding:12px 0}
.clw .mat:first-of-type{border-top:0;padding-top:4px}
.clw .mat-meta{font-size:11.5px;color:var(--color-text-muted);margin-bottom:4px;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.clw .mat-text{font-size:13.5px;line-height:1.7;margin:0}
.clw .mat-tools{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}
.clw .mat-kind{font-weight:700;padding:1px 7px;border-radius:999px;background:var(--raised);color:var(--color-text-secondary)}
.clw .mat-kind-work{background:#E3ECFF;color:#1A3FA8}
.clw .mat-kind-selfdev{background:#EEF7DA;color:#4C6B12}
.clw .mat-tag{font-weight:700;color:var(--color-accent);background:var(--color-accent-soft);padding:1px 7px;border-radius:999px}
.clw .mat-title{font-size:13.5px;font-weight:700;margin-bottom:2px}
.clw .mat-field{font-size:11.5px;color:var(--color-text-muted);margin-bottom:4px}
.clw .mat-job{font-size:11.5px;color:var(--color-text-secondary);margin-top:4px}
.clw .review{margin-top:10px;border:1px solid var(--color-border);border-radius:var(--radius-sm);background:var(--raised);padding:12px 14px}
.clw .review h5{margin:0 0 8px;font-size:13px}
.clw .review-item{display:flex;gap:8px;align-items:flex-start;padding:5px 0;font-size:13px;line-height:1.6}
.clw .review-tag{flex-shrink:0;font-size:11px;font-weight:700;padding:1px 7px;border-radius:999px;background:#fff;color:var(--color-text-secondary)}
.clw .review-tag.miss{background:var(--color-warning-bg);color:var(--color-warning)}
.clw .review-tag.over{background:var(--color-danger-bg);color:var(--color-danger)}
.clw .review-ok{font-size:13px;color:var(--color-success);font-weight:600}
.clw .job-picker{margin-top:12px}
.clw .job-current{font-size:13px;font-weight:700;color:var(--color-accent);background:var(--color-accent-soft);border-radius:999px;padding:3px 12px}
.clw .job-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.clw .job-chip{font-size:13px;min-height:36px;padding:4px 12px;border-radius:999px;border:1px solid var(--color-border);background:#fff;color:var(--color-text)}
.clw .job-chip:hover{border-color:var(--color-text-secondary)}
.clw .job-chip.on{border-color:var(--color-accent);background:var(--color-accent);color:#fff;font-weight:700}
.clw .record-picker{margin-top:8px;max-height:360px;overflow-y:auto;border:1px solid var(--color-border);border-radius:var(--radius-sm);padding:6px}
.clw .record-picker-tabs{display:flex;gap:4px;position:sticky;top:-6px;background:#fff;padding:2px 0 6px;z-index:1;flex-wrap:wrap}
.clw .record-picker-tab{font-size:12.5px;padding:4px 10px;border-radius:999px;border:1px solid var(--color-border);background:#fff;color:var(--color-text-secondary)}
.clw .record-picker-tab.on{background:var(--color-text);color:#fff;border-color:var(--color-text);font-weight:700}
.clw .record-picker-topic{font-size:11.5px;color:var(--color-text-muted);margin:2px 2px 6px;line-height:1.5}
.clw .record-picker-group{font-size:11.5px;font-weight:700;color:var(--color-text-secondary);margin:8px 2px 2px;padding-top:6px;border-top:1px dashed var(--color-border)}
.clw .record-picker-group:first-of-type{border-top:0}
.clw .record-picker-group span{color:var(--color-text-muted);font-weight:500}
.clw .record-picker-row{display:flex;align-items:flex-start;gap:8px;padding:6px;border-radius:6px}
.clw .record-picker-row:hover{background:var(--raised)}
.clw .record-picker-row.on{background:var(--color-accent-soft)}
.clw .record-picker-row input{margin:4px 0 0;width:16px;height:16px;accent-color:var(--color-accent);flex-shrink:0}
.clw .record-picker-open{flex:1;min-width:0;text-align:left;border:0;background:none;padding:0;color:inherit;font-size:13px}
.clw .record-picker-open .meta{font-size:11.5px;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.clw .record-picker-tag{font-weight:700;color:var(--color-accent)}
.clw .record-picker-tag.rec{color:var(--color-success)}
.clw .record-picker-title{display:block;font-size:13px;margin-top:1px;line-height:1.6}
.clw .picked-list{margin-top:12px;padding:10px;border-radius:var(--radius-sm);background:var(--color-accent-soft);border:1px solid var(--color-accent)}
.clw .picked-list-head{font-size:12.5px;color:var(--color-text-secondary);margin-bottom:6px}
.clw .picked-list-head b{color:var(--color-accent)}
.clw .picked-item{display:flex;align-items:center;gap:4px}
.clw .picked-item+.picked-item{border-top:1px solid rgba(0,0,0,.06)}
.clw .picked-item-main{flex:1;min-width:0;text-align:left;font-size:13px;background:none;border:0;padding:5px 2px;color:inherit;display:flex;flex-direction:column}
.clw .picked-item-main .meta{font-size:11px}
.rv-backdrop{position:fixed;inset:0;z-index:3000;background:rgba(26,34,56,.45);display:flex;padding:16px;overflow-y:auto}
.rv-backdrop>*{margin:auto}
.rv-dialog{--color-border:#DDE1EA;--color-text-secondary:#5B6478;--color-accent:#2453D4;--color-accent-soft:#EEF2FF;--steel:#5B6478;
background:#fff;border-radius:16px;padding:20px;width:100%;max-width:620px;max-height:calc(100vh - 32px);max-height:calc(100dvh - 32px);display:flex;flex-direction:column;box-shadow:0 12px 40px rgba(0,0,0,.25);font-size:15px}
.rv-dialog .btn{height:auto;min-height:44px;padding:8px 16px;background:#fff;border:1px solid #DDE1EA;color:#1A2238;font-weight:600;border-radius:12px}
.rv-dialog .btn-primary{background:#2453D4;border-color:#2453D4;color:#fff}
.rv-dialog .btn-primary:hover:not(:disabled){background:#1A3FA8;color:#fff}
.rv-dialog .btn-ghost{background:transparent;border-color:transparent;color:#5B6478;font-weight:500}
.rv-dialog .btn-sm{min-height:36px;padding:4px 12px;font-size:13px;border-radius:10px}
.rv-dialog .meta{color:#5B6478}
.rv-dialog .notice-error{border-radius:10px;padding:12px 14px;font-size:14px;background:#FDECEC;border:1px solid #F3C7C2;color:#B42318}
.rv-dialog .row{display:flex;gap:8px;flex-wrap:wrap}
.rv-tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.rv-tag{font-size:11.5px;background:#EEF2FF;color:#2453D4;border-radius:999px;padding:2px 9px;line-height:1.5}
.rv-body{overflow-y:auto;margin-top:12px;padding-right:4px}
.rv-field+.rv-field{margin-top:14px}
.rv-label{font-size:12px;font-weight:700;color:#5B6478;margin-bottom:4px}
.rv-field p{margin:0;font-size:14px;line-height:1.8;white-space:pre-wrap}
.rv-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:16px;padding-top:14px;border-top:1px solid #DDE1EA}
@media (max-width:640px){.rv-dialog{padding:16px}}
.clw .motive{margin-top:14px;padding-top:12px;border-top:1px solid var(--color-border)}
.clw .motive-group{margin-top:14px}
.clw .motive-group-title{font-size:12px;font-weight:700;color:var(--color-accent);border-bottom:1px solid var(--color-accent-soft);padding-bottom:4px;margin-bottom:8px}
.clw .motive-q+.motive-q{margin-top:12px}
.clw .motive-q label{display:block;font-size:13.5px;font-weight:600;line-height:1.6}
.clw .motive-basis{font-size:11.5px;color:var(--color-text-muted);margin-top:2px;line-height:1.5}
.clw .motive-answer{width:100%;min-height:72px;margin-top:6px;padding:8px 10px;resize:vertical;font-size:13.5px;line-height:1.7;border:1px solid var(--color-border);border-radius:var(--radius-sm);background:#fff}
.clw .motive-answer:focus{outline:2px solid var(--color-accent);outline-offset:-1px}
.clw .iq-toolbar select{max-width:100%;min-width:0}
`;

export function ClStyle() {
  return <style>{CSS}</style>;
}
