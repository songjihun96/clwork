import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { pv } from "../../previewApi";

import { buildTest, rankDepts } from "./testBank";

/** 학과 찾기 테스트 — 이 학교 학과 중 나와 잘 맞는 학과 순서(우동직 상단 진로 테스트는 진로·분야 전체).
 *  문항은 testBank.js 의 문항 은행에서 이 학교 학과 구성에 맞춰 12~16개 정도를 고른다(2안).
 *  계열이 없는 학과는 결과에서 빠진다(명세서 4-4). */
const SCALE = ["전혀 아니다", "아니다", "보통", "그렇다", "매우 그렇다"];

export const testableDepts = (depts) => depts.filter((d) => (d.fields || []).length > 0);

export default function PublicTest({ school, b, go }) {
  const [i, setI] = useState(0);
  const [ans, setAns] = useState([]);
  const [done, setDone] = useState(false);
  const TEST = useMemo(() => buildTest(b.depts), [b.depts]);
  const depts = testableDepts(b.depts);
  const left = b.depts.filter((d) => !(d.fields || []).length);
  const short = school.short_name || school.name;

  const pick = (v) => {
    const next = [...ans]; next[i] = v; setAns(next);
    if (i === 0 && ans.length === 0) pv.hit(school.id, "test_start").catch(() => {});
    if (i < TEST.length - 1) setI(i + 1);
    else { setDone(true); pv.hit(school.id, "test_done").catch(() => {}); }
  };
  const restart = () => { setI(0); setAns([]); setDone(false); };

  if (done) {
    const ranked = rankDepts(b.depts, TEST, ans);
    return (
      <>
        <div className="pv-sec-title" style={{ justifyContent: "space-between" }}><h2>{short}에서 나랑 잘 맞는 학과 순서</h2><button className="btn btn-ghost btn-sm" onClick={restart}>다시 하기</button></div>
        <div className="notice">이 학교 학과 {depts.length}개만 비교한 결과예요. 더 넓게 알아보려면 우동직 <Link to="/quiz">진로 테스트</Link>를 해 보세요.</div>
        <div className="panel">
          {ranked.map((r, k) => (
            <div key={r.d.name} className={`pv-rank ${k === 0 ? "top" : ""}`}>
              <div className="n">{k + 1}</div>
              <div style={{ display: "grid", gap: 6, minWidth: 0 }}>
                <div className="pv-row" style={{ justifyContent: "space-between" }}>
                  <b style={{ fontSize: 17 }}>{r.d.name} {k === 0 && <span className="badge badge-cat">가장 잘 맞아요</span>}</b>
                  <b style={{ color: "var(--color-accent)" }}>{r.pct}%</b>
                </div>
                <div className="pv-bar" style={{ height: 8 }}><span style={{ width: `${r.pct}%`, background: "var(--color-accent)" }} /></div>
                <span style={{ fontSize: 13.5 }}>{r.why.length ? `잘 맞는 이유: ${r.why.join(", ")}` : "이 학과와 겹치는 답이 적었어요."}</span>
                {r.d.one_line && <span className="pv-sub">{r.d.one_line}</span>}
                <div className="pv-row">
                  {r.d.stories > 0 && <button className="btn btn-signal btn-sm" onClick={() => go("story", { dept: r.d.name })}>{r.d.name} 선배 이야기</button>}
                  {r.d.videos > 0 && <button className="btn btn-ghost btn-sm" onClick={() => go("video", { dept: r.d.name })}>영상 보기</button>}
                  <button className="btn btn-ghost btn-sm" onClick={() => go("info", { dept: r.d.name })}>학과 자세히</button>
                  {<button className="btn btn-ghost btn-sm" onClick={() => go("qa", { dept: r.d.name })}>{r.d.name}에 문의</button>}
                </div>
              </div>
            </div>
          ))}
          {left.length > 0 && <p className="pv-note">테스트 문항이 아직 연결되지 않은 학과({left.map((d) => d.name).join(", ")})는 결과에서 빠졌어요.</p>}
        </div>
      </>
    );
  }

  const it = TEST[i];
  return (
    <>
      <div className="pv-sec-title"><h2>학과 찾기 테스트</h2><span className="pv-sub">{TEST.length}문항 · 약 2분</span></div>
      {i === 0 && (
        <div className="notice notice-info" style={{ lineHeight: 1.7 }}>
          <b>우동직 진로 테스트와 무엇이 다른가요?</b> 우동직 첫 화면의 <Link to="/quiz">진로 테스트</Link>는 <b>나에게 맞는 진로·분야 전체</b>를 찾아 주고,
          이 테스트는 <b>{short} 학과 {depts.length}개 중</b> 나와 가장 잘 맞는 학과를 골라 줘요. 진로 테스트를 먼저 해 보고, 마음에 드는 학교에서 이 테스트를 하면 좋아요.
        </div>
      )}
      <div className="panel">
        <div className="pv-row" style={{ justifyContent: "space-between" }}><span className="label">질문 {i + 1} / {TEST.length}</span><span className="pv-sub">{short} 학과 {depts.length}개 기준</span></div>
        <div className="pv-bar" style={{ height: 6 }}><span style={{ width: `${(i / TEST.length) * 100}%`, background: "var(--color-accent)" }} /></div>
        <p style={{ fontSize: 18, fontWeight: 700, margin: "18px 0 14px", lineHeight: 1.5 }}>{it.q}</p>
        <div className="pv-scale" role="group" aria-label="답 고르기">
          {SCALE.map((label, k) => (
            <button key={k} aria-pressed={ans[i] === k + 1} onClick={() => pick(k + 1)}>{k + 1} <span style={{ fontWeight: 500, fontSize: 12.5 }}>{label}</span></button>
          ))}
        </div>
        <div className="pv-row" style={{ justifyContent: "space-between", marginTop: 14 }}>
          <button className="btn btn-ghost btn-sm" disabled={i === 0} onClick={() => setI(i - 1)}>이전</button>
          <span className="pv-sub">답을 고르면 다음 질문으로 넘어가요</span>
        </div>
      </div>
    </>
  );
}
