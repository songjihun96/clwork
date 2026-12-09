// 작성 화면의 AI 보조. 결과는 항상 미리보기 → (고쳐 쓰기) → 반영 순서다.
// 원문과 AI 문구를 나란히 보여 구분하고, 반영하면 서버가 반영 전 모습을 이력으로 남긴다.
import { useEffect, useState } from "react";
import { pf } from "./pfApi";

const FIELDS = [["summary", "활동 소개"], ["description", "상세 설명"], ["process", "활동 과정"],
  ["role", "담당 역할"], ["outcome", "활동 결과"], ["achievements", "성과"]];
const ACTIONS = [["polish", "문장 다듬기"], ["spell", "맞춤법"], ["concise", "간결하게"],
  ["expand", "자세히"], ["readability", "읽기 쉽게"], ["summary", "핵심 요약"]];

export default function AiAssistant({ activityId, form, onFieldApplied, photo, onPhotoDone }) {
  const [tab, setTab] = useState("text");
  const [field, setField] = useState("description");
  const [busy, setBusy] = useState("");
  const [sec, setSec] = useState(0);
  const [err, setErr] = useState("");
  const [result, setResult] = useState(null);
  const [edit, setEdit] = useState("");
  const [quick, setQuick] = useState(null);

  const run = async (label, starter) => {
    setBusy(label); setErr(""); setResult(null);
    try {
      const h = await pf.aiRun(starter(), setSec);
      setResult(h);
      setEdit(h.output.result || h.output.caption || "");
    } catch (e) {
      setErr(e.status === 402 ? "AI 기능은 이용권이 있어야 쓸 수 있어요. (포트폴리오 작성·PDF는 무료)" : e.message);
    }
    setBusy("");
  };

  useEffect(() => {
    if (photo && activityId) {
      setTab("photo");
      run("photo", () => pf.aiPhoto(photo.id));
    }
  }, [photo?.id]);

  if (!activityId) {
    return <div className="pfh-ai"><p className="pfh-hint">✨ AI 보조는 한 번 저장한 뒤에 쓸 수 있어요.</p></div>;
  }

  const apply = async () => {
    setBusy("apply"); setErr("");
    try {
      if (result.kind === "text") {
        await pf.aiApply(result.id, { value: edit });
        onFieldApplied(result.field, edit);
      } else if (result.kind === "photo") {
        await pf.aiApply(result.id, { caption: edit, alt_text: result.output.alt_text });
        onPhotoDone?.();
      }
      setResult(null);
    } catch (e) { setErr(e.message); }
    setBusy("");
  };
  const discard = async () => { await pf.aiDiscard(result.id).catch(() => {}); setResult(null); };
  const o = result?.output;

  return (
    <div className="pfh-ai" aria-label="AI 작성 보조">
      <div className="row"><b>✨ AI 작성 보조</b><div className="spacer" /></div>
      <p className="pfh-hint">AI는 내가 쓴 내용만 다듬어요. 하지 않은 활동이나 성과를 만들지 않고,
        <b> 내가 확인하고 반영을 눌러야</b> 바뀝니다.</p>
      <div className="pfh-subtabs" role="tablist">
        {[["text", "문장 정리"], ["guide", "작성 도우미"], ["review", "검토"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""}
            onClick={() => { setTab(k); setResult(null); setErr(""); }}>{l}</button>
        ))}
      </div>

      {tab === "text" && !result && (
        <>
          <select className="select" value={field} onChange={(e) => setField(e.target.value)} aria-label="다듬을 칸">
            {FIELDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <div className="pfh-ai-actions">
            {ACTIONS.map(([k, l]) => (
              <button key={k} type="button" className="btn btn-sm" disabled={!!busy || !(form[field] || "").trim()}
                onClick={() => run(k, () => pf.aiText({ activity_id: activityId, field, action: k, text: form[field] }))}>{l}</button>
            ))}
          </div>
          {!(form[field] || "").trim() && <p className="meta">먼저 이 칸에 내용을 써 주세요.</p>}
        </>
      )}
      {tab === "guide" && !result && (
        <button type="button" className="btn btn-sm" disabled={!!busy}
          onClick={() => run("guide", () => pf.aiGuide(activityId))}>무엇을 더 쓰면 좋을지 물어보기</button>
      )}
      {tab === "review" && !result && (
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={async () => setQuick(await pf.quickReview(activityId))}>
            빠른 점검(무료)</button>
          <button type="button" className="btn btn-sm" disabled={!!busy}
            onClick={() => run("review", () => pf.aiReview(activityId))}>AI 꼼꼼 검토</button>
        </div>
      )}
      {tab === "review" && quick && !result && <ReviewList r={quick} />}

      {busy && busy !== "apply" && <p role="status" className="meta">AI가 작업 중이에요… {sec}초</p>}
      {err && <div className="notice notice-error">{err}</div>}

      {result && (result.kind === "text" || result.kind === "photo") && (
        <div className="pfh-ai-result">
          {o.warnings?.map((w) => <div key={w} className="notice">⚠ {w}</div>)}
          <div className="pfh-compare">
            <div><span className="pfh-tag-user">내 원문</span><p>{result.original || "(비어 있음)"}</p></div>
            <div><span className="pfh-ai-tag">AI 제안 — 고쳐 쓸 수 있어요</span>
              <textarea className="textarea" rows={6} value={edit} onChange={(e) => setEdit(e.target.value)} aria-label="AI 제안" /></div>
          </div>
          {o.notes?.length > 0 && <ul className="meta">{o.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          {o.observed?.length > 0 && <p className="meta">사진에서 보이는 것: {o.observed.join(", ")}</p>}
          {o.link_suggestion && <p className="meta">연결 제안: {o.link_suggestion}</p>}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn btn-sm" onClick={discard}>버리기</button>
            <button type="button" className="btn btn-sm btn-primary" onClick={apply} disabled={busy === "apply"}>반영하기</button>
          </div>
        </div>
      )}
      {result?.kind === "guide" && (
        <div className="pfh-ai-result">
          {o.missing?.length > 0 && <p className="meta">비어 있는 칸: {o.missing.join(", ")}</p>}
          <ul className="pfh-guide">
            {o.structure?.map((s) => <li key={s.section}><b>{s.section}</b> <span className="badge">{s.status}</span><br />{s.guide}</li>)}
          </ul>
          <h4>스스로 답해 보세요</h4>
          <ol>{o.questions?.map((q) => <li key={q}>{q}</li>)}</ol>
          {o.outline && <p className="meta">순서 제안: {o.outline}</p>}
          <button type="button" className="btn btn-sm" onClick={discard}>닫기</button>
        </div>
      )}
      {result?.kind === "review" && (
        <div className="pfh-ai-result">
          <ReviewList r={o} />
          {o.ai_issues?.length > 0 && <h4>AI 의견</h4>}
          <ul>{o.ai_issues?.map((i, n) => <li key={n}><b>{i.type}</b> {i.message}</li>)}</ul>
          {o.typos?.length > 0 && <p>오탈자: {o.typos.map((t) => `${t.wrong} → ${t.right}`).join(", ")}</p>}
          {o.overall && <p className="meta">{o.overall}</p>}
          {o.ai_error && <p className="meta">AI 검토는 실패했지만 기본 점검 결과는 위와 같아요. ({o.ai_error})</p>}
          <button type="button" className="btn btn-sm" onClick={discard}>닫기</button>
        </div>
      )}
    </div>
  );
}

export function ReviewList({ r }) {
  return (
    <div>
      {r.privacy_risks?.length > 0 && (
        <div className="notice notice-error">
          <b>공개 전 확인하세요 — 개인정보 위험</b>
          <ul>{r.privacy_risks.map((p, i) => <li key={i}>{p.message}</li>)}</ul>
        </div>
      )}
      {r.issues?.length > 0 ? (
        <ul className="pfh-issues">{r.issues.map((i, n) => <li key={n}><span className="badge">{i.type}</span> {i.message}</li>)}</ul>
      ) : <p className="notice notice-ok">빠진 칸 없이 잘 정리되어 있어요.</p>}
    </div>
  );
}
