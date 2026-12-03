// 강사로 시작하기: 공용 주소(/start)에서 강사가 자기 강의 플랫폼을 직접 만든다.
// 무료 체험으로 바로 쓰거나, 바로 연회비를 결제한다. 강의 판매 대금은 운영자를 거치지 않는다(다음 단계에서 강사 계좌·PG 연결).
import { useEffect, useRef, useState } from "react";
import { SiteFooter, ViewLink } from "../components/LegalLinks";
import { Loading } from "../components/ui";
import { api, deviceId, setTenantSlug, tokens } from "../lib/api";
import { bytes, won } from "../lib/format";

const toSlug = (s) => s.toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "").slice(0, 60);

function SlugField({ value, onChange }) {
  const [state, setState] = useState(null);
  const seq = useRef(0);
  useEffect(() => {
    if (!value) { setState(null); return undefined; }
    const my = ++seq.current;
    const t = setTimeout(() => {
      api.get(`/api/saas/slug-check?slug=${encodeURIComponent(value)}`).then((r) => { if (my === seq.current) setState(r); }).catch(() => {});
    }, 300);
    return () => clearTimeout(t);
  }, [value]);
  return (
    <label className="field"><span>플랫폼 주소 *</span>
      <input className="input mono" value={value} onChange={(e) => onChange(toSlug(e.target.value))} required minLength={3} placeholder="예: kim-coding" />
      <span className="hint">학습자에게 보낼 주소: udlms.ggm.kr?tenant=<b>{value || "주소"}</b> · 나중에 바꾸기 어렵습니다</span>
      {state && (state.ok ? <span className="hint" style={{ color: "var(--good)" }}>✓ 쓸 수 있는 주소입니다</span>
        : <span className="hint" style={{ color: "var(--bad)" }} role="alert">{state.reason}</span>)}
    </label>
  );
}

