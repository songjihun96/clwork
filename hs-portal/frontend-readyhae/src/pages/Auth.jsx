// 로그인·가입·비밀번호 찾기·비밀번호 설정(선생님 초대)
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api, LINKS, normPhone, validEmail } from "../api";
import { homeOf, useAuth } from "../App";
import SchoolPick, { schoolPickBody, schoolPickError } from "../components/SchoolPick";
import { Icon, useToast } from "../ui";

function Hero() {
  return (
    <section className="auth-hero">
      <div className="auth-hero-top">
        <div>
          <span className="logo">준비해 <em>ㅈㅂ</em></span>
          <h1 style={{ marginTop: 28 }}>&lsquo;준비해&rsquo;를 통해 입학을 준비하고<br />3년간의 학교생활도 계획해요!</h1>
          <p>특성화고·마이스터고 합격생이 입학 전에 우리 학교를 알고, 전공 기초를 공부하고, 3년 학교생활을 미리 그려 보는 곳이에요.</p>
        </div>
        {/* 학생 사용법 영상(2026-11-29 사용자 요청). 누르기 전엔 받지 않는다(preload=none). */}
        <figure className="auth-howto">
          <video src="/video/readyhae_howto.mp4" poster="/video/readyhae_howto.jpg" controls preload="none" playsInline
            aria-label="준비해 사용법 영상" />
          <figcaption>준비해 사용법 영상 · 4분</figcaption>
        </figure>
      </div>
      <ul>
        <li><b>우리학교활용능력1급</b>1~4차시 영상을 보고 배운 점을 정리해요</li>
        <li><b>입학전 공부하기</b>전공 영어단어·기초수학·전공용어·자격증</li>
        <li><b>3년 플랜</b>3년 목표부터 이번 주 할 일까지 한 번에</li>
        <li><b>학교에 질문하기</b>궁금한 점을 학교·학과 선생님께 바로</li>
      </ul>
      <p className="family">준비해 계정은 <a href={LINKS.udj} target="_blank" rel="noopener noreferrer" style={{ color: "inherit" }}>우리동네 직업계고</a>·<a href={LINKS.diary} target="_blank" rel="noopener noreferrer" style={{ color: "inherit" }}>기록해</a>와 같은 계정이에요. 한 번 가입하면 세 곳 모두 같은 이메일·비밀번호로 로그인할 수 있어요.</p>
    </section>
  );
}

