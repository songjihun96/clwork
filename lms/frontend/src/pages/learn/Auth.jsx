import { useEffect, useState } from "react";
import { ConsentSummary, SiteFooter, ViewLink } from "../../components/LegalLinks";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Loading } from "../../components/ui";
import { api, deviceId, setTenantSlug, tokens } from "../../lib/api";
import { useAuth } from "../../lib/auth";

// 공용 포털에서 고른 기관을 지우고 포털 첫 화면으로
export function leaveTenant() {
  tokens.set(null);
  setTenantSlug("");
  location.href = "/";
}

function AuthShell({ title, children }) {
  const { tenant } = useAuth();
  const b = tenant?.branding || {};
  useEffect(() => { document.title = `${title} · ${b.site_title || tenant?.name || ""}`; }, [title, b.site_title, tenant?.name]);
  return (
    <main className="auth-wrap" id="main">
      <div className="auth-card">
        <div className="hero" style={{ marginBottom: 14 }}>
          <h1>{b.hero_title || tenant?.name}</h1>
          <p>{b.login_message || b.hero_text}</p>
        </div>
        <div className="card">{children}</div>
        {tenant?.via === "header" && (
          <p className="small muted" style={{ textAlign: "center", marginTop: 12 }}>
            {tenant.name} · <button className="link-btn" type="button" onClick={leaveTenant}>다른 기관 선택</button>
          </p>
        )}
        <SiteFooter className="compact" />
      </div>
    </main>
  );
}

export function Login() {
  const { login, lostReason, tenant } = useAuth();
  const [id, setId] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [choices, setChoices] = useState(null);   // 같은 계정이 여러 기관에 있을 때
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const go = async (pick) => {
    setBusy(true);
    setErr(null);
    try {
      await login(id, pw, pick);
      nav(sp.get("next") || "/", { replace: true });
    } catch (ex) {
      if (ex.code === "choose_tenant") setChoices(ex.details?.tenants || []);
      else setErr(ex.message);
    } finally {
      setBusy(false);
    }
  };
  const submit = (e) => { e.preventDefault(); go(); };
  const oauth = async (p) => {
    try { location.href = (await api.get(`/api/auth/oauth/${p}/start`)).url; } catch (ex) { setErr(ex.message); }
  };
  const names = { google: "Google", kakao: "카카오", naver: "네이버" };
  return (
    <AuthShell title="로그인">
      <h2>로그인</h2>
      {lostReason && <div className="alert warn" role="alert">{lostReason}</div>}
      {err && <div className="alert bad" role="alert">{err}</div>}
      {choices && <div className="alert info" role="status" style={{ display: "block" }}>
        <p style={{ margin: "0 0 8px" }}>여러 기관에 같은 계정이 있습니다. 들어갈 기관을 고르세요.</p>
        <div className="stack">{choices.map((t) => <button key={t.slug} type="button" className="btn block" disabled={busy} onClick={() => go(t.slug)}>{t.name}</button>)}</div>
      </div>}
      <form onSubmit={submit}>
        <label className="field"><span>아이디 또는 이메일</span><input className="input" autoComplete="username" value={id} onChange={(e) => setId(e.target.value)} required /></label>
        <label className="field"><span>비밀번호</span><input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
        <button className="btn primary block lg" disabled={busy}>{busy ? "확인 중…" : "로그인"}</button>
      </form>
      <p className="small muted" style={{ marginTop: 10 }}>비밀번호를 잊었다면 소속 기관 담당자에게 임시 비밀번호를 요청하세요.</p>
      {tenant?.oauth?.length > 0 && <><hr /><div className="stack">{tenant.oauth.map((p) => <button key={p} className="btn block" onClick={() => oauth(p)}>{names[p]}로 로그인</button>)}</div></>}
      {(tenant?.signup_mode !== "closed" || tenant?.via === "header") && <>
        <hr />
        <p className="small muted" style={{ margin: "0 0 8px", textAlign: "center" }}>계정이 없나요?</p>
        <Link className="btn block" to="/signup">회원가입</Link>
        {tenant?.signup_mode === "invite" && <p className="small muted" style={{ marginTop: 8 }}>이 기관은 초대 코드가 있어야 가입할 수 있습니다. 초대 링크를 받았다면 그 링크로 들어오세요.</p>}
      </>}
    </AuthShell>
  );
}

