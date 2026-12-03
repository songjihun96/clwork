import { useState } from "react";
import { api, LINKS, setToken } from "../api.js";

export default function Login({ onLogin }) {
  const [tab, setTab] = useState("member");
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      const r = await api.post(tab === "member" ? "/auth/login" : "/auth/counselor-login", { email, password: pw });
      setToken(r.access_token);
      onLogin(r.me);
    } catch (x) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <header className="top"><div className="top-in"><span className="logo">출근해</span></div></header>
      <main>
        <div className="row" style={{ alignItems: "stretch" }}>
          <section className="wide" style={{ background: "#2453D4", color: "#fff", borderRadius: 20, padding: 32, gap: 14, justifyContent: "center" }}>
            <span style={{ fontSize: 13, fontWeight: 700, color: "#DCE5FF" }}>준비해 → 기록해 → 출근해</span>
            <p style={{ fontSize: 26, fontWeight: 900, lineHeight: 1.45 }}>현장실습부터 졸업 후 1년까지,<br />회사 생활을 함께해요</p>
            <p style={{ fontSize: 15, color: "#DCE5FF", lineHeight: 1.7 }}>
              매주 금요일 30초 한 주 체크하기, 업무일지·회의록·자기개발일지, 강사님이 답해 주는 고민 게시판.
            </p>
          </section>
          <section className="card side" style={{ gap: 16 }}>
            <div className="tabs" role="tablist">
              <button className={"tab" + (tab === "member" ? " on" : "")} role="tab" aria-selected={tab === "member"} onClick={() => { setTab("member"); setErr(""); }}>학생·선생님</button>
              <button className={"tab" + (tab === "counselor" ? " on" : "")} role="tab" aria-selected={tab === "counselor"} onClick={() => { setTab("counselor"); setErr(""); }}>상담 강사</button>
            </div>
            <p className="small" style={{ lineHeight: 1.6 }}>
              {tab === "member"
                ? "우리동네 직업계고(준비해·기록해와 같은 계정) 이메일과 비밀번호로 들어와요."
                : "강사잇다에 등록한 강사 계정으로 들어와요. 학생 이름·학교·회사는 보이지 않아요."}
            </p>
            <form className="col" style={{ gap: 12 }} onSubmit={submit}>
              <label className="field"><span>이메일</span>
                <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </label>
              <label className="field"><span>비밀번호</span>
                <input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required />
              </label>
              {err ? <p className="warm" role="alert">{err}</p> : null}
              <button className="btn" disabled={busy}>{busy ? "확인하는 중…" : "로그인"}</button>
            </form>
            {tab === "member" ? (
              <span className="small">계정이 없나요? <a href={LINKS.udjSignup} target="_blank" rel="noreferrer">우리동네 직업계고에서 가입하기</a> · <a href={LINKS.udjFind} target="_blank" rel="noreferrer">비밀번호 찾기</a></span>
            ) : (
              <span className="small">강사 등록은 <a href={LINKS.gangsa} target="_blank" rel="noreferrer">강사잇다</a>에서 해요.</span>
            )}
          </section>
        </div>
      </main>
    </>
  );
}
