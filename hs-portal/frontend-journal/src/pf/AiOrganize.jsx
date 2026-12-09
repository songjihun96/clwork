// AI 포트폴리오 자동 정리 — 결과를 먼저 보여주고, 학생이 고른 항목만 반영한다.
import { useState } from "react";
import { pf } from "./pfApi";

export default function AiOrganize({ onClose }) {
  const [h, setH] = useState(null);
  const [busy, setBusy] = useState(false);
  const [sec, setSec] = useState(0);
  const [err, setErr] = useState("");
  const [pick, setPick] = useState({ summaries: [], categories: [], featured: [], intro: false, skills: false });
  const [intro, setIntro] = useState("");
  const [done, setDone] = useState("");

  const run = async () => {
    setBusy(true); setErr("");
    try {
      const r = await pf.aiRun(pf.aiOrganize([]), setSec);
      setH(r);
      setIntro(r.output.intro_draft || "");
    } catch (e) { setErr(e.message); }
    setBusy(false);
  };
  const toggle = (k, id) => setPick((p) => ({ ...p, [k]: p[k].includes(id) ? p[k].filter((x) => x !== id) : [...p[k], id] }));
  const apply = async () => {
    setBusy(true); setErr("");
    try {
      const r = await pf.aiApply(h.id, { ...pick, intro_value: intro });
      setDone(`${r.applied.length}개 항목을 반영했어요.`);
    } catch (e) { setErr(e.message); }
    setBusy(false);
  };
  const o = h?.output;
  return (
    <div className="veil" role="dialog" aria-modal="true" aria-label="AI로 정리하기">
      <div className="modal pfh-modal-wide">
        <div className="row"><h3 style={{ margin: 0 }}>✨ AI로 포트폴리오 정리하기</h3><div className="spacer" />
          <button type="button" className="btn btn-sm btn-ghost" onClick={onClose}>닫기</button></div>
        <p className="pfh-hint">내가 쓴 활동만 바탕으로 요약·카테고리·역량·대표 활동을 추천해요.
          AI는 하지 않은 활동이나 성과를 만들지 않으며, <b>내가 고른 것만</b> 반영됩니다.</p>
        {err && <div className="notice notice-error">{err}</div>}
        {done && <div className="notice notice-ok">{done}</div>}
        {!h && (
          <button type="button" className="btn btn-primary" onClick={run} disabled={busy}>
            {busy ? `정리하는 중… ${sec}초` : "정리 시작"}</button>
        )}
        {o && !done && (
          <div className="pfh-ai-result">
            {o.warnings?.map((w) => <div key={w} className="notice">⚠ {w}</div>)}
            {o.summaries?.length > 0 && <h4>활동별 요약 (활동 소개 칸에 넣기)</h4>}
            {o.summaries?.map((s) => (
              <label key={s.id} className="pfh-check"><input type="checkbox" checked={pick.summaries.includes(s.id)}
                onChange={() => toggle("summaries", s.id)} /> <span><b>#{s.id}</b> {s.summary}</span></label>
            ))}
            {o.category_suggestions?.length > 0 && <h4>카테고리 추천</h4>}
            {o.category_suggestions?.map((s) => (
              <label key={s.id} className="pfh-check"><input type="checkbox" checked={pick.categories.includes(s.id)}
                onChange={() => toggle("categories", s.id)} /> <span><b>#{s.id}</b> → {s.category} <span className="meta">{s.reason}</span></span></label>
            ))}
            {o.duplicates?.length > 0 && <h4>겹치는 내용</h4>}
            {o.duplicates?.map((d) => <p key={d.ids.join()} className="meta">#{d.ids.join(", #")} — {d.reason}</p>)}
            {o.featured?.length > 0 && <h4>대표 활동 추천 (공개 페이지 상단)</h4>}
            {o.featured?.map((s) => (
              <label key={s.id} className="pfh-check"><input type="checkbox" checked={pick.featured.includes(s.id)}
                onChange={() => toggle("featured", s.id)} /> <span><b>#{s.id}</b> {s.reason}</span></label>
            ))}
            {o.skills?.length > 0 && (
              <label className="pfh-check"><input type="checkbox" checked={pick.skills}
                onChange={(e) => setPick({ ...pick, skills: e.target.checked })} />
                <span>주요 역량에 추가: {o.skills.join(", ")}</span></label>
            )}
            {o.intro_draft && (
              <>
                <label className="pfh-check"><input type="checkbox" checked={pick.intro}
                  onChange={(e) => setPick({ ...pick, intro: e.target.checked })} /> <span>소개 문장 초안을 자기소개에 넣기 (고쳐 쓸 수 있어요)</span></label>
                <textarea className="textarea" rows={4} value={intro} onChange={(e) => setIntro(e.target.value)}
                  aria-label="소개 문장 초안" />
                <p className="pfh-ai-tag">AI 초안</p>
              </>
            )}
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
              <button type="button" className="btn" onClick={() => pf.aiDiscard(h.id).then(onClose)}>모두 버리기</button>
              <button type="button" className="btn btn-primary" onClick={apply} disabled={busy}>고른 항목 반영</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
