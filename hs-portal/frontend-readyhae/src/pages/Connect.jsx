// 학교 코드 등록(학교 연결). 가입할 때 안 했어도 언제든 한다.
// 보통은 노란 안내 상자 안에서 바로 펼쳐 넣고(페이지를 옮기지 않는다), /connect 페이지는
// 코드가 들어 있는 링크(/connect?code=…, 로그인 뒤 이어지기)로 들어올 때 쓴다.
import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { api, normPhone } from "../api";
import { useAuth } from "../App";
import { Icon, PageHead, useToast } from "../ui";
import PhoneVerify from "../components/PhoneVerify";
import SchoolPick, { schoolPickBody, schoolPickError } from "../components/SchoolPick";

export function ConnectForm({ initialCode = "", onDone, onCancel, cancelLabel = "나중에 할게요" }) {
  const { user, setUser, refreshBadges } = useAuth();
  const toast = useToast();
  const [code, setCode] = useState(initialCode.toUpperCase());
  const [info, setInfo] = useState(null);
  const [codeErr, setCodeErr] = useState("");
  const [f, setF] = useState({ major_id: "", grade: "", phone: user.phone || "", notify: false, privacy: false });
  const [busy, setBusy] = useState(false);
  // 연락처는 계정에 인증된 번호를 쓴다(서버가 정한다). 계정에 번호가 없으면 여기서 문자 인증한다(2026-11-18).
  const [needVerify, setNeedVerify] = useState(!user.phone);
  const [pvToken, setPvToken] = useState({ token: "", phone: "" });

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

  async function submit(e) {
    e.preventDefault();
    if (!info) return toast("학교에서 받은 학교 코드를 먼저 확인해 주세요.");
    const phone = normPhone(f.phone);
    const pickErr = schoolPickError(info, f);
    if (pickErr) return toast(pickErr);
    if (needVerify && !phone) return toast("휴대폰 번호를 010-1234-5678 형식으로 입력해 주세요.");
    if (needVerify && pvToken.phone !== phone) return toast("휴대폰 인증을 먼저 해 주세요.");
    if (!f.notify || !f.privacy) return toast("알림 받기와 학습 기록 확인에 동의해 주세요.");
    setBusy(true);
    try {
      const u = await api.post("/me/connect", { code: info.code, ...schoolPickBody(f), phone: phone || "",
        phone_token: needVerify ? pvToken.token : "", notify_consent: f.notify, privacy_consent: f.privacy });
      setUser(u);
      refreshBadges();
      toast(`${u.school.name} ${u.major.name} 학생으로 등록됐어요.`);
      onDone && onDone(u);
    } catch (ex) {
      toast(ex.message);
      if (/휴대폰 인증/.test(ex.message)) setNeedVerify(true);   // 계정에 인증된 번호가 없던 경우
    }
    setBusy(false);
  }

  return (
    <form className="form" onSubmit={submit} noValidate>
      <label className="field" htmlFor="cCode">학교 코드
        <input type="text" id="cCode" maxLength={12} autoComplete="off" value={code} placeholder="예: OOT-7KQ2M" autoFocus
          style={{ textTransform: "uppercase", letterSpacing: ".08em", fontWeight: 700 }} onChange={(e) => setCode(e.target.value.toUpperCase())} />
        {codeErr ? <span className="small" style={{ color: "var(--bad)" }}>{codeErr}</span> : null}
        {info ? <span className="small" style={{ color: "var(--good)" }}>{info.school} 학교 코드예요.</span> : null}
      </label>
      <SchoolPick info={info} f={f} onChange={setF} idPrefix="c" />
      {needVerify ? (
        <PhoneVerify id="cPhone" label="연락처" email={user.email} phone={f.phone}
          onPhone={(v) => setF({ ...f, phone: v })} onVerified={(token, phone) => setPvToken({ token, phone })} />
      ) : (
        <div className="field"><span>연락처</span><div className="readonly">{user.phone}</div>
          <span className="small muted">가입할 때 인증한 번호가 학교에 등록돼요.</span></div>
      )}
      <label className="check" htmlFor="cNotify"><input type="checkbox" id="cNotify" checked={f.notify} onChange={(e) => setF({ ...f, notify: e.target.checked })} />
        <span>공지사항과 게시판(학교정보·학과별)에 새 글이 올라오면 이메일로 알림 받기 <b>(필수)</b></span></label>
      <label className="check" htmlFor="cPrivacy"><input type="checkbox" id="cPrivacy" checked={f.privacy} onChange={(e) => setF({ ...f, privacy: e.target.checked })} />
        <span>개인정보 수집·이용에 동의하고, 학교가 내 학습 기록(시청 현황·작성 내용·3년 플랜·질문)을 확인하는 데 동의합니다 <b>(필수)</b>
          {" "}<Link to="/privacy" target="_blank" rel="noopener noreferrer" className="small">내용 보기</Link></span></label>
      <div className="row">
        <button className="btn primary" type="submit" disabled={busy}>{busy ? "등록하는 중…" : "학교에 등록하기"}</button>
        {onCancel ? <button className="btn" type="button" onClick={onCancel}>{cancelLabel}</button> : null}
      </div>
    </form>
  );
}