export function Login() {
  const { signIn } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [params] = useSearchParams();
  const [form, setForm] = useState({ email: "", password: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const code = (params.get("code") || "").toUpperCase();

  async function submit(e) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const res = await api.post("/auth/login", form);
      signIn(res);
      const from = loc.state?.from && !loc.state.from.startsWith("/login") ? loc.state.from : null;
      const goConnect = res.user.role === "student" && !res.user.connected && code;
      nav(goConnect ? `/connect?code=${encodeURIComponent(code)}` : from || homeOf(res.user), { replace: true });
    } catch (ex) {
      setErr(ex.message);
    }
    setBusy(false);
  }

  return (
    <div className="auth-wrap">
      <Hero />
      <div className="auth-side">
        <form className="auth-card form" onSubmit={submit}>
          <h2>로그인</h2>
          <div className="hint">우리동네 직업계고 통합 계정으로 들어와요. 우리동네 직업계고·기록해 계정이 있으면 따로 가입하지 않고 그 이메일·비밀번호로 바로 로그인하세요.</div>
          <label className="field" htmlFor="lEmail">이메일
            <input type="email" id="lEmail" required autoComplete="email" value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </label>
          <label className="field" htmlFor="lPw">비밀번호
            <input type="password" id="lPw" required autoComplete="current-password" value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </label>
          {err ? <p className="err" role="alert">{err}</p> : null}
          <button className="btn primary" type="submit" disabled={busy}>{busy ? "확인하는 중…" : "로그인"}</button>
          <div className="auth-links">
            <Link to={code ? `/join?code=${encodeURIComponent(code)}` : "/join"}>계정이 없어요 · 통합 계정 만들기</Link>
            <Link to="/forgot">비밀번호 찾기</Link>
          </div>
          {/* 통합 계정 설명(2026-12-05 강승구 선생님 의견, 출근해·기록해와 같은 내용) */}
          <details className="small" style={{ background: "rgba(0,0,0,.04)", borderRadius: 12, padding: "10px 14px", lineHeight: 1.65 }}>
            <summary style={{ cursor: "pointer", fontWeight: 700 }}>왜 통합 계정인가요?</summary>
            <p style={{ margin: "8px 0 0" }}>
              우리동네 직업계고·준비해·기록해·출근해는 계정 하나로 함께 써요. 지금 한 곳만 쓰고 있어도 그 계정 그대로 로그인하면 되고,
              1학년 준비해 → 2학년 기록해 → 3학년 출근해로 넘어갈 때 다시 가입하지 않아도 돼요.
            </p>
            <p style={{ margin: "6px 0 0" }}>계정이 없다면 '통합 계정 만들기'를 누르세요. 여기서 한 번 가입하면 네 곳 모두 그 계정으로 로그인해요.</p>
          </details>
          {code ? <p className="small muted" style={{ margin: 0 }}>로그인하면 학교 코드 {code} 등록 화면으로 이어져요.</p> : null}
          <p className="small muted" style={{ margin: 0 }}>선생님 계정은 학교 총괄 선생님(또는 준비해 운영팀)이 만들어 드려요. 메일로 받은 링크에서 비밀번호를 정한 뒤 로그인해 주세요.</p>
          {/* 학교 도입 문의를 눈에 띄게(2026-11-21): 문장 속 링크 대신 버튼으로 */}
          <div className="auth-apply">
            <span className="small muted">우리 학교도 준비해를 쓰고 싶다면</span>
            <Link className="btn yellow" to="/apply">학교 이용권 신청</Link>
          </div>
        </form>
      </div>
    </div>
  );
}

