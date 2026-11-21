// 공용 포털: 기관 주소가 아닌 공용 주소(예: udlms.ggm.kr)로 들어온 학습자의 첫 화면.
// 로그인 — 기관을 몰라도 아이디·비밀번호로(같은 계정이 여러 기관에 있으면 기관을 고른다)
// 가입 — 기관을 검색해 고른 뒤 그 기관의 가입 화면으로
import { useEffect, useRef, useState } from "react";
import { ConsentSummary, SiteFooter, ViewLink } from "../../components/LegalLinks";
import { Tabs } from "../../components/ui";
import { api, deviceId, setTenantSlug, tokens } from "../../lib/api";

const MODE = { open: ["누구나 가입", "good"], invite: ["초대 코드 필요", "info"], closed: ["가입 받지 않음", ""] };

// 로고가 없을 때 첫 글자. "(주)데모산업" → "데"
const initial = (name) => (name.replace(/^\s*\([^)]*\)\s*/, "") || name).slice(0, 1);

function enter(slug, token) {
  setTenantSlug(slug);
  try { localStorage.setItem("lms_last_tenant", slug); } catch { /* */ }
  if (token) tokens.set(token);
  // 기관이 정해졌으니 새로 불러와 기관 화면(브랜딩·메뉴)으로 시작한다
  location.href = token ? "/" : "/signup";
}

function PortalLogin() {
  const [id, setId] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [choices, setChoices] = useState(null);

  const go = async (tenant) => {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post("/api/portal/login", {
        login_id: id, password: pw, tenant: tenant || null,
        device_id: deviceId(), device_label: navigator.userAgent.slice(0, 180),
      });
      if (r.platform) { tokens.setPlatform(r.token); location.href = "/platform"; return; }
      enter(r.tenant.slug, r.token);
    } catch (ex) {
      if (ex.code === "choose_tenant") {
        const list = ex.details?.tenants || [];
        let last = null;
        try { last = localStorage.getItem("lms_last_tenant"); } catch { /* */ }
        // 마지막에 쓴 기관이 목록에 있으면 묻지 않고 그 기관으로(위쪽 기관 이름에서 언제든 바꿀 수 있다)
        if (!tenant && last && list.some((t) => t.slug === last)) { go(last); return; }
        setChoices(list);
      }
      else setErr(ex.message);
      setBusy(false);
    }
  };

  if (choices) {
    return (
      <>
        <h2>기관 선택</h2>
        <p className="muted">여러 기관에 같은 계정이 있습니다. 들어갈 기관을 고르세요.</p>
        {err && <div className="alert bad" role="alert">{err}</div>}
        <ul className="portal-list">
          {choices.map((t) => (
            <li key={t.slug}>
              <button className="portal-item" disabled={busy} onClick={() => go(t.slug)}>
                <span className="portal-logo" aria-hidden="true">{initial(t.name)}</span>
                <span className="grow">{t.name}</span>
              </button>
            </li>
          ))}
        </ul>
        <button className="btn ghost block" style={{ marginTop: 10 }} onClick={() => { setChoices(null); setPw(""); }}>다시 입력</button>
      </>
    );
  }
  return (
    <form onSubmit={(e) => { e.preventDefault(); go(); }}>
      {err && <div className="alert bad" role="alert">{err}</div>}
      <label className="field"><span>아이디 또는 이메일</span><input className="input" autoComplete="username" value={id} onChange={(e) => setId(e.target.value)} required /></label>
      <label className="field"><span>비밀번호</span><input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
      <button className="btn primary block lg" disabled={busy}>{busy ? "확인 중…" : "로그인"}</button>
      <p className="small muted" style={{ marginTop: 12 }}>소속 기관을 고르지 않아도 됩니다. 계정이 있는 기관으로 바로 들어갑니다.<br />
        비밀번호를 잊었다면 소속 기관 담당자에게 임시 비밀번호를 요청하세요(일반 회원은 사이트 운영자에게).</p>
    </form>
  );
}

