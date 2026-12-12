import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../auth";
import { SESSION_STATE, dot, pv, shareLink } from "../../previewApi";
import { errMsg, toast } from "../../toast";
import { api } from "../../api";
import { ConsentCheck, applyConsents } from "./Consent";
import { loginHref } from "./SchoolPreview";
import { EmptyGuide } from "../../guide/Guide";

const WD = ["일", "월", "화", "수", "목", "금", "토"];

/** 학교설명회. 우동직 「학교일정등록」의 학교 설명회와 같은 데이터(한쪽에서 고치면 양쪽 반영).
 *  정원을 넣은 설명회만 여기서 신청을 받는다(계정 또는 비회원). */
export default function PublicSessions({ school, b, focus, reload }) {
  const { user } = useAuth();
  const [mine, setMine] = useState({});
  const [openForm, setOpenForm] = useState(focus.apply ? focus.session : null);
  const up = b.sessions.filter((s) => s.state !== "past");
  const past = b.sessions.filter((s) => s.state === "past").reverse();

  const loadMine = () => {
    if (!user) { setMine({}); return; }
    pv.myApps(school.id).then((l) => setMine(Object.fromEntries(l.map((a) => [a.event_id, a])))).catch(() => {});
  };
  useEffect(loadMine, [school.id, user?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (focus.session) setTimeout(() => document.getElementById(`sess-${focus.session}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
  }, [focus.session]);

  const done = () => { setOpenForm(null); loadMine(); reload(); };

  return (
    <>
      <div className="pv-sec-title"><h2>학교설명회</h2><span className="pv-sub">일정 보고 바로 신청해요</span></div>
      <div className="notice">설명회 날 학과 체험, 기숙사 견학도 할 수 있어요. 신청하면 하루 전에 이메일로 다시 알려 드려요.</div>
      {up.map((s) => (
        <SessionCard key={s.id} s={s} school={school} b={b} mine={mine[s.id]} user={user}
          formOpen={openForm === s.id} onOpen={() => setOpenForm(s.id)} onClose={() => setOpenForm(null)} onDone={done} />
      ))}
      {/* 다음에 누를 곳을 같이 준다(첫 이용자 UX 2026-12) */}
      {up.length === 0 && (
        <EmptyGuide title="예정된 설명회가 없어요"
          desc="다른 학교의 설명회·참가 행사는 학교 일정에서 날짜순으로 볼 수 있어요."
          action={{ to: "/events", label: "학교 일정 전체 보기" }} />
      )}
      {past.length > 0 && (
        <>
          <h3 style={{ fontSize: 16, color: "var(--steel)", margin: "8px 0 0" }}>지난 설명회</h3>
          {past.map((s) => <SessionCard key={s.id} s={s} school={school} b={b} user={user} />)}
        </>
      )}
    </>
  );
}

function SessionCard({ s, school, b, mine, user, formOpen, onOpen, onClose, onDone }) {
  const d = new Date(s.date + "T00:00:00");
  const st = SESSION_STATE[s.state];
  const canApply = b.f.session && s.apply_enabled && s.state === "open";
  const cancel = async () => {
    try { await pv.cancelApp(mine.id); toast("신청을 취소했어요."); onDone(); } catch (e) { toast.error(e.message); }
  };
  return (
    <article className="pv-sess" id={`sess-${s.id}`} style={s.state === "past" ? { opacity: 0.7 } : undefined}>
      <div className="pv-row" style={{ alignItems: "flex-start", gap: 14 }}>
        <div style={{ textAlign: "center", minWidth: 64, border: "1px solid var(--line)", borderRadius: "var(--radius-sm)", padding: "8px 6px" }}>
          <div style={{ fontSize: 12, color: "var(--steel)" }}>{d.getFullYear()}.{d.getMonth() + 1}</div>
          <div style={{ fontSize: 26, fontWeight: 800, lineHeight: 1.1 }}>{d.getDate()}</div>
          <div style={{ fontSize: 12, color: "var(--steel)" }}>{WD[d.getDay()]}요일</div>
        </div>
        <div style={{ flex: 1, minWidth: 0, display: "grid", gap: 6 }}>
          <div className="pv-row" style={{ fontSize: 12.5, color: "var(--steel)" }}>
            {s.apply_enabled && <span className={`badge ${st.cls}`}>{st.label}{s.state === "open" && s.close_d_day != null ? ` · 마감 ${s.close_d_day === 0 ? "오늘" : `D-${s.close_d_day}`}` : ""}</span>}
            <span className="badge">{s.mode === "online" ? "온라인" : "학교 방문"}</span>
            {s.target && <span>{s.target} 대상</span>}
            {mine && <span className="badge badge-cat">내가 신청함</span>}
          </div>
          <h3 style={{ border: "none", padding: 0, margin: 0, fontSize: 17 }}>{s.title}</h3>
          <div style={{ fontSize: 13.5 }}>{s.start}{s.end ? `–${s.end}` : ""}{s.mode === "online" ? " · 온라인" : s.place ? ` · ${s.place}` : ""}</div>
          {s.description && <p className="prose" style={{ margin: 0, fontSize: 13.5 }}>{s.description}</p>}
          {s.program.length > 0 && <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13.5 }}>{s.program.map((p) => <li key={p}>{p}</li>)}</ul>}
          {s.exp_depts.length > 0 && <div className="pv-row" style={{ fontSize: 13 }}>체험 학과 {s.exp_depts.map((x) => <span key={x} className="dept">{x}</span>)}</div>}
        </div>
      </div>
      {s.image && <img src={s.image} alt={`${s.title} 안내 이미지`} />}
      {s.link && s.mode !== "online" && (
        <div><a className="btn btn-ghost btn-sm" href={s.link} target="_blank" rel="noreferrer">{s.button_label || "자세히 보기"} ↗</a></div>
      )}
      {s.apply_enabled && s.state !== "past" && (
        <>
          <div className="pv-row" style={{ justifyContent: "space-between", fontSize: 13 }}>
            <span>남은 자리 {s.remaining}명 / 정원 {s.capacity}명</span>
            {s.close && <span className="pv-sub">신청 마감 {dot(s.close)}</span>}
          </div>
          <div className="pv-bar" style={{ height: 8 }}><span style={{ width: `${Math.min(100, ((s.capacity - s.remaining) / s.capacity) * 100)}%`, background: "var(--color-accent)" }} /></div>
        </>
      )}
      {!s.apply_enabled && s.state !== "past" && !s.link && (
        <div className="pv-sub">신청 방법은 학교에 문의해 주세요.</div>
      )}

      {mine ? (
        <div className="notice notice-ok" style={{ display: "grid", gap: 4 }}>
          <b>신청 완료 · {mine.who} {mine.people}명</b>
          <span style={{ fontSize: 13 }}>설명회 하루 전 이메일로 다시 알려 드려요.{s.mode === "online" ? " 접속 링크도 그때 보내 드려요." : ""}</span>
          <div><button className="btn btn-ghost btn-sm" onClick={cancel}>신청 취소</button></div>
        </div>
      ) : canApply ? (
        formOpen ? <ApplyForm s={s} school={school} b={b} user={user} onClose={onClose} onDone={onDone} /> : (
          <div className="pv-row">
            <button className="btn btn-signal" onClick={onOpen}>이 설명회 신청하기</button>
            <button className="btn btn-ghost btn-sm" onClick={async () => {
              const m = await shareLink(`${window.location.origin}${window.location.pathname}?tab=session&from=share`, `${school.name} ${s.title}`);
              if (m) toast(m);
            }}>카카오톡으로 공유</button>
          </div>
        )
      ) : null}
    </article>
  );
}

function ApplyForm({ s, school, b, user, onClose, onDone }) {
  const [mode, setMode] = useState(user ? "acct" : "guest");
  const [f, setF] = useState({ who: "중학생 본인", grade: "중3", people: 1, depts: [], question: "", guest_name: "", guardian_phone: "", email: "" });
  const [agree, setAgree] = useState(false);
  const [provide, setProvide] = useState(false);
  // 만 14세 미만 비회원 신청: 보호자 휴대폰 인증(대표 결정 3 A안). 번호를 바꾸면 인증을 다시 받는다.
  const [under14, setUnder14] = useState(false);
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState(null);
  const [gToken, setGToken] = useState("");
  const [gPhone, setGPhone] = useState("");
  const [gBusy, setGBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [sent, setSent] = useState(null);
  const guest = !user && mode === "guest";
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const short = school.short_name || school.name;
  const C = applyConsents(short, guest);
  const verified = !!gToken && gPhone === f.guardian_phone;

  const sendCode = async () => {
    setMsg(null);
    if (f.guardian_phone.replace(/\D/g, "").length < 10) return setMsg(errMsg("보호자 휴대폰 번호를 먼저 정확히 적어 주세요."));
    setGBusy(true);
    try {
      const r = await api.sendPhoneCode({ phone: f.guardian_phone, purpose: "guardian", email: f.email || undefined });
      setCodeSent(r.sent_to || f.guardian_phone); setGToken(""); setCode("");
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setGBusy(false); }
  };
  const checkCode = async () => {
    setMsg(null);
    setGBusy(true);
    try {
      const r = await api.verifyPhoneCode({ phone: f.guardian_phone, purpose: "guardian", code: code.trim() });
      setGToken(r.verification_token); setGPhone(f.guardian_phone);
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setGBusy(false); }
  };

  const submit = async (e) => {
    e.preventDefault();
    setMsg(null);
    if (!agree) return setMsg(errMsg("개인정보 수집·이용에 동의해 주세요."));
    if (!provide) return setMsg(errMsg("신청 정보를 학교에 전달하는 데(제3자 제공) 동의해 주세요."));
    if (guest && under14 && !verified) return setMsg(errMsg("만 14세 미만이면 보호자 휴대폰 인증을 먼저 마쳐 주세요."));
    setBusy(true);
    try {
      const body = { who: f.who, grade: f.grade, people: Number(f.people), interest_dept: f.depts.join(", ").slice(0, 60), question: f.question, consent: agree, provide_consent: provide };
      if (guest) Object.assign(body, { guest_name: f.guest_name, guardian_phone: f.guardian_phone, email: f.email, under14, guardian_token: under14 ? gToken : "" });
      await pv.apply(s.id, body);
      pv.act(school.id);
      if (guest) setSent(f.email); else { toast("신청했어요. 확인 메일을 보냈어요."); onDone(); }
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setBusy(false); }
  };

  if (sent) {
    return (
      <div className="notice notice-ok" style={{ display: "grid", gap: 6 }}>
        <b>비회원 신청 완료</b>
        <span style={{ fontSize: 13 }}>확인 메일을 <b>{sent}</b>로 보냈어요. 메일의 링크로 언제든 취소할 수 있어요. 설명회 하루 전에도 이메일로 알려 드려요.</span>
        <div><button className="btn btn-ghost btn-sm" onClick={onDone}>확인</button></div>
      </div>
    );
  }

  return (
    <form className="pv-form" onSubmit={submit} noValidate style={{ borderTop: "1px dashed var(--line)", paddingTop: 12 }}>
      {!user && (
        <div className="field">
          <span className="label">어떻게 신청할까요?</span>
          <div className="pv-chips">
            <button type="button" className="pv-chip" aria-pressed={mode === "acct"} onClick={() => setMode("acct")}>우리동네 직업계고 계정으로</button>
            <button type="button" className="pv-chip" aria-pressed={mode === "guest"} onClick={() => setMode("guest")}>비회원으로 (가입 없이)</button>
          </div>
          <span className="pv-sub">{guest ? "가입 없이 이름과 연락처만 받아요. 확인·취소는 입력한 이메일로 안내해요." : "계정으로 신청하면 이 화면에서 언제든 확인하고 취소할 수 있어요."}</span>
        </div>
      )}
      {!user && mode === "acct" ? (
        <div className="pv-row"><Link className="btn btn-signal" to={loginHref("session")}>로그인하고 신청하기</Link><button type="button" className="btn btn-ghost" onClick={onClose}>닫기</button></div>
      ) : (
        <>
          {guest && (
            <div className="three">
              <div className="field"><label className="label" htmlFor="ap-name">신청자 이름</label><input id="ap-name" className="input" value={f.guest_name} onChange={set("guest_name")} placeholder="예: 김민지" maxLength={40} /></div>
              <div className="field"><label className="label" htmlFor="ap-phone">보호자 휴대폰</label><input id="ap-phone" className="input" type="tel" value={f.guardian_phone} onChange={set("guardian_phone")} placeholder="010-0000-0000" maxLength={20} /></div>
              <div className="field"><label className="label" htmlFor="ap-mail">안내 받을 이메일</label><input id="ap-mail" className="input" type="email" value={f.email} onChange={set("email")} placeholder="example@naver.com" maxLength={120} /></div>
            </div>
          )}
          <div className="three">
            <div className="field"><label className="label" htmlFor="ap-who">누가 오나요?</label>
              <select id="ap-who" className="select" value={f.who} onChange={set("who")}>{["중학생 본인", "학부모", "중학생과 학부모"].map((x) => <option key={x}>{x}</option>)}</select></div>
            <div className="field"><label className="label" htmlFor="ap-grade">학년</label>
              <select id="ap-grade" className="select" value={f.grade} onChange={set("grade")}>{["중3", "중2", "중1", "기타"].map((x) => <option key={x}>{x}</option>)}</select></div>
            <div className="field"><label className="label" htmlFor="ap-people">참석 인원</label>
              <select id="ap-people" className="select" value={f.people} onChange={set("people")}>{[1, 2, 3, 4].filter((n) => n <= s.remaining).map((n) => <option key={n} value={n}>{n}명</option>)}</select></div>
          </div>
          {b.depts.length > 0 && (
            <div className="field"><span className="label">관심 학과 (여러 개 골라도 돼요)</span>
              <div className="pv-chips">
                {b.depts.map((d) => {
                  const on = f.depts.includes(d.name);
                  return <button type="button" key={d.name} className="pv-chip" aria-pressed={on}
                    onClick={() => setF({ ...f, depts: on ? f.depts.filter((x) => x !== d.name) : [...f.depts, d.name] })}>{d.name}</button>;
                })}
              </div>
            </div>
          )}
          <div className="field"><label className="label" htmlFor="ap-q">미리 궁금한 점 (선택)</label>
            <input id="ap-q" className="input" value={f.question} onChange={set("question")} placeholder="설명회 때 답해 드려요" maxLength={500} /></div>
          {guest && (
            <div className="pv-guard">
              <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13.5, cursor: "pointer" }}>
                <input type="checkbox" checked={under14} onChange={(e) => setUnder14(e.target.checked)} style={{ marginTop: 3 }} />
                <span><b>신청하는 학생이 만 14세 미만이에요</b> · 법에 따라 보호자 휴대폰으로 보호자 동의를 확인해요</span>
              </label>
              {under14 && (verified ? (
                <span className="badge" style={{ width: "max-content", background: "var(--color-success-bg)", color: "var(--color-success)" }}>✓ 보호자 휴대폰 인증 완료</span>
              ) : (
                <>
                  <div className="pv-row" style={{ gap: 8 }}>
                    <button type="button" className="btn btn-sm" onClick={sendCode} disabled={gBusy}>{codeSent ? "인증번호 다시 받기" : "보호자 휴대폰으로 인증번호 받기"}</button>
                    {codeSent && (
                      <>
                        <input className="input" style={{ width: 130 }} inputMode="numeric" maxLength={6} value={code}
                          onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="인증번호 6자리" aria-label="인증번호" />
                        <button type="button" className="btn btn-signal btn-sm" onClick={checkCode} disabled={gBusy || code.length !== 6}>확인</button>
                      </>
                    )}
                  </div>
                  <span className="pv-sub">{codeSent ? `${codeSent}(으)로 인증번호를 보냈어요. 보호자가 직접 확인해 주세요.` : "위에 적은 보호자 휴대폰으로 인증번호가 가요. 인증 기록은 설명회 후 30일 안에 신청 정보와 함께 지워요."}</span>
                </>
              ))}
            </div>
          )}
          <div className="pv-consent">
            <ConsentCheck id="ap-c1" checked={agree} onChange={setAgree} {...C.collect} />
            <ConsentCheck id="ap-c2" checked={provide} onChange={setProvide} {...C.provide} />
            {!guest && <span className="pv-sub">만 14세 미만은 계정으로 신청할 수 없어요. 로그아웃한 뒤 보호자가 비회원으로 신청해 주세요.</span>}
          </div>
          {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
          <div className="pv-row">
            <button className="btn btn-signal" type="submit" disabled={busy || (!guest && b.me.child_blocked)}>{busy ? "신청 중…" : guest ? "비회원으로 신청하기" : "신청 완료하기"}</button>
            <button className="btn btn-ghost" type="button" onClick={onClose}>닫기</button>
          </div>
        </>
      )}
    </form>
  );
}