export function Signup() {
  const { acceptToken, tenant } = useAuth();
  const [sp] = useSearchParams();
  const code = sp.get("code") || "";
  const [inv, setInv] = useState(null);
  const [f, setF] = useState({ login_id: "", name: "", email: "", phone: "", password: "", agree_terms: false, agree_privacy: false });
  const [err, setErr] = useState(null);
  const nav = useNavigate();
  useEffect(() => {
    if (code) api.get(`/api/auth/invitations/${code}`).then((r) => { setInv(r); if (r.email) setF((x) => ({ ...x, email: r.email })); }).catch((e) => setErr(e.message));
  }, [code]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    setErr(null);
    try {
      const r = await api.post("/api/auth/signup", { ...f, email: f.email || null, phone: f.phone || null, invitation_code: code || null });
      acceptToken(r.token, r.user);
      nav("/", { replace: true });
    } catch (ex) {
      setErr(ex.details && Array.isArray(ex.details) ? ex.details.map((d) => d.message).join(", ") : ex.message);
    }
  };
  if (!code && tenant?.signup_mode !== "open") return <InviteCodeGate closed={tenant?.signup_mode === "closed"} />;
  return (
    <AuthShell title="회원가입">
      <h2>회원가입</h2>
      {inv && <div className="alert info">{inv.tenant} 초대로 가입합니다.</div>}
      {err && <div className="alert bad" role="alert">{err}</div>}
      <form onSubmit={submit}>
        <label className="field"><span>아이디 *</span><input className="input" value={f.login_id} onChange={set("login_id")} required minLength={3} pattern="[A-Za-z0-9._@\-]+" title="영문·숫자·._@- 만" /></label>
        <label className="field"><span>이름 *</span><input className="input" value={f.name} onChange={set("name")} required /></label>
        <label className="field"><span>이메일</span><input className="input" type="email" value={f.email} onChange={set("email")} readOnly={!!inv?.email} /></label>
        <label className="field"><span>휴대폰</span><input className="input" value={f.phone} onChange={set("phone")} inputMode="tel" /></label>
        <label className="field"><span>비밀번호 *</span><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={set("password")} required minLength={8} />
          <span className="hint">8자 이상, 영문·숫자·기호 중 두 가지 이상</span></label>
        <label className="check"><input type="checkbox" checked={f.agree_terms} onChange={set("agree_terms")} /> 이용약관 동의(필수)</label><ViewLink to="/terms" /><br />
        <label className="check"><input type="checkbox" checked={f.agree_privacy} onChange={set("agree_privacy")} /> 개인정보 수집·이용 동의(필수)</label><ViewLink to="/privacy" />
        <ConsentSummary />
        <button className="btn primary block lg">가입하기</button>
      </form>
    </AuthShell>
  );
}

// 공용 포털로 들어온 경우: 초대 코드가 없으면 일반 회원으로 가입하러 포털 회원가입으로
function GeneralSignupLink() {
  const { tenant } = useAuth();
  if (tenant?.via !== "header") return null;
  return (
    <p className="small muted" style={{ marginTop: 12 }}>초대 코드가 없나요?{" "}
      <button type="button" className="link-btn" onClick={() => { tokens.set(null); setTenantSlug(""); location.href = "/?tab=signup"; }}>일반 회원으로 가입하기</button></p>
  );
}

function InviteCodeGate({ closed }) {
  const nav = useNavigate();
  const [c, setC] = useState("");
  if (closed) return <AuthShell title="회원가입"><p>이 기관은 지금 가입을 받지 않습니다. 기관 담당자에게 문의하세요.</p><Link to="/login">로그인으로</Link><GeneralSignupLink /></AuthShell>;
  return (
    <AuthShell title="회원가입">
      <h2>초대 코드 입력</h2>
      <p className="muted">이 기관은 초대받은 사람만 가입할 수 있습니다. 받은 초대 링크로 들어오거나, 초대 코드를 입력하세요.</p>
      <form onSubmit={(e) => { e.preventDefault(); if (c.trim()) nav(`/signup?code=${encodeURIComponent(c.trim())}`); }}>
        <label className="field"><span>초대 코드</span><input className="input mono" value={c} onChange={(e) => setC(e.target.value)} required /></label>
        <button className="btn primary block">다음</button>
      </form>
      <p className="small muted" style={{ marginTop: 12 }}>이미 계정이 있나요? <Link to="/login">로그인</Link></p>
      <GeneralSignupLink />
    </AuthShell>
  );
}

export function OAuthDone() {
  const { provider } = useParams();
  const [sp] = useSearchParams();
  const { acceptToken } = useAuth();
  const nav = useNavigate();
  const [err, setErr] = useState(null);
  useEffect(() => {
    api.post(`/api/auth/oauth/${provider}/callback`, { code: sp.get("code"), state: sp.get("state"), device_id: deviceId() })
      .then((r) => { acceptToken(r.token, r.user); nav("/", { replace: true }); })
      .catch((e) => setErr(e.message));
  }, []); // eslint-disable-line
  return <AuthShell title="소셜 로그인">{err ? <><div className="alert bad">{err}</div><Link to="/login">로그인으로</Link></> : <Loading text="로그인 중" />}</AuthShell>;
}

export function CheckIn() {
  const [sp] = useSearchParams();
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    api.post("/api/attendance/checkin", { session_id: Number(sp.get("s")), code: sp.get("c") || "" })
      .then(setRes).catch((e) => setErr(e));
  }, []); // eslint-disable-line
  return (
    <AuthShell title="출석">
      <h2>오프라인 교육 출석</h2>
      {!res && !err && <Loading text="출석 확인 중" />}
      {res && <div className="alert good" role="status">✓ {res.status === "late" ? "지각" : "출석"} 처리되었습니다. {res.title} {res.location && `· ${res.location}`}</div>}
      {err && <div className={`alert ${err.code === "already_checked" ? "info" : "bad"}`} role="alert">{err.message}</div>}
      <Link className="btn" to="/">홈으로</Link>
    </AuthShell>
  );
}
