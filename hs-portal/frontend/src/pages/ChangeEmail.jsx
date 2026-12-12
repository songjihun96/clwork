import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { errMsg, okMsg } from "../toast";

// 가입 이메일(로그인 아이디) 변경. 가입할 때 주소를 잘못 적은 학생이 고칠 수 있게 한다.
// 현재 비밀번호 + 새 주소로 받은 코드가 모두 있어야 바뀐다. 새 주소로 코드를 받아야
// 하므로 또 잘못 적어도 계정이 엉뚱한 주소에 묶이지 않는다.
export default function ChangeEmail() {
  const navigate = useNavigate();
  const [me, setMe] = useState(null);
  const [pw, setPw] = useState("");
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState("");   // 코드를 보낸 주소(보낸 뒤에만 채워진다)
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.myAccount().then(setMe).catch(() => setMe({}));
  }, []);

  const canChange = me && (me.role === "student" || me.role === "teacher");

  const send = async (e) => {
    e.preventDefault();
    setMsg(null);
    if (!pw) return setMsg(errMsg("현재 비밀번호를 입력해주세요."));
    if (!email.trim()) return setMsg(errMsg("새 이메일을 입력해주세요."));
    setBusy(true);
    try {
      const r = await api.sendEmailChangeCode(pw, email.trim());
      setSentTo(r.sent_to);
      setCode("");
      setMsg(okMsg(`${r.sent_to} 로 인증코드를 보냈습니다. ${r.ttl_min}분 안에 입력해주세요.`));
    } catch (err) {
      setMsg(errMsg(err.message));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async (e) => {
    e.preventDefault();
    setMsg(null);
    if (!/^\d{6}$/.test(code.trim())) return setMsg(errMsg("메일로 받은 6자리 숫자를 입력해주세요."));
    setBusy(true);
    try {
      const r = await api.confirmEmailChange(code.trim());
      setMe((m) => ({ ...m, email: r.email }));
      setMsg(okMsg("이메일이 변경되었습니다. 다음 로그인부터 새 이메일을 쓰세요."));
      setTimeout(() => navigate("/account"), 1500);
    } catch (err) {
      setMsg(errMsg(err.message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="wrap" style={{ maxWidth: 440, padding: "48px 0 70px" }}>
      <span className="label">계정 설정</span>
      <h1 style={{ fontSize: 24, margin: "8px 0 6px" }}>이메일 변경</h1>
      <p style={{ fontSize: 13.5, color: "var(--steel)", lineHeight: 1.7, marginTop: 0 }}>
        {me?.email ? <>지금 가입 이메일은 <b>{me.email}</b> 입니다. </> : null}
        가입 이메일은 로그인 아이디라, 비밀번호 확인과 <b>새 이메일로 받은 인증코드</b>가
        모두 있어야 바뀝니다. 바꾼 이메일은 기록해·준비해 로그인에도 똑같이 쓰입니다.
      </p>

      {me && !canChange && (
        <div className="notice notice-error" style={{ marginTop: 16 }}>
          관리자·학교 계정의 이메일은 고객센터에서 바꿔 드립니다.
        </div>
      )}

      {canChange && (
        <>
          {msg && (
            <div className={`notice notice-${msg.type}`} style={{ marginTop: 16 }}>{msg.text}</div>
          )}

          <form className="panel" onSubmit={send} style={{ marginTop: 16 }}>
            <div className="field">
              <label className="label" htmlFor="ce-pw">현재 비밀번호</label>
              <input id="ce-pw" className="input" type="password" value={pw}
                autoComplete="current-password" disabled={busy}
                onChange={(e) => setPw(e.target.value)} />
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label className="label" htmlFor="ce-email">새 이메일</label>
              <input id="ce-email" className="input" type="email" value={email}
                autoComplete="email" placeholder="예: student@gmail.com" disabled={busy}
                onChange={(e) => { setEmail(e.target.value); setSentTo(""); }} />
              <span style={{ display: "block", fontSize: 12, color: "var(--steel-light)", marginTop: 6, lineHeight: 1.6 }}>
                gmail.com · naver.com 처럼 끝부분까지 정확히 적었는지 한 번 더 확인해주세요.
              </span>
            </div>
            <button className="btn btn-ghost" style={{ width: "100%", marginTop: 14 }}
              disabled={busy || !pw || !email.trim()}>
              {busy && !sentTo ? "보내는 중…" : sentTo ? "인증코드 다시 받기" : "인증코드 받기"}
            </button>
          </form>

          {sentTo && (
            <form className="panel" onSubmit={confirm} style={{ marginTop: 12 }}>
              <div className="field" style={{ marginBottom: 0 }}>
                <label className="label" htmlFor="ce-code">{sentTo} 로 받은 인증코드</label>
                <input id="ce-code" className="input" inputMode="numeric" maxLength={6}
                  autoComplete="one-time-code" placeholder="6자리 숫자" value={code} disabled={busy}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
                <span style={{ display: "block", fontSize: 12, color: "var(--steel-light)", marginTop: 6, lineHeight: 1.6 }}>
                  메일이 안 보이면 스팸함도 확인해주세요.
                </span>
              </div>
              <button className="btn btn-primary" style={{ width: "100%", marginTop: 14 }}
                disabled={busy || code.length !== 6}>
                {busy ? "처리 중…" : "이메일 변경"}
              </button>
            </form>
          )}
        </>
      )}

      <p style={{ fontSize: 12, color: "var(--steel-light)", marginTop: 16, lineHeight: 1.7 }}>
        이메일을 바꾸면 휴대폰 문자와 이전 이메일로 알림이 갑니다.
        본인이 하지 않은 변경이라면 즉시 고객센터로 알려주세요.
      </p>
      <Link to="/account" className="label" style={{ display: "inline-block", marginTop: 14 }}>
        내 정보로 돌아가기
      </Link>
    </div>
  );
}
