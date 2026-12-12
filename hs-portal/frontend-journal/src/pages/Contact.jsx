import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

/** 문의하기 — 누구나(로그인하지 않아도) 궁금한 점을 남긴다(2026-11-29).
 *  관리자 화면 '개발자에게 보내기' 탭에 '문의하기 · 종류'로 들어가고, 운영실로 바로 알림이 간다.
 *  로그인한 사람은 이름·메일을 미리 채운다. */
const FALLBACK = { pub_pay: "이용권·결제", pub_howto: "사용법", pub_etc: "기타" };
const HINT = {
  pub_pay: "예: 1년권과 3년권 차이, 입금 확인, 환불 같은 궁금한 점",
  pub_howto: "예: 어느 화면에서 무엇을 하려는지 적어 주세요",
  pub_etc: "궁금한 점을 자유롭게 적어 주세요",
};

export default function Contact() {
  const [cats, setCats] = useState(FALLBACK);
  const [f, setF] = useState({ category: "pub_pay", name: "", contact: "", body: "", agree: false, website: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    document.title = "문의하기 | 기록해";
    api.contactForm().then((d) => {
      if (d?.categories) setCats(d.categories);
      setF((x) => ({ ...x, name: x.name || d?.name || "", contact: x.contact || d?.contact || "" }));
    }).catch(() => {});
  }, []);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    if (!f.name.trim() || !f.contact.trim() || f.body.trim().length < 5) {
      setMsg({ type: "error", text: "이름, 연락처, 문의 내용(5자 이상)을 적어 주세요." });
      return;
    }
    if (!f.agree) {
      setMsg({ type: "error", text: "개인정보 수집·이용에 동의해 주세요." });
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      await api.sendContact({ ...f, name: f.name.trim(), contact: f.contact.trim(), body: f.body.trim() });
      setDone(true);
      setF((x) => ({ ...x, body: "", agree: false }));
    } catch (err) {
      setMsg({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="wrap page" style={{ maxWidth: 680 }}>
      <span className="label">문의하기</span>
      <h1 style={{ marginTop: 4 }}>궁금한 점을 남겨 주세요</h1>
      <p style={{ color: "var(--steel)", lineHeight: 1.8, marginTop: 0 }}>
        이용권·결제, 사용법 등 기록해에 대해 궁금한 점을 남겨 주시면 담당자가 확인하고 적어 주신 연락처로 답변드립니다.
        로그인하지 않아도 남길 수 있어요. 학교 단체 도입은 <Link to="/pricing">서비스 금액</Link> 화면의 도입 신청을 이용해 주세요.
      </p>

      {done ? (
        <div className="panel">
          <div className="notice notice-ok">문의가 접수되었습니다. 확인한 뒤 적어 주신 연락처({f.contact})로 답변드릴게요.</div>
          <div className="row" style={{ gap: 8, marginTop: 12 }}>
            <button type="button" className="btn" onClick={() => { setDone(false); setMsg(null); }}>다른 문의 남기기</button>
            <Link to="/" className="btn btn-ghost">처음으로</Link>
          </div>
        </div>
      ) : (
        <form className="panel" onSubmit={submit} style={{ display: "grid", gap: 12 }}>
          <div className="field">
            <span className="label">문의 종류</span>
            <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
              {Object.entries(cats).map(([k, label]) => (
                <label key={k} className="row" style={{ gap: 6 }}>
                  <input type="radio" name="category" checked={f.category === k}
                    onChange={() => setF({ ...f, category: k })} /> {label}
                </label>
              ))}
            </div>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
            <label className="field"><span className="label">이름</span>
              <input className="input" value={f.name} onChange={set("name")} maxLength={60} autoComplete="name" /></label>
            <label className="field"><span className="label">답변 받을 연락처 (전화 또는 이메일)</span>
              <input className="input" value={f.contact} onChange={set("contact")} maxLength={120}
                placeholder="010-0000-0000 또는 메일 주소" autoComplete="email" /></label>
          </div>
          <label className="field"><span className="label">문의 내용</span>
            <textarea className="input" rows={6} value={f.body} onChange={set("body")} maxLength={3000}
              placeholder={HINT[f.category] || ""} /></label>
          {/* 사람에겐 안 보이는 칸 — 자동 글쓰기 거르기 */}
          <input type="text" name="website" value={f.website} onChange={set("website")} tabIndex={-1}
            autoComplete="off" aria-hidden="true"
            style={{ position: "absolute", left: "-9999px", width: 1, height: 1, opacity: 0 }} />
          <div className="meta" style={{ fontSize: 12.5, lineHeight: 1.7, background: "var(--paper, #f6f6f4)", padding: "10px 12px", borderRadius: 8 }}>
            <b>개인정보 수집·이용 안내</b><br />
            수집 항목: 이름, 연락처(전화번호 또는 이메일), 문의 내용 · 이용 목적: 문의 확인과 답변 연락 ·
            보유 기간: 처리를 마친 날부터 1년 보관 후 파기<br />
            동의하지 않을 수 있으나, 동의하지 않으면 문의를 남길 수 없습니다. 만 14세 미만은 보호자가 대신 문의해 주세요.
          </div>
          <label className="row" style={{ gap: 8, alignItems: "flex-start" }}>
            <input type="checkbox" checked={f.agree} style={{ marginTop: 4 }}
              onChange={(e) => setF({ ...f, agree: e.target.checked })} />
            <span>만 14세 이상이며, 위 개인정보 수집·이용에 동의합니다. (필수)</span>
          </label>
          {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
          <button className="btn btn-primary" disabled={busy} style={{ width: "100%" }}>
            {busy ? "보내는 중…" : "문의 보내기"}
          </button>
        </form>
      )}
      <p className="meta" style={{ marginTop: 18 }}>
        전화 070-7867-7970 · 메일 news@sinmoon.net 으로도 문의하실 수 있습니다.
      </p>
    </div>
  );
}
