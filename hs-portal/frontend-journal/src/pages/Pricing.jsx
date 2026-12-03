import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { RECORDS_KEPT } from "../components/RecordsKept";

/** 서비스 금액 — 학교가 계약하지 않은 학생이 혼자 가입할 때의 가격(2026-11-21 대표님 요청).
 *
 * 학년에 맞춘 '졸업까지 이용권'(1학년 3년 이용권, 2학년 2년 이용권, 3학년 1년 이용권).
 * 가격은 서버(관리자 설정)에서 받아 결제 화면과 항상 같게 한다. 서버를 못 부르면 기본값을 보인다.
 * '유료 신청하기'는 로그인 뒤 신청 화면(/subscribe)으로 간다.
 */
const DEFAULT_PLANS = [
  { months: 12, years: 1, amount: 39000, label: "1년 이용권", target: "3학년", per_year: 39000 },
  { months: 24, years: 2, amount: 69000, label: "2년 이용권", target: "2학년", per_year: 34500 },
  { months: 36, years: 3, amount: 89000, label: "3년 이용권", target: "1학년", per_year: 29666 },
];

const won = (n) => `${Number(n || 0).toLocaleString()}원`;

export default function Pricing() {
  const { user } = useAuth();
  const [plans, setPlans] = useState(DEFAULT_PLANS);
  const [trialMonths, setTrialMonths] = useState(1);

  useEffect(() => {
    const before = document.title;
    document.title = "서비스 금액 | 기록해";
    api.personalPlans().then((d) => {
      if (d.plans?.length) setPlans(d.plans);
      if (d.trial_months) setTrialMonths(d.trial_months);
    }).catch(() => {});
    return () => { document.title = before; };
  }, []);

  // 1년 환산과 할인율은 1년 이용권 값을 기준으로 계산한다.
  const base = plans.find((p) => p.years === 1)?.amount || 0;
  const perYear = (p) => {
    const v = p.amount / p.years;
    return Number.isInteger(v) ? won(v) : `약 ${won(Math.round(v / 100) * 100)}`;
  };
  // 1년 환산을 월·하루로도 보여 준다(2026-11-21 대표님 요청 — "월 3천원, 하루 100원이면 싸다"는 감).
  // 정확히 나누어떨어지지 않으면 10원(월)·1원(하루) 단위로 반올림하고 '약'을 붙인다.
  const perMonthDay = (p) => {
    const y = p.amount / p.years;
    const m = y / 12, d = y / 365;
    const mm = Number.isInteger(m) ? won(m) : `약 ${won(Math.round(m / 10) * 10)}`;
    return [`월 ${mm}`, `하루 약 ${won(Math.round(d))}`];
  };
  const off = (p) => (p.years > 1 && base ? Math.round((1 - p.amount / p.years / base) * 100) : 0);

  const applyTo = user?.role === "student" ? "/subscribe" : user ? null : "/login?next=%2Fsubscribe";

  return (
    <div className="wrap page" style={{ maxWidth: 760 }}>
      <span className="label">서비스 금액</span>
      <h1 style={{ fontSize: 26, margin: "8px 0 4px" }}>개인 가입 이용권</h1>
      <p className="meta" style={{ marginTop: 0, lineHeight: 1.7 }}>
        학교가 계약하지 않은 학생이 혼자 가입할 때의 가격이에요.
        학년에 맞춘 <b>졸업까지 이용권</b>으로, 1학년은 3년 이용권·2학년은 2년 이용권·3학년은 1년 이용권을 고르면 돼요.
      </p>

      <div style={{ overflowX: "auto", marginTop: 20 }}>
        <table className="table">
          <thead>
            <tr><th>이용권</th><th>가격 (부가세 포함)</th><th>1년 환산</th></tr>
          </thead>
          <tbody>
            {plans.map((p) => (
              <tr key={p.months}>
                <td style={{ whiteSpace: "nowrap" }}><b>{p.label}</b></td>
                <td style={{ whiteSpace: "nowrap" }}><b>{won(p.amount)}</b></td>
                <td>
                  {perYear(p)}
                  {off(p) > 0 && <span className="meta" style={{ marginLeft: 6, whiteSpace: "nowrap" }}>(약 {off(p)}% 할인)</span>}
                  <div className="meta" style={{ fontSize: 13, marginTop: 2 }}>
                    <span style={{ whiteSpace: "nowrap" }}>{perMonthDay(p)[0]}</span>
                    {" · "}
                    <span style={{ whiteSpace: "nowrap" }}>{perMonthDay(p)[1]}</span>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{ display: "grid", gap: 22, marginTop: 28 }}>
        <section>
          <h2 style={{ fontSize: 16, marginBottom: 6 }}>{trialMonths}개월 무료 체험</h2>
          <p style={{ margin: 0, fontSize: 14.5, lineHeight: 1.85, color: "var(--steel)" }}>
            개인 가입 학생은 가입 후 {trialMonths}개월 동안 무료로 써 볼 수 있어요.
            무료 체험이 끝나면 화면에 유료 전환 안내가 나오고, '유료 신청'에서 1·2·3년 이용권 중 하나를 고르면 돼요.
            처음부터 유료로 쓰고 싶다면 바로 신청해도 돼요.
          </p>
        </section>
        {/* 2026-11-22 대표님 요청 — 결제하지 않으면 기록은 어떻게 되는지·받는 방법 */}
        <section>
          <h2 style={{ fontSize: 16, marginBottom: 6 }}>결제하지 않으면 기록은?</h2>
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 14.5, lineHeight: 1.85, color: "var(--steel)" }}>
            {RECORDS_KEPT.map((t) => <li key={t}>{t}</li>)}
            <li>내려받는 곳: 로그인 → 내 정보 → <b>내 기록 내려받기</b> (일지는 한 파일로, 자기소개서·면접 질문은 한 편씩 PDF·Word)</li>
          </ul>
        </section>
        <section>
          <h2 style={{ fontSize: 16, marginBottom: 6 }}>신청 방법</h2>
          <p style={{ margin: 0, fontSize: 14.5, lineHeight: 1.85, color: "var(--steel)" }}>
            이용권을 고르고 이름·전화번호·입금자명을 적어 신청하면 입금 계좌와 예금주, 문의 전화번호를 알려 드려요.
            입금을 확인하면 이용권이 열립니다. 결제는 기록해 웹사이트에서 해요(앱에서는 웹으로 넘어가요).
            미성년자는 신청할 때 보호자 동의를 받아요.
          </p>
        </section>
        {/* 개인 유료 신청 — 개인 가입 설명이 끝나고 '학교 단체 도입' 제목 바로 위(2026-11-21 대표님 요청).
            로그인 뒤 신청 화면으로 간다. */}
        {applyTo && (
          <div>
            <Link className="btn btn-primary" to={applyTo}>유료 신청하기</Link>
            {!user && (
              <span className="meta" style={{ marginLeft: 10 }}>
                처음이면 <Link to="/signup">가입</Link>부터 해 주세요. 가입하면 {trialMonths}개월 동안 무료예요.
              </span>
            )}
          </div>
        )}
        <section>
          <h2 style={{ fontSize: 26, margin: "12px 0 6px" }}>학교 단체 도입</h2>
          <p style={{ margin: 0, fontSize: 14.5, lineHeight: 1.85, color: "var(--steel)" }}>
            학교에서 단체로 도입하면 학생 1인당 가격이 개인 가입보다 낮고, 예비 신입생 서비스 준비해도 함께 쓸 수 있어요.
            아래 버튼으로 바로 신청하시면(가입 없이) 담당자가 연락드려요. 전화·메일 문의는 news@sinmoon.net · 070-7867-7970.
          </p>
          <AdoptionForm />
        </section>
      </div>

      <p className="meta" style={{ marginTop: 28 }}>
        중도 해지·환불 기준은 <Link to="/refund">환불 규정</Link>을 확인해 주세요.
        이용권·결제에 궁금한 점이 있으면 <Link to="/contact">문의하기</Link>로 남겨 주세요.
      </p>
    </div>
  );
}

