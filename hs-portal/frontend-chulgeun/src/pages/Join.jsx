import { useState } from "react";
import { api } from "../api.js";
import { Head } from "../ui.jsx";

// 학생 첫 등록: 학교 코드 · 회사명 · 반 · 현장실습 시작일 · 알림 · 동의
export default function Join({ me, onDone }) {
  const [f, setF] = useState({ code: "", company: "", class_name: "", start_date: "", phone: me.phone || "",
    sms_ok: false, email_ok: true, ai_ok: false, privacy_ok: false });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const Chk = ({ k, children }) => (
    <button type="button" className={"chk" + (f[k] ? " on" : "")} aria-pressed={f[k]} onClick={() => setF({ ...f, [k]: !f[k] })}>
      <span className="box">{f[k] ? "✓" : ""}</span><span>{children}</span>
    </button>
  );

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      onDone(await api.post("/join", f));
    } catch (x) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Head title={`${me.name}님, 출근해에 오신 걸 환영해요`} sub="담당 선생님께 받은 학교 코드를 넣고, 현장실습 회사를 알려 주세요. 처음 한 번만 하면 돼요." />
      <form className="card col" style={{ maxWidth: 760, gap: 16 }} onSubmit={submit}>
        <label className="field"><span>학교 코드</span>
          <input value={f.code} onChange={set("code")} placeholder="예) K7M2QD" maxLength={10} required style={{ textTransform: "uppercase", letterSpacing: 2 }} />
        </label>
        <label className="field"><span>현장실습 및 취업한 회사 이름</span>
          <input value={f.company} onChange={set("company")} placeholder="예) 한빛정밀" maxLength={80} required />
        </label>
        <p className="small" style={{ marginTop: -8 }}>회사 이름은 나와 우리 학교 담당 선생님만 봐요. 고민 게시판 강사님께는 보이지 않아요.</p>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
          <label className="field" style={{ flex: "1 1 160px" }}><span>반 (선택)</span>
            <input value={f.class_name} onChange={set("class_name")} placeholder="예) 3-2" maxLength={20} />
          </label>
          <label className="field" style={{ flex: "1 1 200px" }}><span>현장실습 시작일 (선택)</span>
            <input type="date" value={f.start_date} onChange={set("start_date")} />
          </label>
        </div>
        <section className="col" style={{ gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>알림 받기</span>
          <p className="small">금요일 한 주 체크하기, 고민 답변이 달렸을 때 알려 드려요. 메일은 우리동네 직업계고 계정 이메일로 가요.</p>
          <Chk k="email_ok">메일로 받을게요</Chk>
          <label className="field"><span>휴대폰 번호 (문자도 받으려면)</span>
            <input type="tel" value={f.phone} onChange={set("phone")} placeholder="010-0000-0000" />
          </label>
          <Chk k="sms_ok">문자로도 받을게요</Chk>
          <p className="small">휴대폰 번호는 담당 선생님이 급할 때 연락하는 데에도 써요.</p>
        </section>
        <section className="col" style={{ gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>동의</span>
          <Chk k="privacy_ok">(필수) 출근해 개인정보 수집·이용에 동의해요 — 학교·반·회사 이름·휴대폰 번호·한 주 체크·기록·고민 글을 학교 이용 기간이 끝나고 1년까지 보관하고, 담당 선생님이 봐요(기록 내용은 쓴 날 수만).</Chk>
          <Chk k="ai_ok">(선택) 고민 게시판에 글을 올리면 AI가 먼저 짧게 답해 주는 데 동의해요 — 이름·학교·회사·연락처는 가리고 글 제목·내용만 AI 업체(Anthropic PBC, 미국)로 보내요. 보유 기간은 처리 완료 시까지예요.</Chk>
          <p className="small">자세한 내용은 <a href="/privacy" target="_blank" rel="noreferrer">개인정보 처리방침</a>과 <a href="/terms" target="_blank" rel="noreferrer">이용약관</a>에서 볼 수 있어요.</p>
        </section>
        {err ? <p className="warm" role="alert">{err}</p> : null}
        <button className="btn" style={{ height: 54, fontSize: 16 }} disabled={busy}>{busy ? "등록하는 중…" : "시작하기"}</button>
      </form>
    </>
  );
}
