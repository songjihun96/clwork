import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import RecordsKept from "../components/RecordsKept";
import { PageHelp } from "../guide/Guide";
import { HELP } from "../guide/content";

/** 내 기록 내려받기(2026-11-22 대표님 요청 — 결제하지 않으면 기록은 어떻게 되는지·받는 방법).
 *  이용권과 상관없이 본인 일지·하루 일기를 한 파일로, 자기소개서·면접 질문을 한 편씩 받는다. */
export default function MyRecords() {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api.myRecords().then(setD).catch((e) => setError(e.message));
  }, []);

  const run = async (key, fn) => {
    setBusy(key);
    setError("");
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(""); }
  };

  if (!d && !error) return <div className="wrap page"><p>불러오는 중…</p></div>;

  const total = d ? d.journals.total + d.daily_diaries : 0;
  const day = (v) => String(v || "").slice(0, 10);
  const btn = (key, label, fn) => (
    <button type="button" className="btn btn-ghost" disabled={!!busy} onClick={() => run(key, fn)}>
      {busy === key ? "만드는 중…" : label}
    </button>
  );

  const btnPrimary = (key, label, fn) => (
    <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => run(key, fn)}>
      {busy === key ? "만드는 중… (조금 걸려요)" : label}
    </button>
  );

  return (
    <div className="wrap page" style={{ maxWidth: 720 }}>
      <span className="label">내 기록</span>
      <h1 style={{ margin: "6px 0 4px" }}>내 기록 내려받기<PageHelp help={HELP.myRecords} /></h1>
      <p className="meta" style={{ marginTop: 0 }}>내가 쓴 기록을 PDF·Word 파일로 받아 보관할 수 있어요.</p>
      {error && <div className="notice notice-error">{error}</div>}
      <RecordsKept link={false} style={{ marginTop: 12 }} />

      {d && (
        <>
          {/* 졸업 때 한꺼번에(2026-11-27, 업무처리 확인 11/11 요청 — 학교가 아니라 학생이 받는다) */}
          {(total > 0 || d.cover_letters.length > 0) && (
            <div className="panel" style={{ marginTop: 16, borderColor: "var(--signal, #f26522)" }}>
              <h3 style={{ marginTop: 0 }}>모두 한꺼번에 받기</h3>
              <p style={{ color: "var(--steel)", fontSize: 14, lineHeight: 1.7, margin: "0 0 12px" }}>
                졸업하거나 기록해를 그만 쓰기 전에 받아 두세요. 일지(종류마다)·하루 일기·자기소개서·면접 질문을
                PDF와 Word 파일로 만들어 <b>zip 파일 하나</b>로 받아요.
              </p>
              {btnPrimary("all", "모두 한꺼번에 받기 (zip)", () => api.downloadAllMyRecords("both"))}
            </div>
          )}

          <div className="panel" style={{ marginTop: 16 }}>
            <h3 style={{ marginTop: 0 }}>일지 · 하루 일기</h3>
            <p className="meta" style={{ margin: "0 0 10px" }}>
              {d.journals.kinds.map((k) => `${k.label} ${k.count}편`).join(" · ")} · 하루 일기 {d.daily_diaries}편
            </p>
            <p style={{ color: "var(--steel)", fontSize: 14, margin: "0 0 12px" }}>
              한 파일에 모두 담아요. 한 편마다 새 쪽에서 시작하고, 선생님 한마디도 함께 들어가요.
            </p>
            {total === 0 ? <p className="meta">아직 내려받을 일지가 없어요.</p> : (
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                {btn("j-pdf", "PDF로 받기", () => api.downloadMyJournals("pdf"))}
                {btn("j-docx", "Word로 받기", () => api.downloadMyJournals("docx"))}
              </div>
            )}
          </div>

          <div className="panel">
            <h3 style={{ marginTop: 0 }}>자기소개서 · 면접 질문</h3>
            {d.cover_letters.length === 0 ? <p className="meta">아직 쓴 자기소개서가 없어요.</p> : (
              d.cover_letters.map((l) => (
                <div key={l.id} style={{ padding: "10px 0", borderTop: "1px solid var(--line, #eee)" }}>
                  <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                    <div style={{ flex: "1 1 200px" }}>
                      <b>{l.title}</b>
                      <div className="meta">마지막 수정 {day(l.updated_at)}</div>
                    </div>
                    {d.editable && <Link className="btn btn-ghost" to={`/cover-letters/${l.id}`}>열기</Link>}
                    {btn(`c${l.id}-pdf`, "PDF", () => api.downloadCoverLetter(l.id, "pdf"))}
                    {btn(`c${l.id}-docx`, "Word", () => api.downloadCoverLetter(l.id, "docx"))}
                  </div>
                  {l.interview_sets.map((s) => (
                    <div key={s.id} className="row" style={{ gap: 8, marginTop: 6, alignItems: "center", flexWrap: "wrap" }}>
                      <span className="meta" style={{ flex: "1 1 200px" }}>면접 질문 {s.count}개 · {day(s.created_at)}</span>
                      {btn(`i${s.id}-pdf`, "PDF", () => api.downloadInterviewQuestions(s.id, "pdf"))}
                      {btn(`i${s.id}-docx`, "Word", () => api.downloadInterviewQuestions(s.id, "docx"))}
                    </div>
                  ))}
                </div>
              ))
            )}
            {!d.editable && d.cover_letters.length > 0 && (
              <p className="meta" style={{ marginBottom: 0 }}>
                지금은 이용권이 없어 고치기는 멈춰 있어요. <Link to="/subscribe">유료 신청</Link>하면 그대로 이어서 쓸 수 있어요.
              </p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