export function Start() {
  const [cat, setCat] = useState(null);
  const [f, setF] = useState({ site_name: "", slug: "", name: "", login_id: "", email: "", phone: "", password: "",
    agree_terms: false, agree_privacy: false, agree_service: false });
  const [start, setStart] = useState("trial");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const slugTouched = useRef(false);
  useEffect(() => {
    document.title = "강사로 시작하기";
    api.get("/api/saas/plans").then(setCat).catch((e) => setErr(e.message));
  }, []);
  const set = (k) => (e) => {
    const v = e.target.type === "checkbox" ? e.target.checked : e.target.value;
    const next = { ...f, [k]: v };
    // 사이트 이름에 영문이 있으면 주소를 미리 채워 준다(직접 고치면 그다음부터는 건드리지 않음)
    if (k === "site_name" && !slugTouched.current) next.slug = toSlug(v);
    setF(next);
  };
  const plan = cat?.plans?.[0];
  const trialOk = plan && plan.trial_days > 0;
  const allAgreed = f.agree_terms && f.agree_privacy && f.agree_service;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post("/api/saas/signup", {
        ...f, phone: f.phone || null, plan_key: plan.key, start: trialOk ? start : "pay",
        device_id: deviceId(), device_label: navigator.userAgent.slice(0, 180),
      });
      setTenantSlug(r.tenant.slug);
      tokens.set(r.token);
      try { localStorage.setItem("lms_last_tenant", r.tenant.slug); } catch { /* */ }
      location.href = r.billing.state === "trial" ? "/admin" : "/admin/plan";
    } catch (ex) {
      setErr(ex.details && Array.isArray(ex.details) ? ex.details.map((d) => d.message).join(", ") : ex.message);
      setBusy(false);
    }
  };

  if (!cat && !err) return <Loading />;
  return (
    <main className="auth-wrap" id="main">
      <div style={{ width: "min(560px, 100%)" }}>
        <div className="hero" style={{ marginBottom: 14 }}>
          <h1>강사로 시작하기</h1>
          <p>내 강의 플랫폼을 만들고, 내 학생에게 강의를 팝니다.</p>
        </div>
        {plan && (
          <section className="card" style={{ marginBottom: 14 }}>
            <div className="row between"><b>{plan.name}</b><b style={{ fontSize: 18 }}>1년 {won(plan.annual_price)}</b></div>
            <p className="small muted" style={{ margin: "6px 0" }}>{plan.description}</p>
            <ul className="small" style={{ margin: 0 }}>
              <li>저장공간 {bytes(plan.storage_mb * 1024 * 1024)}{plan.max_users ? ` · 회원 ${plan.max_users}명` : " · 회원 수 제한 없음"}</li>
              {cat.addons.filter((a) => a.kind === "storage").map((a) => <li key={a.id}>더 필요하면 {a.name} 1년 {won(a.annual_price)} (기간 중간에 사면 남은 기간만큼)</li>)}
              {trialOk && <li>무료 체험 {plan.trial_days}일 (회원 {plan.trial_max_users || "-"}명 · 저장공간 {bytes((plan.trial_storage_mb || plan.storage_mb) * 1024 * 1024)})</li>}
              <li>학습자가 내는 강의 대금은 운영자를 거치지 않고 강사에게 바로 들어갑니다.</li>
            </ul>
          </section>
        )}
        <form className="card" onSubmit={submit}>
          {err && <div className="alert bad" role="alert">{err}</div>}
          <h3>플랫폼</h3>
          <label className="field"><span>플랫폼 이름 *</span><input className="input" value={f.site_name} onChange={set("site_name")} required maxLength={100} placeholder="예: 김강사 코딩 교실" /></label>
          <SlugField value={f.slug} onChange={(v) => { slugTouched.current = true; setF({ ...f, slug: v }); }} />
          <h3 style={{ marginTop: 12 }}>관리자 계정(강사 본인)</h3>
          <label className="field"><span>이름 *</span><input className="input" value={f.name} onChange={set("name")} required /></label>
          <label className="field"><span>아이디 *</span><input className="input" autoComplete="username" value={f.login_id} onChange={set("login_id")} required minLength={3} pattern="[A-Za-z0-9._@\-]+" title="영문·숫자·._@- 만" /></label>
          <label className="field"><span>이메일 *</span><input className="input" type="email" value={f.email} onChange={set("email")} required />
            <span className="hint">체험 종료·만료 안내를 이 주소로 보냅니다.</span></label>
          <label className="field"><span>휴대폰</span><input className="input" value={f.phone} onChange={set("phone")} inputMode="tel" /></label>
          <label className="field"><span>비밀번호 *</span><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={set("password")} required minLength={8} />
            <span className="hint">8자 이상, 영문·숫자·기호 중 두 가지 이상</span></label>
          {trialOk && (
            <fieldset style={{ border: 0, padding: 0, margin: "8px 0 12px", display: "grid", gap: 6 }}><legend style={{ fontWeight: 600, marginBottom: 6 }}>시작 방법</legend>
              <label className="check"><input type="radio" name="start" checked={start === "trial"} onChange={() => setStart("trial")} /> 무료 체험 {plan.trial_days}일로 시작 (결제 정보 없이)</label>
              <label className="check"><input type="radio" name="start" checked={start === "pay"} onChange={() => setStart("pay")} /> 바로 연회비 결제 ({won(plan.annual_price)})</label>
            </fieldset>
          )}
          <label className="check"><input type="checkbox" checked={f.agree_terms} onChange={set("agree_terms")} /> 이용약관 동의(필수)</label><ViewLink to="/terms" /><br />
          <label className="check"><input type="checkbox" checked={f.agree_privacy} onChange={set("agree_privacy")} /> 개인정보 수집·이용 동의(필수)</label><ViewLink to="/privacy" /><br />
          <label className="check"><input type="checkbox" checked={f.agree_service} onChange={set("agree_service")} /> 강사 서비스 이용약관 동의(연회비·환불·판매 책임, 필수)</label><ViewLink to="/terms/instructor" />
          <ul className="small muted" style={{ marginTop: 4 }}>
            <li>연회비는 1년 단위이며, 기간이 끝나면 {cat?.grace_days ?? 14}일 유예 뒤 관리 기능과 새 판매가 잠깁니다. 학습자는 이미 받은 강의를 계속 볼 수 있습니다.</li>
            <li>강의를 파는 사람은 강사 본인입니다. 판매에 필요한 신고(사업자·통신판매업 등)와 학습자 환불은 강사가 책임집니다.</li>
          </ul>
          <button className="btn primary block lg" disabled={busy || !plan || !allAgreed}>{busy ? "만드는 중…" : start === "trial" && trialOk ? "무료 체험 시작" : "만들고 결제하기"}</button>
          <p className="small muted" style={{ marginTop: 12 }}>이미 플랫폼이 있다면 <a href="/">로그인</a>하세요.</p>
        </form>
        <SiteFooter className="compact" />
      </div>
    </main>
  );
}