export function Join() {
  const [params] = useSearchParams();
  const { signIn } = useAuth();
  const nav = useNavigate();
  const [code, setCode] = useState((params.get("code") || "").toUpperCase());
  const [info, setInfo] = useState(null);
  const [codeErr, setCodeErr] = useState("");
  const [f, setF] = useState({ name: "", phone: "", email: "", password: "", password2: "", major_id: "", grade: "",
    birth: "", guardian: "", notify: false, privacy: false, terms: false });
  const [childDone, setChildDone] = useState(null);   // 만 14세 미만: 보호자 동의 안내
  const [err, setErr] = useState("");
  const [hasAccount, setHasAccount] = useState(false);
  const [busy, setBusy] = useState(false);
  // 휴대폰 인증(2026-11-18): 우리동네 직업계고 가입과 같은 문자 인증. 인증한 번호로만 계정이 만들어진다.
  const [pv, setPv] = useState({ sent: false, sentTo: "", code: "", token: "", phone: "", busy: false, msg: "", err: "" });

  useEffect(() => {
    const c = code.trim();
    setInfo(null); setCodeErr("");
    if (c.length < 7) return undefined;
    const t = setTimeout(() => {
      api.get(`/join/code/${encodeURIComponent(c)}`)
        .then((d) => setInfo(d))
        .catch((e) => setCodeErr(e.message));
    }, 300);
    return () => clearTimeout(t);
  }, [code]);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const verified = pv.token && pv.phone === normPhone(f.phone);
  const age = ageOf(f.birth);
  const isChild = age !== null && age < 14;

  async function sendCode() {
    const phone = normPhone(f.phone);
    if (!phone) return setPv({ ...pv, err: "연락처를 010-1234-5678 형식으로 입력해 주세요.", msg: "" });
    if (!validEmail(f.email)) return setPv({ ...pv, err: "이메일을 먼저 입력해 주세요(인증번호를 메일로 보낼 수도 있어요).", msg: "" });
    setPv({ ...pv, busy: true, err: "", msg: "" });
    try {
      const r = await api.post("/auth/phone/send", { phone, email: f.email.trim() });
      setPv({ sent: true, sentTo: r.sent_to, code: "", token: "", phone: "", busy: false, err: "",
        msg: `${r.sent_to || "입력한 번호"}로 인증번호를 보냈어요. ${r.ttl_min}분 안에 입력해 주세요.` });
    } catch (ex) { setPv((x) => ({ ...x, busy: false, err: ex.message })); }
  }

  async function verifyCode() {
    const phone = normPhone(f.phone);
    if (!/^\d{6}$/.test(pv.code.trim())) return setPv({ ...pv, err: "인증번호 6자리를 입력해 주세요." });
    setPv({ ...pv, busy: true, err: "" });
    try {
      const r = await api.post("/auth/phone/verify", { phone, code: pv.code.trim() });
      setPv({ ...pv, busy: false, token: r.phone_token, phone, err: "", msg: "휴대폰 인증을 마쳤어요." });
    } catch (ex) { setPv((x) => ({ ...x, busy: false, err: ex.message })); }
  }
  const loginLink = code ? `/login?code=${encodeURIComponent(code)}` : "/login";

  async function submit(e) {
    e.preventDefault();
    setErr(""); setHasAccount(false);
    if (code.trim() && !info) return setErr("학교 코드를 확인하지 못했어요. 코드를 고치거나 칸을 비우고 나중에 등록해도 돼요.");
    const phone = normPhone(f.phone);
    if (f.name.trim().length < 2) return setErr("이름을 입력해 주세요.");
    if (!phone) return setErr("연락처를 010-1234-5678 형식으로 입력해 주세요.");
    if (!validEmail(f.email)) return setErr("이메일 형식이 올바르지 않아요.");
    if (age === null || age < 0 || age > 120) return setErr("생년월일을 입력해 주세요.");
    if (isChild && !validEmail(f.guardian)) return setErr("만 14세 미만은 보호자(부모님) 이메일이 필요해요.");
    if (!verified) return setErr("휴대폰 인증을 먼저 해 주세요.");
    const pickErr = schoolPickError(info, f);
    if (pickErr) return setErr(pickErr);
    if (f.password.length < 8) return setErr("비밀번호는 8자 이상이어야 해요.");
    if (f.password !== f.password2) return setErr("비밀번호 확인이 맞지 않아요.");
    if (!f.notify) return setErr("알림 받기에 동의해야 가입할 수 있어요.");
    if (!f.privacy || !f.terms) return setErr("이용약관과 개인정보 수집·이용에 동의해 주세요.");
    setBusy(true);
    try {
      const res = await api.post("/auth/join", {
        code: info ? info.code : "", name: f.name.trim(), phone, email: f.email.trim(), password: f.password,
        ...(info ? schoolPickBody(f) : { major_id: null }), notify_consent: f.notify, privacy_consent: f.privacy, terms_consent: f.terms,
        phone_token: pv.token, birth_date: f.birth, guardian_email: isChild ? f.guardian.trim() : "",
      });
      if (res.guardian_consent_required) { setChildDone(res); setBusy(false); return; }
      signIn(res);
      nav("/home", { replace: true });
    } catch (ex) {
      setErr(ex.message);
      if (ex.status === 409) setHasAccount(true);
    }
    setBusy(false);
  }

  if (childDone) {
    return (
      <div className="auth-solo">
        <div className="auth-card form">
          <Link className="logo" to="/login">준비해 <em>ㅈㅂ</em></Link>
          <h2>보호자 동의를 기다리고 있어요</h2>
          <p style={{ margin: 0 }}>만 14세 미만은 보호자(법정대리인)의 동의가 있어야 가입할 수 있어요.
            <b> {childDone.guardian_email}</b>로 동의 요청 메일을 보냈어요. 보호자가 메일의 링크에서 동의하면 로그인할 수 있어요.</p>
          {info ? <p className="small muted" style={{ margin: 0 }}>학교 코드({info.code})는 로그인한 뒤 '학교 연결'에서 다시 넣어 주세요.</p> : null}
          <div className="row"><Link className="btn primary" to="/login">로그인 화면으로</Link></div>
        </div>
      </div>
    );
  }
  return (
    <div className="auth-solo">
      <form className="auth-card form" onSubmit={submit} noValidate>
        <Link className="logo" to="/login">준비해 <em>ㅈㅂ</em></Link>
        <div>
          <h2>{info ? `${info.school} 학생 가입` : "준비해 가입"}</h2>
          <p className="lead" style={{ margin: "4px 0 0" }}>학교 코드는 지금 넣어도 되고, 가입한 뒤 언제든 등록해도 돼요.</p>
        </div>
        <div className="hint">우리동네 직업계고·기록해 계정이 이미 있나요? 가입할 필요 없이 <Link to={loginLink}>그 계정으로 로그인</Link>하세요.</div>

        <label className="field" htmlFor="jCode">학교 코드 <span className="muted small">(선택 · 나중에 등록 가능)</span>
          <input type="text" id="jCode" maxLength={12} autoComplete="off" value={code}
            style={{ textTransform: "uppercase", letterSpacing: ".08em", fontWeight: 700 }} placeholder="예: OOT-7KQ2M"
            onChange={(e) => setCode(e.target.value.toUpperCase())} />
          {codeErr ? <span className="small" style={{ color: "var(--bad)" }}>{codeErr}</span> : null}
          {info ? <span className="small" style={{ color: "var(--good)" }}>{info.school} 학교 코드예요. 아래에서 학과·학년을 골라 주세요.</span> : null}
        </label>
        {info ? <SchoolPick info={info} f={f} onChange={setF} idPrefix="j" /> : null}

        <label className="field" htmlFor="jName">이름 <span className="muted small">(필수)</span>
          <input type="text" id="jName" maxLength={20} autoComplete="name" value={f.name} onChange={set("name")} />
        </label>
        <label className="field" htmlFor="jBirth">생년월일 <span className="muted small">(필수)</span>
          <input type="date" id="jBirth" max={new Date().toISOString().slice(0, 10)} value={f.birth} onChange={set("birth")} />
        </label>
        {isChild ? (
          <label className="field" htmlFor="jGuardian">보호자(부모님) 이메일 <span className="muted small">(만 14세 미만 필수)</span>
            <input type="email" id="jGuardian" maxLength={80} autoComplete="off" value={f.guardian} onChange={set("guardian")} />
            <span className="small muted">만 14세 미만은 보호자 동의를 받아야 해요. 이 주소로 동의 요청 메일이 가요.</span>
          </label>
        ) : null}
        <label className="field" htmlFor="jEmail">이메일 <span className="muted small">(필수 · 로그인 아이디)</span>
          <input type="email" id="jEmail" maxLength={80} autoComplete="email" placeholder="알림을 받을 이메일 주소" value={f.email} onChange={set("email")} />
        </label>
        <label className="field" htmlFor="jPw">비밀번호 <span className="muted small">(8자 이상)</span>
          <input type="password" id="jPw" autoComplete="new-password" value={f.password} onChange={set("password")} />
        </label>
        <label className="field" htmlFor="jPw2">비밀번호 확인
          <input type="password" id="jPw2" autoComplete="new-password" value={f.password2} onChange={set("password2")} />
        </label>
        <label className="field" htmlFor="jPhone">휴대폰 번호 <span className="muted small">(필수 · 문자 인증)</span>
          <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
            <input type="tel" id="jPhone" maxLength={13} inputMode="numeric" autoComplete="tel" placeholder="010-1234-5678"
              value={f.phone} onChange={set("phone")} style={{ flex: 1, minWidth: 0 }} />
            <button type="button" className="btn" onClick={sendCode} disabled={pv.busy || verified}>
              {verified ? "인증 완료" : pv.sent ? "다시 받기" : "인증번호 받기"}</button>
          </span>
        </label>
        {pv.sent && !verified ? (
          <label className="field" htmlFor="jPhoneCode">인증번호
            <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
              <input type="text" id="jPhoneCode" maxLength={6} inputMode="numeric" autoComplete="one-time-code" placeholder="6자리"
                value={pv.code} onChange={(e) => setPv({ ...pv, code: e.target.value.replace(/\D/g, "") })} style={{ flex: 1, minWidth: 0 }} />
              <button type="button" className="btn primary" onClick={verifyCode} disabled={pv.busy}>확인</button>
            </span>
          </label>
        ) : null}
        {pv.err ? <span className="small" role="alert" style={{ color: "var(--bad)" }}>{pv.err}</span>
          : pv.msg ? <span className="small" style={{ color: verified ? "var(--good)" : "var(--muted)" }}>{verified ? <><Icon name="check" size={14} /> </> : null}{pv.msg}</span> : null}

        <label className="check" htmlFor="jNotify"><input type="checkbox" id="jNotify" checked={f.notify} onChange={set("notify")} />
          <span>공지사항과 게시판(학교정보·학과별)에 새 글이 올라오면 이메일로 알림 받기 <b>(필수)</b></span></label>
        <label className="check" htmlFor="jTerms"><input type="checkbox" id="jTerms" checked={f.terms} onChange={set("terms")} />
          <span><Link to="/terms" target="_blank">이용약관</Link>에 동의합니다 <b>(필수)</b></span></label>
        <label className="check" htmlFor="jPrivacy"><input type="checkbox" id="jPrivacy" checked={f.privacy} onChange={set("privacy")} />
          <span><Link to="/privacy" target="_blank">개인정보 수집·이용</Link>에 동의하고, 학교에 연결되면 학교가 내 학습 기록(시청 현황·작성 내용·3년 플랜·질문)을 확인하는 데 동의합니다 <b>(필수)</b></span></label>

        {err ? <p className="err" role="alert">{err}{hasAccount ? <> <Link to={loginLink}>로그인하러 가기</Link></> : null}</p> : null}
        <div className="row">
          <button className="btn primary" type="submit" disabled={busy}>{busy ? "가입하는 중…" : "가입하기"}</button>
          <Link className="btn" to="/login">돌아가기</Link>
        </div>
        <p className="small muted" style={{ margin: 0 }}>가입하면 같은 이메일·비밀번호로 우리동네 직업계고와 기록해에도 로그인할 수 있어요.</p>
      </form>
    </div>
  );
}