// 소속 기관 고르기(선택): 이름을 치면 아래에 후보가 뜨고, 고르면 이름표로 바뀐다.
function TenantPicker({ value, onChange }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const seq = useRef(0);
  useEffect(() => {
    if (!q.trim()) { setRes(null); return undefined; }
    const my = ++seq.current;
    const t = setTimeout(() => {
      api.get(`/api/portal/tenants?q=${encodeURIComponent(q.trim())}`)
        .then((r) => { if (my === seq.current) setRes(r); }).catch(() => {});
    }, 250);
    return () => clearTimeout(t);
  }, [q]);
  if (value) {
    const [label, tone] = MODE[value.signup_mode] || ["", ""];
    return (
      <div className="portal-item" style={{ cursor: "default" }}>
        {value.logo_url ? <img src={value.logo_url} alt="" /> : <span className="portal-logo" aria-hidden="true">{initial(value.name)}</span>}
        <span className="grow">{value.name}</span>
        {label && <span className={`badge ${tone}`}>{label}</span>}
        <button type="button" className="btn ghost sm" onClick={() => onChange(null)} aria-label="소속 기관 선택 지우기">✕</button>
      </div>
    );
  }
  return (
    <>
      <input className="input" type="search" placeholder="기관 이름으로 찾기" value={q} onChange={(e) => setQ(e.target.value)} aria-label="소속 기관 찾기" />
      {res && res.items.length === 0 && <p className="muted small" style={{ margin: "4px 0 0" }}>찾는 기관이 없습니다. 비워 두면 일반 회원으로 가입합니다.</p>}
      {res && res.items.length > 0 && (
        <ul className="portal-list" aria-label="찾은 기관">
          {res.items.map((t) => {
            const [label, tone] = MODE[t.signup_mode] || ["", ""];
            return (
              <li key={t.slug}>
                <button type="button" className="portal-item" onClick={() => { onChange(t); setQ(""); }}>
                  {t.logo_url ? <img src={t.logo_url} alt="" /> : <span className="portal-logo" aria-hidden="true">{initial(t.name)}</span>}
                  <span className="grow">{t.name}</span>
                  {label && <span className={`badge ${tone}`}>{label}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

// 공용 포털의 회원가입: 소속 기관·초대 코드는 선택. 둘 다 없으면 일반 회원.
// (초대 링크로 들어온 가입은 기관 화면의 /signup 이 그대로 처리한다)
function PortalSignup({ generalName }) {
  const [org, setOrg] = useState(null);
  const [f, setF] = useState({ invitation_code: "", login_id: "", name: "", email: "", phone: "", password: "", agree_terms: false, agree_privacy: false });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const needCode = org?.signup_mode === "invite" && !f.invitation_code.trim();
  const closed = org?.signup_mode === "closed";
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post("/api/portal/signup", {
        ...f, tenant: org?.slug || null, invitation_code: f.invitation_code.trim() || null,
        email: f.email || null, phone: f.phone || null,
      });
      enter(r.tenant.slug, r.token);
    } catch (ex) {
      setErr(ex.details && Array.isArray(ex.details) ? ex.details.map((d) => d.message).join(", ") : ex.message);
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit}>
      {err && <div className="alert bad" role="alert">{err}</div>}
      <div className="field"><span>소속 기관 (선택)</span>
        <TenantPicker value={org} onChange={setOrg} />
        <span className="hint">{org ? `${org.name} 소속으로 가입합니다.` : `고르지 않으면 ${generalName || "일반 회원"}으로 가입합니다.`}</span>
      </div>
      <label className="field"><span>초대 코드 {org?.signup_mode === "invite" ? "*" : "(있으면)"}</span>
        <input className="input mono" value={f.invitation_code} onChange={set("invitation_code")} placeholder="기관에서 받은 코드" />
        {org?.signup_mode === "invite" && <span className="hint">이 기관은 초대받은 사람만 가입할 수 있습니다.</span>}
      </label>
      {closed && <div className="alert warn" role="alert">{org.name}은(는) 지금 가입을 받지 않습니다. 기관 담당자에게 문의하세요.</div>}
      <label className="field"><span>아이디 *</span><input className="input" autoComplete="username" value={f.login_id} onChange={set("login_id")} required minLength={3} pattern="[A-Za-z0-9._@\-]+" title="영문·숫자·._@- 만" /></label>
      <label className="field"><span>이름 *</span><input className="input" value={f.name} onChange={set("name")} required /></label>
      <label className="field"><span>이메일</span><input className="input" type="email" value={f.email} onChange={set("email")} /></label>
      <label className="field"><span>휴대폰</span><input className="input" value={f.phone} onChange={set("phone")} inputMode="tel" /></label>
      <label className="field"><span>비밀번호 *</span><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={set("password")} required minLength={8} />
        <span className="hint">8자 이상, 영문·숫자·기호 중 두 가지 이상</span></label>
      <label className="check"><input type="checkbox" checked={f.agree_terms} onChange={set("agree_terms")} /> 이용약관 동의(필수)</label><ViewLink to="/terms" /><br />
      <label className="check"><input type="checkbox" checked={f.agree_privacy} onChange={set("agree_privacy")} /> 개인정보 수집·이용 동의(필수)</label><ViewLink to="/privacy" />
      <ConsentSummary />
      <button className="btn primary block lg" disabled={busy || needCode || closed || !f.agree_terms || !f.agree_privacy}>{busy ? "가입 중…" : "가입하기"}</button>
      <p className="small muted" style={{ marginTop: 12 }}>초대 링크를 받았다면 그 링크로 들어오면 기관이 자동으로 선택됩니다.</p>
    </form>
  );
}

export function Portal() {
  const [tab, setTab] = useState(() => (new URLSearchParams(location.search).get("tab") === "signup" ? "signup" : "login"));
  const [info, setInfo] = useState(null);
  useEffect(() => {
    // 남아 있던 기관 선택이 잘못된 것이면(삭제된 기관 등) 지운다
    setTenantSlug("");
    api.get("/api/portal/info").then(setInfo).catch(() => setInfo({ title: "온라인 학습" }));
  }, []);
  useEffect(() => { document.title = info?.title || "온라인 학습"; }, [info]);
  return (
    <main className="auth-wrap" id="main">
      <div className="auth-card">
        <div className="hero" style={{ marginBottom: 14 }}>
          <h1>{info?.title || "온라인 학습"}</h1>
          <p>로그인하거나 회원가입하세요.</p>
        </div>
        <div className="card">
          <Tabs tabs={[["login", "로그인"], ["signup", "회원가입"]]} value={tab} onChange={setTab} />
          <div style={{ marginTop: 14 }}>{tab === "login" ? <PortalLogin /> : <PortalSignup generalName={info?.general_name} />}</div>
        </div>
        <a className="card portal-start" href="/start">
          <b>강사이신가요?</b>
          <span className="small muted">내 강의 플랫폼을 만들고 직접 강의를 팔아 보세요. 무료 체험으로 시작합니다.</span>
          <span className="btn sm">강사로 시작하기 →</span>
        </a>
        <SiteFooter className="compact" />
      </div>
    </main>
  );
}
