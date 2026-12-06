import { useState } from "react";
import { api } from "../api.js";
import { Head, useToast } from "../ui.jsx";

export default function MyInfo({ me, onChange }) {
  const toast = useToast();
  const stu = me.role === "student";
  const [f, setF] = useState({ class_name: me.class_name, company: me.company, start_date: me.start_date || "",
    phone: me.phone, sms_ok: me.sms_ok, email_ok: me.email_ok, ai_ok: me.ai_ok, cover_ai_ok: !!me.cover_ai_ok });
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
      const body = stu ? { ...f } : { phone: f.phone, sms_ok: f.sms_ok, email_ok: f.email_ok };
      // 자기소개서 AI 동의는 바뀌었을 때만 보낸다(동의·철회 기록이 저장할 때마다 쌓이지 않게).
      if (stu && f.cover_ai_ok === !!me.cover_ai_ok) delete body.cover_ai_ok;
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
        {stu && (
          // 자기소개서 AI 동의(2026-12-06) — 고민 게시판 AI 첫 답변(ai_ok)과 따로. 켜기는 자기소개서 화면의 동의 창에서, 여기서는 보고 끈다.
          <section className="col" style={{ gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 700 }}>자기소개서 AI</span>
            {f.cover_ai_ok || me.cover_ai_ok ? (
              <Chk k="cover_ai_ok">자기소개서 초안·기록 요약·예상 면접 질문에 AI를 써요 — 이름·학교·회사·연락처는 가리고 고른 기록과 자기소개서 내용만 AI 업체(Anthropic, 미국)로 보내요. 끄면 AI 없이 직접 써요.</Chk>
            ) : (
              <p className="small" style={{ lineHeight: 1.6 }}>동의하지 않았어요. 자기소개서 작성 화면에서 AI 버튼을 누르면 동의 창이 떠요. AI 없이도 직접 쓸 수 있어요.</p>
            )}
            {me.cover_ai_ok && !f.cover_ai_ok && <p className="small" role="status">저장하면 자기소개서 AI 동의가 꺼져요.</p>}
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