// 학교에 아직 연결되지 않은 학생에게 보이는 노란 안내 상자. 버튼을 누르면 이 자리에서 코드 입력 칸이 펼쳐진다.
export function NeedSchool({ what }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="panel connect-cta">
      <div style={{ flex: "1 1 320px" }}>
        <h2>학교 코드를 등록해 주세요</h2>
        <p className="small muted" style={{ margin: "4px 0 0" }}>
          {what ? `${what}은(는) ` : ""}학교에 연결된 뒤에 볼 수 있어요. 학교에서 받은 학교 코드를 넣고 학과·학년을 고르면 우리 학교 학생으로 등록돼요.
          코드를 아직 못 받았다면 학교에서 안내가 올 때까지 영상 시청·입학전 공부하기·3년 플랜을 먼저 써 보세요.
        </p>
      </div>
      {open ? (
        <div className="connect-inline">
          <ConnectForm onCancel={() => setOpen(false)} cancelLabel="닫기" />
        </div>
      ) : (
        <button className="btn primary" type="button" onClick={() => setOpen(true)} aria-expanded={false}>학교 코드 등록</button>
      )}
    </section>
  );
}

export default function Connect() {
  const { user } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();

  if (user.role !== "student") return <Navigate to="/" replace />;
  if (user.connected) {
    return (
      <>
        <PageHead title="학교 연결" lead="이미 학교에 연결돼 있어요." />
        <section className="panel"><p style={{ margin: 0 }}><b>{user.school?.name}</b> {user.major?.name} 학생으로 등록돼 있어요. 학교나 학과를 바꾸려면 학교 선생님께 문의해 주세요.</p></section>
      </>
    );
  }
  return (
    <>
      <PageHead title="학교 코드 등록" lead="학교에서 받은 학교 코드를 넣고 학과·학년을 고르면 우리 학교 학생으로 등록돼요. 공지사항·게시판·학교/학과영상·질문하기를 쓸 수 있고, 선생님이 내 시청·작성 기록을 확인할 수 있어요." />
      <section className="panel" style={{ maxWidth: 560 }}>
        <ConnectForm initialCode={params.get("code") || ""} onDone={() => nav("/home", { replace: true })} onCancel={() => nav("/home")} />
      </section>
    </>
  );
}

// 이용권 회원 전용 기능 잠금. 학교 연결 전이면 학교 코드 등록 안내, 학교는 있지만 이용권이 없으면 잠금 안내.
export function NeedLicense({ what }) {
  const { user } = useAuth();
  if (!user.connected) return <NeedSchool what={what} />;
  return (
    <section className="panel connect-cta">
      <div style={{ flex: "1 1 320px" }}>
        <h2 className="lock-title"><Icon name="lock" size={19} />{what ? `${what} · ` : ""}이용권 회원 기능이에요</h2>
        <p className="small muted" style={{ margin: "4px 0 0" }}>
          {user.school?.name}의 준비해 이용권이 아직 시작 전이거나 기간이 끝나서 지금은 무료 회원 기능만 쓸 수 있어요.
          학교 선생님께 문의해 주세요. 지금까지의 기록은 그대로 남아 있어요.
        </p>
      </div>
    </section>
  );
}

// 기능 문: 학생에게 이 기능이 닫혀 있으면 안내를, 열려 있으면 내용을 보여 준다(실제로 막는 것은 서버).
export function Gate({ feature, what, needSchool, children }) {
  const { user } = useAuth();
  if (user.role !== "student") return children;
  if (needSchool && !user.connected) return <NeedSchool what={what} />;
  if (user.features && user.features[feature] === false) return <NeedLicense what={what} />;
  return children;
}

export const can = (user, feature) => user?.role !== "student" || !user.features || user.features[feature] !== false;
