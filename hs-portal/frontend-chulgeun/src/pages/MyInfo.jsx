import { useEffect, useState } from "react";
import { api, featureOn } from "../api.js";
import { isSubscribed, pushSupported, subscribe, unsubscribe, vapidKey } from "../push.js";
import { Head, useToast } from "../ui.jsx";

// 알림 채널: 메일·문자(지금처럼) + 웹 푸시·카카오(더하는 통로). 서버에서 꺼진 채널은 '준비 중'으로만 보인다.
// 웹 푸시는 서버 VAPID 키가 있을 때만 버튼이 보이고, 카카오는 서버 스위치(features.notify_kakao)가 켜질 때까지 준비 중.
function PushRow({ me, onChange }) {
  const toast = useToast();
  const [key, setKey] = useState(null);           // null=확인 중, ""=서버 미설정
  const [sub, setSub] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true;
    vapidKey().then((k) => alive && setKey(k));
    isSubscribed().then((s) => alive && setSub(s));
    return () => { alive = false; };
  }, []);
  const ready = key && pushSupported();
  const on = !!me.push_ok && sub;
  const flip = async () => {
    setBusy(true);
    try {
      if (on) { await unsubscribe(); setSub(false); onChange(await api.patch("/me", { push_ok: false })); toast("이 기기 푸시 알림을 껐어요"); }
      else { await subscribe(key); setSub(true); onChange(await api.patch("/me", { push_ok: true })); toast("이 기기에서 푸시 알림을 받아요"); }
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  if (key === null) return null;
  if (!ready) {
    return (
      <div className="chk" style={{ cursor: "default", opacity: 0.7 }} aria-disabled="true">
        <span className="box" /><span>브라우저 푸시 알림 <span className="small">· {key ? "이 브라우저에서는 쓸 수 없어요" : "준비 중"}</span></span>
      </div>
    );
  }
  return (
    <button type="button" className={"chk" + (on ? " on" : "")} aria-pressed={on} disabled={busy} onClick={flip}>
      <span className="box">{on ? "✓" : ""}</span><span>브라우저 푸시 알림으로도 받을게요 (이 기기)</span>
    </button>
  );
}

export default function MyInfo({ me, onChange }) {
  const toast = useToast();
  const stu = me.role === "student";
  const kakaoReady = featureOn(me, "notify_kakao");
  const laborOn = stu && featureOn(me, "labor");
  const [f, setF] = useState({ class_name: me.class_name, company: me.company, start_date: me.start_date || "",
    phone: me.phone, sms_ok: me.sms_ok, email_ok: me.email_ok, ai_ok: me.ai_ok,
    kakao_ok: !!me.kakao_ok, labor_ai_ok: !!me.labor_ai_ok });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const Chk = ({ k, children }) => (
    <button type="button" className={"chk" + (f[k] ? " on" : "")} aria-pressed={f[k]} onClick={() => setF({ ...f, [k]: !f[k] })}>
      <span className="box">{f[k] ? "✓" : ""}</span><span>{children}</span>
    </button>
  );
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { kakao_ok, labor_ai_ok, ...base } = f;
      const body = stu ? base : { phone: f.phone, sms_ok: f.sms_ok, email_ok: f.email_ok };
      if (kakaoReady) {
        if (kakao_ok && !String(f.phone || "").trim()) { toast("카카오 알림을 받으려면 휴대폰 번호를 넣어 주세요."); return; }
        body.kakao_ok = kakao_ok;
      }
      if (laborOn) body.labor_ai_ok = labor_ai_ok;
      onChange(await api.patch("/me", body));
      toast("저장했어요");
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const logoutAll = async () => {
    if (!window.confirm("모든 기기에서 로그아웃할까요?")) return;
    await api.post("/auth/logout-all");
    window.location.href = "/login";
  };

  const withdraw = async () => {
    const t = window.prompt("탈퇴하면 출근해 기록이 모두 바로 지워져요. 계속하려면 '탈퇴'라고 적어 주세요.");
    if (t === null) return;
    try {
      await api.post("/me/withdraw", { confirm: t.trim() });
      localStorage.clear();
      window.location.href = "/login";
    } catch (x) { toast(x.message); }
  };

  return (
    <>
      <Head title="내 정보" sub={`${me.name} · ${me.email}${me.school ? " · " + me.school.name : ""}`} />
      <form className="card col" style={{ maxWidth: 760, gap: 16 }} onSubmit={save}>
        {stu && <>
          <label className="field"><span>현장실습 및 취업한 회사 이름</span><input value={f.company} maxLength={80} onChange={set("company")} /></label>
          <p className="small" style={{ marginTop: -8 }}>나와 담당 선생님만 봐요. 회사를 옮기면 여기서 바꿔 주세요.</p>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <label className="field" style={{ flex: "1 1 160px" }}><span>반</span><input value={f.class_name} maxLength={20} onChange={set("class_name")} /></label>
            <label className="field" style={{ flex: "1 1 200px" }}><span>현장실습 시작일</span><input type="date" value={f.start_date} onChange={set("start_date")} /></label>
          </div>
        </>}
        <section className="col" style={{ gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 700 }}>알림 받기</span>
          <Chk k="email_ok">메일로 받을게요 ({me.email})</Chk>
          <label className="field"><span>휴대폰 번호</span><input type="tel" value={f.phone} onChange={set("phone")} placeholder="010-0000-0000" /></label>
          <Chk k="sms_ok">문자로도 받을게요</Chk>
          {kakaoReady ? <Chk k="kakao_ok">카카오톡 알림으로도 받을게요 (휴대폰 번호로 보내요)</Chk> : (
            <div className="chk" style={{ cursor: "default", opacity: 0.7 }} aria-disabled="true">
              <span className="box" /><span>카카오톡 알림 <span className="small">· 준비 중</span></span>
            </div>
          )}
          <PushRow me={me} onChange={onChange} />
          <p className="small">브라우저 푸시 알림은 누르는 즉시 이 기기에 켜지고 꺼져요. 메일·문자 알림은 그대로 함께 와요.</p>
          {stu && <p className="small">휴대폰 번호는 담당 선생님도 봐요(급할 때 연락).</p>}
        </section>
        {stu && (
          <section className="col" style={{ gap: 8 }}>
            <span style={{ fontSize: 14, fontWeight: 700 }}>AI 첫 답변</span>
            <Chk k="ai_ok">고민 글을 올리면 AI가 먼저 짧게 답해 줘요 — 이름·학교·회사는 가리고 글 내용만 AI 업체(Anthropic)로 보내요. 끄면 강사님 답변만 받아요.</Chk>
            {laborOn && <Chk k="labor_ai_ok">노동법 궁금해요에서 AI 답변을 받을게요 — 질문 글만 AI 업체(Anthropic)로 보내 공식 자료와 맞춰 답해요. 끄면 노동법 질문을 할 수 없어요.</Chk>}
          </section>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn" disabled={busy}>{busy ? "저장하는 중…" : "저장하기"}</button>
          <button type="button" className="btn ghost" onClick={logoutAll}>모든 기기에서 로그아웃</button>
        </div>
      </form>
      {stu && (
        <section className="card col" style={{ maxWidth: 760, gap: 10 }}>
          <h2>출근해 탈퇴</h2>
          <p className="small" style={{ lineHeight: 1.6 }}>한 주 체크·기록·고민 글이 바로 지워지고 되살릴 수 없어요. 필요한 기록은 먼저 Word로 내려받아 두세요. 우리동네 직업계고 계정(준비해·기록해)은 그대로 남아요.</p>
          <button type="button" className="btn ghost" style={{ alignSelf: "flex-start" }} onClick={withdraw}>탈퇴하기</button>
        </section>
      )}
    </>
  );
}