// 만 나이(생년월일 'YYYY-MM-DD'). 비어 있거나 틀리면 null
function ageOf(birth) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(birth || "");
  if (!m) return null;
  const t = new Date();
  let a = t.getFullYear() - Number(m[1]);
  if (t.getMonth() + 1 < Number(m[2]) || (t.getMonth() + 1 === Number(m[2]) && t.getDate() < Number(m[3]))) a -= 1;
  return a;
}

export function Forgot() {
  const toast = useToast();
  const nav = useNavigate();
  const [step, setStep] = useState(1);
  const [f, setF] = useState({ email: "", code: "", pw: "", pw2: "" });
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(e) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const r = await api.post("/auth/forgot", { email: f.email.trim() });
      setMsg(r.message); setStep(2);
    } catch (ex) { setErr(ex.message); }
    setBusy(false);
  }
  async function reset(e) {
    e.preventDefault();
    setErr("");
    if (f.pw.length < 8) return setErr("새 비밀번호는 8자 이상이어야 해요.");
    if (f.pw !== f.pw2) return setErr("비밀번호 확인이 맞지 않아요.");
    setBusy(true);
    try {
      const r = await api.post("/auth/reset", { email: f.email.trim(), code: f.code.trim(), new_password: f.pw });
      toast(r.message);
      nav("/login", { replace: true });
    } catch (ex) { setErr(ex.message); }
    setBusy(false);
  }

  return (
    <div className="auth-solo">
      {step === 1 ? (
        <form className="auth-card form" onSubmit={send}>
          <Link className="logo" to="/login">준비해 <em>ㅈㅂ</em></Link>
          <h2>비밀번호 찾기</h2>
          <p className="lead" style={{ margin: 0 }}>가입한 이메일로 6자리 인증코드를 보내 드려요.</p>
          <label className="field" htmlFor="fEmail">이메일
            <input type="email" id="fEmail" required autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          </label>
          {err ? <p className="err" role="alert">{err}</p> : null}
          <div className="row"><button className="btn primary" type="submit" disabled={busy}>인증코드 받기</button><Link className="btn" to="/login">돌아가기</Link></div>
          <p className="small muted" style={{ margin: 0 }}>바꾼 비밀번호는 우리동네 직업계고·기록해 로그인에도 똑같이 적용돼요.</p>
        </form>
      ) : (
        <form className="auth-card form" onSubmit={reset}>
          <Link className="logo" to="/login">준비해 <em>ㅈㅂ</em></Link>
          <h2>새 비밀번호 정하기</h2>
          <div className="hint">{msg}</div>
          <label className="field" htmlFor="fCode">인증코드 6자리
            <input type="text" id="fCode" required inputMode="numeric" maxLength={6} autoComplete="one-time-code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
          </label>
          <label className="field" htmlFor="fPw">새 비밀번호 <span className="muted small">(8자 이상)</span>
            <input type="password" id="fPw" required autoComplete="new-password" value={f.pw} onChange={(e) => setF({ ...f, pw: e.target.value })} />
          </label>
          <label className="field" htmlFor="fPw2">새 비밀번호 확인
            <input type="password" id="fPw2" required autoComplete="new-password" value={f.pw2} onChange={(e) => setF({ ...f, pw2: e.target.value })} />
          </label>
          {err ? <p className="err" role="alert">{err}</p> : null}
          <div className="row"><button className="btn primary" type="submit" disabled={busy}>비밀번호 바꾸기</button><button className="btn" type="button" onClick={() => setStep(1)}>코드 다시 받기</button></div>
        </form>
      )}
    </div>
  );
}

