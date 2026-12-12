// 휴대폰 문자 인증 칸(2026-11-18). 학교 연결·내 정보에서 연락처를 새로 넣거나 바꿀 때 쓴다.
// 인증을 마치면 onVerified(token, phone) 를 부른다. 번호를 고치면 인증이 풀린다.
import { useState } from "react";
import { api, normPhone } from "../api";
import { Icon } from "../ui";

export default function PhoneVerify({ id = "pv", label = "휴대폰 번호", email = "", phone, onPhone, onVerified }) {
  const [pv, setPv] = useState({ sent: false, code: "", token: "", phone: "", busy: false, msg: "", err: "" });
  const verified = pv.token && pv.phone === normPhone(phone);

  async function send() {
    const p = normPhone(phone);
    if (!p) return setPv({ ...pv, err: "휴대폰 번호를 010-1234-5678 형식으로 입력해 주세요.", msg: "" });
    setPv({ ...pv, busy: true, err: "", msg: "" });
    try {
      const r = await api.post("/auth/phone/send", { phone: p, email });
      setPv({ sent: true, code: "", token: "", phone: "", busy: false, err: "",
        msg: `${r.sent_to || "입력한 번호"}로 인증번호를 보냈어요. ${r.ttl_min}분 안에 입력해 주세요.` });
    } catch (ex) { setPv((x) => ({ ...x, busy: false, err: ex.message })); }
  }
  async function check() {
    const p = normPhone(phone);
    if (!/^\d{6}$/.test(pv.code.trim())) return setPv({ ...pv, err: "인증번호 6자리를 입력해 주세요." });
    setPv({ ...pv, busy: true, err: "" });
    try {
      const r = await api.post("/auth/phone/verify", { phone: p, code: pv.code.trim() });
      setPv({ ...pv, busy: false, token: r.phone_token, phone: p, err: "", msg: "휴대폰 인증을 마쳤어요." });
      onVerified && onVerified(r.phone_token, p);
    } catch (ex) { setPv((x) => ({ ...x, busy: false, err: ex.message })); }
  }

  return (
    <>
      <label className="field" htmlFor={id}>{label} <span className="muted small">(문자 인증)</span>
        <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
          <input type="tel" id={id} maxLength={13} inputMode="numeric" autoComplete="tel" placeholder="010-1234-5678"
            value={phone} onChange={(e) => onPhone(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
          <button type="button" className="btn" onClick={send} disabled={pv.busy || verified}>
            {verified ? "인증 완료" : pv.sent ? "다시 받기" : "인증번호 받기"}</button>
        </span>
      </label>
      {pv.sent && !verified ? (
        <label className="field" htmlFor={id + "Code"}>인증번호
          <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
            <input type="text" id={id + "Code"} maxLength={6} inputMode="numeric" autoComplete="one-time-code" placeholder="6자리"
              value={pv.code} onChange={(e) => setPv({ ...pv, code: e.target.value.replace(/\D/g, "") })} style={{ flex: 1, minWidth: 0 }} />
            <button type="button" className="btn primary" onClick={check} disabled={pv.busy}>확인</button>
          </span>
        </label>
      ) : null}
      {pv.err ? <span className="small" role="alert" style={{ color: "var(--bad)" }}>{pv.err}</span>
        : pv.msg ? <span className="small" style={{ color: verified ? "var(--good)" : "var(--muted)" }}>{verified ? <><Icon name="check" size={14} /> </> : null}{pv.msg}</span> : null}
    </>
  );
}