/** 학교 단체 도입 신청 — 로그인·가입 없이 바로 적어 보낸다(2026-11-21 대표님 요청).
 *  기록해 관리자 화면 '개발자에게 보내기' 탭에 '학교 단체 도입 신청'으로 들어가고 알림 메일도 간다. */
function AdoptionForm() {
  const empty = { school_name: "", contact_name: "", phone: "", email: "", message: "" };
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(empty);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await api.schoolAdoption(f);
      setF(empty);
      setMsg({ type: "ok", text: "신청이 접수되었습니다. 담당자가 확인한 뒤 적어 주신 연락처로 연락드릴게요." });
    } catch (e2) {
      setMsg({ type: "error", text: e2.message });
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <div style={{ marginTop: 12 }}>
        <button type="button" className="btn btn-primary" style={{ lineHeight: 1.3 }} onClick={() => setOpen(true)}>학교 단체 도입 신청</button>
        {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 10 }}>{msg.text}</div>}
      </div>
    );
  }
  return (
    <form className="panel" onSubmit={submit} style={{ marginTop: 12, display: "grid", gap: 10 }}>
      <h3 style={{ margin: 0, fontSize: 15 }}>학교 단체 도입 신청</h3>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
        <label className="field"><span className="label">학교명</span>
          <input className="input" value={f.school_name} onChange={set("school_name")} required maxLength={120} /></label>
        <label className="field"><span className="label">담당자 이름</span>
          <input className="input" value={f.contact_name} onChange={set("contact_name")} required maxLength={60} /></label>
        <label className="field"><span className="label">담당자 전화번호</span>
          <input className="input" type="tel" value={f.phone} onChange={set("phone")} required maxLength={20}
            placeholder="010-0000-0000" /></label>
        <label className="field"><span className="label">이메일 주소</span>
          <input className="input" type="email" value={f.email} onChange={set("email")} required maxLength={120} /></label>
      </div>
      <label className="field"><span className="label">문의 내용</span>
        <textarea className="input" rows={4} value={f.message} onChange={set("message")} maxLength={3000}
          placeholder="예: 학생 수, 도입 희망 시기, 궁금한 점" /></label>
      <p className="meta" style={{ margin: 0, fontSize: 12.5 }}>
        적어 주신 정보는 도입 상담 연락에만 씁니다.
      </p>
      {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn btn-primary" disabled={busy}>{busy ? "보내는 중…" : "신청 보내기"}</button>
        <button type="button" className="btn btn-ghost" onClick={() => { setOpen(false); }}>닫기</button>
      </div>
    </form>
  );
}