export function SetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const toast = useToast();
  const nav = useNavigate();
  const [who, setWho] = useState(null);
  const [err, setErr] = useState("");
  const [pw, setPw] = useState({ a: "", b: "" });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get(`/auth/invite/${encodeURIComponent(token)}`).then(setWho).catch((e) => setErr(e.message));
  }, [token]);

  async function submit(e) {
    e.preventDefault();
    setErr("");
    if (pw.a.length < 8) return setErr("비밀번호는 8자 이상이어야 해요.");
    if (pw.a !== pw.b) return setErr("비밀번호 확인이 맞지 않아요.");
    setBusy(true);
    try {
      await api.post(`/auth/invite/${encodeURIComponent(token)}`, { new_password: pw.a });
      toast("비밀번호를 정했어요. 이제 로그인해 주세요.");
      nav("/login", { replace: true });
    } catch (ex) { setErr(ex.message); }
    setBusy(false);
  }

  return (
    <div className="auth-solo">
      <form className="auth-card form" onSubmit={submit}>
        <Link className="logo" to="/login">준비해 <em>ㅈㅂ</em></Link>
        <h2>비밀번호 설정</h2>
        {who ? <p className="lead" style={{ margin: 0 }}>{who.name} 선생님({who.email}), 준비해에서 쓸 비밀번호를 정해 주세요.</p> : null}
        {!who && err ? <p className="err" role="alert">{err}</p> : null}
        {who ? (
          <>
            <label className="field" htmlFor="sPw">비밀번호 <span className="muted small">(8자 이상)</span>
              <input type="password" id="sPw" required autoComplete="new-password" value={pw.a} onChange={(e) => setPw({ ...pw, a: e.target.value })} />
            </label>
            <label className="field" htmlFor="sPw2">비밀번호 확인
              <input type="password" id="sPw2" required autoComplete="new-password" value={pw.b} onChange={(e) => setPw({ ...pw, b: e.target.value })} />
            </label>
            {err ? <p className="err" role="alert">{err}</p> : null}
            <button className="btn primary" type="submit" disabled={busy}>비밀번호 정하기</button>
            <p className="small muted" style={{ margin: 0 }}>이 계정은 우리동네 직업계고 계정이라 같은 이메일·비밀번호로 우리동네 직업계고와 기록해에도 로그인돼요.</p>
          </>
        ) : null}
      </form>
    </div>
  );
}
