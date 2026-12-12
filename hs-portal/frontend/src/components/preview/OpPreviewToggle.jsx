import { useEffect, useState } from "react";
import { pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";

const NAMES = { career: "졸업 후 진로", session: "설명회 신청", content: "자료실·영상·테스트", faq: "자주 묻는 문의", story: "선배 이야기",
  interest: "관심 행동", report: "연말 리포트", link: "전용 주소" };

/** 운영자: 학교 미리보기 — 이 학교 플랜에서 열린 기능 보기와 약칭(기사 매칭·화면 문구).
 *  2026-12-01 최종판: 켜기·단독 구입은 없앴다. 기능은 학교 플랜(무료·베이직·프리미엄) 혜택이 정한다. */
export default function OpPreviewToggle({ schoolId }) {
  const [v, setV] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  useEffect(() => { pv.opGet(schoolId).then(setV).catch(() => setV(null)); }, [schoolId]);
  if (!v) return null;
  const save = async () => {
    setBusy(true); setMsg(null);
    try { setV(await pv.opSet(schoolId, { short_name: v.short_name, slug: v.slug || "" })); setMsg(okMsg("저장했습니다.")); }
    catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };
  return (
    <div style={{ border: "1px solid var(--line)", borderRadius: "var(--radius)", padding: 14, display: "grid", gap: 10 }}>
      <div>
        <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 4 }}>학교 미리보기 ({v.plan} 플랜)</div>
        <p style={{ fontSize: 12.5, color: "var(--steel)", margin: 0, lineHeight: 1.5 }}>
          기능은 학교 플랜이 정합니다(플랜 관리의 혜택 설정). 열림:{" "}
          {Object.keys(NAMES).filter((k) => v.features?.[k]).map((k) => NAMES[k]).join(" · ") || "기본 기능만(학교 정보·학과·언론 보도·문의)"}
        </p>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr auto", gap: 8, alignItems: "end" }}>
        <div className="field">
          <label className="label">약칭 (예: 새빛공고) — 언론 보도 기사를 찾을 때 씀</label>
          <input className="input" value={v.short_name} maxLength={40} onChange={(e) => setV({ ...v, short_name: e.target.value })} />
        </div>
        <div className="field">
          <label className="label">전용 주소 (프리미엄) — {v.short_base}/<b>{v.slug || "…"}</b></label>
          <input className="input" value={v.slug || ""} maxLength={40} placeholder="예: saebit (영문 소문자·숫자·하이픈)"
            onChange={(e) => setV({ ...v, slug: e.target.value.toLowerCase() })} />
        </div>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={save}>저장</button>
      </div>
      {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
    </div>
  );
}
