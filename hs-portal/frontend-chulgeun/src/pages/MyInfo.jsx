import { useState } from "react";
import { api } from "../api.js";
import { Head, useLoad, useToast } from "../ui.jsx";

// 업종 목록(2026-12-06 대표 결정: 목록에서 고르기)은 서버(/api/s/post-options, app/jobfields.INDUSTRIES)가 원본이라
// 화면에 박아 두지 않는다. 직무는 짧은 글(선택).
const noop = () => Promise.resolve(null);

export default function MyInfo({ me, onChange }) {
  const toast = useToast();
  const stu = me.role === "student";
  const [opt, optErr] = useLoad(stu ? () => api.get("/s/post-options") : noop, [stu]);
  const INDUSTRIES = opt?.industries || [];
  const JOB_MAX = opt?.job_max || 40;
  const [f, setF] = useState({ class_name: me.class_name, company: me.company, start_date: me.start_date || "",
    industry: me.industry || "", job_role: me.job_role || "",
    phone: me.phone, sms_ok: me.sms_ok, email_ok: me.email_ok, ai_ok: me.ai_ok });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const Chk = ({ k, children }) => (
    <button type="button" className={"chk" + (f[k] ? " on" : "")} aria-pressed={f[k]} onClick={() => setF({ ...f, [k]: !f[k] })}>
      <span className="box">{f[k] ? "✓" : ""}</span><span>{children}</span>
    </button>
  );
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const body = stu ? f : { phone: f.phone, sms_ok: f.sms_ok, email_ok: f.email_ok };
      onChange(await api.patch("/me", body));
      toast("저장했어요");
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const logoutAll = async () => {
    if (!window.confirm("모든 기기에서 로그아웃할까요?")) return;
    await api.post("/auth/logout-all");
    window.location.href = "/login";
  };

  const withdraw = async () => {
    const t = window.prompt("탈퇴하면 출근해 기록이 모두 바로 지워져요. 계속하려면 '탈퇴'라고 적어 주세요.");
    if (t === null) return;
    try {
      await api.post("/me/withdraw", { confirm: t.trim() });
      localStorage.clear();
      window.location.href = "/login";
    } catch (x) { toast(x.message); }
  };

  return (
    <>
      <Head title="내 정보" sub={`${me.name} · ${me.email}${me.school ? " · " + me.school.name : ""}`} />
      <form className="card col" style={{ maxWidth: 760, gap: 16 }} onSubmit={save}>
        {stu && <>
          <label className="field"><span>현장실습 및 취업한 회사 이름</span><input value={f.company} maxLength={80} onChange={set("company")} /></label>
          <p className="small" style={{ marginTop: -8 }}>나와 담당 선생님만 봐요. 회사를 옮기면 여기서 바꿔 주세요.</p>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <label className="field" style={{ flex: "1 1 160px" }}><span>반</span><input value={f.class_name} maxLength={20} onChange={set("class_name")} /></label>
            <label className="field" style={{ flex: "1 1 200px" }}><span>현장실습 시작일</span><input type="date" value={f.start_date} onChange={set("start_date")} /></label>
          </div>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <label className="field" style={{ flex: "1 1 160px" }}><span>일하는 곳 업종 (선택)</span>
              <select value={f.industry} onChange={set("industry")}>
                <option value="">고르지 않음</option>
                {INDUSTRIES.map((x) => <option key={x} value={x}>{x}</option>)}
                {f.industry && !INDUSTRIES.includes(f.industry) && <option value={f.industry}>{f.industry}</option>}
              </select>
            </label>
            <label className="field" style={{ flex: "1 1 200px" }}><span>하는 일(직무) (선택)</span>
              <input value={f.job_role} maxLength={JOB_MAX} onChange={set("job_role")} placeholder="예) 생산관리, 전기 설비 점검, 매장 관리" />
            </label>
          </div>
          {optErr && <p className="small" style={{ marginTop: -8 }}>업종 목록을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>}
          <p className="small" style={{ marginTop: -8 }}>고민 글을 올리면 강사님께 '제조업 / 생산관리'처럼 보여요. 회사 이름은 넣지 마세요(직무는 {JOB_MAX}자까지, 전화번호·이메일은 쓸 수 없어요).</p>
        </>}
        <section className="col" style={{ gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>알림 받기</span>
          <Chk k="email_ok">메일로 받을게요 ({me.email})</Chk>
          <label className="field"><span>휴대폰 번호</span><input type="tel" value={f.phone} onChange={set("phone")} placeholder="010-0000-0000" /></label>
          <Chk k="sms_ok">문자로도 받을게요</Chk>
          {stu && <p className="small">휴대폰 번호는 담당 선생님도 봐요(급할 때 연락).</p>}
        </section>
        {stu && (
          <section className="col" style={{ gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 700 }}>AI 첫 답변</span>
            <Chk k="ai_ok">고민 글을 올리면 AI가 먼저 짧게 답해 줘요 — 이름·학교·회사는 가리고 글 내용만 AI 업체(Anthropic)로 보내요. 끄면 강사님 답변만 받아요.</Chk>
          </section>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn" disabled={busy}>{busy ? "저장하는 중…" : "저장하기"}</button>
          <button type="button" className="btn ghost" onClick={logoutAll}>모든 기기에서 로그아웃</button>
        </div>
      </form>
      {stu && (
        <section className="card col" style={{ maxWidth: 760, gap: 10 }}>
          <h2>출근해 탈퇴</h2>
          <p className="small" style={{ lineHeight: 1.6 }}>한 주 체크·기록·고민 글이 바로 지워지고 되살릴 수 없어요. 필요한 기록은 먼저 Word로 내려받아 두세요. 우리동네 직업계고 계정(준비해·기록해)은 그대로 남아요.</p>
          <button type="button" className="btn ghost" style={{ alignSelf: "flex-start" }} onClick={withdraw}>탈퇴하기</button>
        </section>
      )}
    </>
  );
}
