import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ORG } from "../org";
import { useSeo } from "../seo";

/** 문의하기 — 누구나(로그인하지 않아도) 견적·도입, 사용법 등을 남긴다(2026-11-29).
 *  관리자 화면 '개발자에게 보내기' 탭에 '문의하기 · 종류'로 들어가고, 운영실로 바로 알림이 간다.
 *  로그인한 사람은 이름·연락처(전화가 있으면 전화)를 미리 채운다. */
const FALLBACK = { pub_quote: "견적·도입", pub_howto: "사용법", pub_etc: "기타" };
const HINT = {
  pub_quote: "예: 학교 이름, 관심 있는 플랜, 이용 기간, 궁금한 점",
  pub_howto: "예: 어느 화면에서 무엇을 하려는지 적어 주세요",
  pub_etc: "궁금한 점을 자유롭게 적어 주세요",
};

export default function Contact() {
  const [cats, setCats] = useState(FALLBACK);
  const [f, setF] = useState({ category: "pub_quote", name: "", contact: "", body: "", agree: false, website: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  useSeo({
    title: "문의하기",
    description: "우리동네 직업계고 견적·도입, 사용법 등 궁금한 점을 남겨 주세요. 로그인하지 않아도 문의할 수 있습니다.",
    path: "/contact",
  });

  useEffect(() => {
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
      setError("이름, 연락처, 문의 내용(5자 이상)을 적어 주세요.");
      return;
    }
    if (!f.agree) {
      setError("개인정보 수집·이용에 동의해 주세요.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.sendContact({ ...f, name: f.name.trim(), contact: f.contact.trim(), body: f.body.trim() });
      setDone(true);
      setF((x) => ({ ...x, body: "", agree: false }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (done) {
    return (
      <div className="wrap" style={{ maxWidth: 560, padding: "56px 0" }}>
        <span className="label">문의하기</span>
        <h1 style={{ fontSize: 24, margin: "8px 0 14px" }}>문의가 접수되었습니다</h1>
        <div className="notice notice-success">
          담당자가 확인한 뒤 적어 주신 연락처(<b>{f.contact}</b>)로 답변드립니다.
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 16 }}>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDone(false)}>다른 문의 남기기</button>
          <Link className="btn btn-ghost btn-sm" to="/">홈으로</Link>
        </div>
      </div>
    );
  }

  return (
    <div className="wrap" style={{ maxWidth: 560, padding: "56px 0" }}>
      <span className="label">문의하기</span>
      <h1 style={{ fontSize: 26, margin: "8px 0 6px" }}>궁금한 점을 남겨 주세요</h1>
      <p style={{ fontSize: 13.5, color: "var(--steel)", marginTop: 0, lineHeight: 1.8 }}>
        학교 플랜 견적·도입, 사용법 등 궁금한 점을 남겨 주시면 담당자가 확인하고 적어 주신 연락처로 답변드립니다.
        로그인하지 않아도 남길 수 있어요. 특정 학교에 묻고 싶은 점은 그 학교 페이지의 문의하기를 이용해 주세요.
      </p>

      <form onSubmit={submit} style={{ display: "grid", gap: 14, marginTop: 20 }}>
        <fieldset className="level-pick">
          <legend className="label">문의 종류</legend>
          {Object.entries(cats).map(([k, label]) => (
            <label key={k} className={`level-opt${f.category === k ? " on" : ""}`}>
              <input type="radio" name="category" value={k} checked={f.category === k}
                onChange={() => setF({ ...f, category: k })} />
              <span><b>{label}</b></span>
            </label>
          ))}
        </fieldset>
        <div className="field">
          <label className="label" htmlFor="cname">이름</label>
          <input id="cname" className="input" value={f.name} maxLength={60} autoComplete="name"
            onChange={set("name")} placeholder="예: 홍길동 (학교·기관이면 학교명과 직함도 좋아요)" />
        </div>
        <div className="field">
          <label className="label" htmlFor="ccontact">답변 받을 연락처 (전화 또는 이메일)</label>
          <input id="ccontact" className="input" value={f.contact} maxLength={120}
            onChange={set("contact")} placeholder="010-0000-0000 또는 메일 주소" />
        </div>
        <div className="field">
          <label className="label" htmlFor="cbody">문의 내용</label>
          <textarea id="cbody" className="input" rows={6} value={f.body} maxLength={3000}
            onChange={set("body")} placeholder={HINT[f.category] || ""} />
        </div>
        {/* 사람에겐 안 보이는 칸 — 자동 글쓰기 거르기 */}
        <input type="text" name="website" value={f.website} onChange={set("website")} tabIndex={-1}
          autoComplete="off" aria-hidden="true"
          style={{ position: "absolute", left: "-9999px", width: 1, height: 1, opacity: 0 }} />

        <div className="panel" style={{ margin: 0 }}>
          <div style={{ fontWeight: 600, fontSize: 14 }}>개인정보 수집·이용 안내</div>
          <ul style={{ fontSize: 13, color: "var(--steel)", lineHeight: 1.8, margin: "6px 0 0" }}>
            <li>수집 항목: 이름, 연락처(전화번호 또는 이메일), 문의 내용</li>
            <li>이용 목적: 문의 확인과 답변 연락</li>
            <li>보관 기간: 처리를 마친 날부터 1년 보관 후 파기</li>
            <li>동의하지 않을 수 있으나, 동의하지 않으면 문의를 남길 수 없습니다. 만 14세 미만은 보호자가 대신 문의해 주세요.</li>
          </ul>
        </div>
        <label style={{ display: "flex", gap: 8, alignItems: "flex-start", cursor: "pointer" }}>
          <input type="checkbox" checked={f.agree} style={{ marginTop: 3 }}
            onChange={(e) => setF({ ...f, agree: e.target.checked })} />
          <span style={{ fontSize: 13.5, lineHeight: 1.6 }}>
            만 14세 이상이며, 위 개인정보 수집·이용에 동의합니다. <b>(필수)</b>
          </span>
        </label>

        {error && <div className="notice notice-error">{error}</div>}
        <button className="btn btn-signal" disabled={busy}>
          {busy ? "보내는 중…" : "문의 보내기"}
        </button>
      </form>
      <p style={{ fontSize: 13, color: "var(--steel)", marginTop: 18, lineHeight: 1.8 }}>
        전화 {ORG.contactPhone} · 메일 {ORG.contactEmail} 으로도 문의하실 수 있습니다.
      </p>
    </div>
  );
}
