// 학교 이용권 신청(로그인하지 않아도 된다). 결제는 사이트에서 하지 않는다 —
// 신청서를 보고 운영사가 전화로 연락해 금액과 무통장 입금 계좌를 안내하고, 입금이 확인되면 이용권을 연다.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, normPhone, validEmail } from "../api";
import { useAuth } from "../App";
import { useToast } from "../ui";

export const won = (n) => (Number(n) || 0).toLocaleString("ko-KR") + "원";

export default function Apply() {
  const { user } = useAuth();
  const toast = useToast();
  const isTeacher = user?.role === "teacher";
  const [info, setInfo] = useState(null);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState(null);
  const [f, setF] = useState({
    udj_school_id: null, school_name: isTeacher ? user.school?.name || "" : "", region: "",
    contact_name: isTeacher ? user.name : "", contact_title: isTeacher ? user.dept || "" : "",
    contact_phone: isTeacher ? user.phone || "" : "", contact_email: isTeacher ? user.email : "",
    plan: "", students: "", start_wish: "", memo: "", privacy_consent: false,
  });
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/license/info").then((d) => {
      setInfo(d);
      setF((x) => ({ ...x, plan: x.plan || (d.flat_on ? "flat" : "per_student") }));
    }).catch((e) => toast(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function search(e) {
    e.preventDefault();
    if (q.trim().length < 2) return toast("학교 이름을 두 글자 이상 넣어 주세요.");
    try { setHits(await api.get("/license/schools", { q: q.trim() })); } catch (ex) { toast(ex.message); }
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const amount = !info ? 0 : f.plan === "flat" ? info.flat_price : info.per_student_price * (Number(f.students) || 0);

  async function submit(e) {
    e.preventDefault();
    const phone = normPhone(f.contact_phone);
    if (!f.school_name.trim()) return toast("학교를 찾아 고르거나 학교 이름을 넣어 주세요.");
    if (!f.contact_name.trim()) return toast("담당자 이름을 넣어 주세요.");
    if (!phone) return toast("담당자 연락처를 010-1234-5678 형식으로 넣어 주세요.");
    if (f.contact_email && !validEmail(f.contact_email)) return toast("이메일 형식을 확인해 주세요.");
    if (f.plan === "per_student" && !(Number(f.students) > 0)) return toast("이용할 학생 수를 넣어 주세요.");
    if (!f.privacy_consent) return toast("연락을 위한 개인정보 수집·이용에 동의해 주세요.");
    setBusy(true);
    try {
      setDone(await api.post("/license/apply", { ...f, contact_phone: phone, students: f.plan === "per_student" ? Number(f.students) : null,
        start_wish: f.start_wish || null }));
    } catch (ex) { toast(ex.message); }
    setBusy(false);
  }

  const Wrap = ({ children }) => (
    <div className="auth-solo"><div className="auth-card form" style={{ maxWidth: 640 }}>
      <Link className="logo" to="/">준비해 <em>ㅈㅂ</em></Link>{children}
    </div></div>
  );

  if (done) {
    return (
      <Wrap>
        <h2>이용권 신청을 받았어요</h2>
        <div className="hint" style={{ color: "var(--ink)" }}>{done.notice}</div>
        {done.amount ? <p style={{ margin: 0 }}>예상 금액: <b>{won(done.amount)}</b> <span className="small muted">(부가세·할인 등은 통화로 안내드려요)</span></p> : null}
        <div className="row"><Link className="btn primary" to={user ? "/" : "/login"}>{user ? "돌아가기" : "첫 화면으로"}</Link></div>
      </Wrap>
    );
  }

  return (
    <div className="auth-solo">
      <form className="auth-card form" style={{ maxWidth: 640 }} onSubmit={submit} noValidate>
        <Link className="logo" to="/">준비해 <em>ㅈㅂ</em></Link>
        <div>
          <h2>{isTeacher ? "이용권 연장·변경 신청" : "학교 이용권 신청"}</h2>
          <p className="lead" style={{ margin: "4px 0 0" }}>
            {info?.months || 12}개월 이용권이에요. 신청서를 보내 주시면 담당자가 전화로 연락드려 금액과 <b>무통장 입금</b> 계좌를 안내하고, 입금이 확인되면 이용권을 열어 드려요.
          </p>
        </div>

        {info ? (
          <div className="field"><span>요금제</span>
            <div className="plans">
              {info.flat_on ? (
                <label className={"plan-card" + (f.plan === "flat" ? " on" : "")}>
                  <input type="radio" name="plan" value="flat" checked={f.plan === "flat"} onChange={set("plan")} />
                  <b>학교 정액제</b>
                  <span className="price">{info.flat_price ? won(info.flat_price) : "상담 뒤 안내"}<small> / {info.months}개월</small></span>
                  <span className="small muted">학생 수와 상관없이 학교 전체가 써요.</span>
                </label>
              ) : null}
              {info.per_student_on ? (
                <label className={"plan-card" + (f.plan === "per_student" ? " on" : "")}>
                  <input type="radio" name="plan" value="per_student" checked={f.plan === "per_student"} onChange={set("plan")} />
                  <b>학생 인원제</b>
                  <span className="price">{info.per_student_price ? `1명 ${won(info.per_student_price)}` : "상담 뒤 안내"}<small> / {info.months}개월</small></span>
                  <span className="small muted">신청한 인원까지 학생이 가입할 수 있어요{info.min_students ? ` (${info.min_students}명부터)` : ""}.</span>
                </label>
              ) : null}
            </div>
          </div>
        ) : null}
        {f.plan === "per_student" ? (
          <label className="field" htmlFor="apStudents">이용할 학생 수
            <input id="apStudents" type="number" min={1} inputMode="numeric" value={f.students} onChange={set("students")} placeholder="예: 120" />
          </label>
        ) : null}
        {amount ? <div className="hint" style={{ color: "var(--ink)" }}>예상 금액 <b>{won(amount)}</b> / {info.months}개월 <span className="small muted">— 최종 금액은 통화로 확인해요</span></div> : null}

        {!isTeacher ? (
          <div className="field">
            <span>학교</span>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input type="text" aria-label="학교 이름으로 찾기" placeholder="학교 이름으로 찾기 (예: ○○공업고)" value={q} onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") search(e); }} />
              <button className="btn" type="button" onClick={search}>찾기</button>
            </div>
            {hits ? (hits.length ? (
              <div className="list" style={{ maxHeight: 220, overflowY: "auto" }}>
                {hits.map((h) => (
                  <button key={h.id} type="button" className={"hit" + (f.udj_school_id === h.id ? " on" : "")}
                    onClick={() => setF({ ...f, udj_school_id: h.id, school_name: h.name, region: h.region })}>
                    <b>{h.name}</b> <span className="small muted">{h.address}</span>
                  </button>
                ))}
              </div>
            ) : <span className="small muted">찾는 학교가 없으면 아래에 학교 이름을 직접 적어 주세요.</span>) : null}
            <input type="text" aria-label="학교 이름" placeholder="학교 이름" value={f.school_name}
              onChange={(e) => setF({ ...f, school_name: e.target.value, udj_school_id: null })} />
          </div>
        ) : <div className="field"><span>학교</span><div className="readonly">{f.school_name}</div></div>}

        <div className="grid2">
          <label className="field" htmlFor="apName">담당자 이름<input id="apName" type="text" maxLength={20} value={f.contact_name} onChange={set("contact_name")} /></label>
          <label className="field" htmlFor="apTitle">부서·직책 <span className="muted small">(선택)</span><input id="apTitle" type="text" maxLength={30} value={f.contact_title} onChange={set("contact_title")} placeholder="예: 진로진학부장" /></label>
          <label className="field" htmlFor="apPhone">연락처 <span className="muted small">(전화드릴 번호)</span><input id="apPhone" type="tel" maxLength={13} value={f.contact_phone} onChange={set("contact_phone")} placeholder="010-1234-5678" /></label>
          <label className="field" htmlFor="apEmail">이메일 <span className="muted small">(선택)</span><input id="apEmail" type="email" maxLength={80} value={f.contact_email} onChange={set("contact_email")} /></label>
        </div>
        <label className="field" htmlFor="apStart">희망 시작일 <span className="muted small">(선택 · 보통 합격자 발표 무렵)</span>
          <input id="apStart" type="date" value={f.start_wish} onChange={set("start_wish")} style={{ maxWidth: 220 }} />
        </label>
        <label className="field" htmlFor="apMemo">문의·요청 <span className="muted small">(선택)</span>
          <textarea id="apMemo" maxLength={2000} value={f.memo} onChange={set("memo")} placeholder="연락받기 편한 시간, 학과·인원, 궁금한 점 등" />
        </label>
        <label className="check" htmlFor="apAgree"><input id="apAgree" type="checkbox" checked={f.privacy_consent} onChange={set("privacy_consent")} />
          <span>이용권 상담 연락을 위해 담당자 이름·연락처·이메일을 수집·이용하는 데 동의합니다 <b>(필수)</b></span></label>
        <div className="row">
          <button className="btn primary" type="submit" disabled={busy}>{busy ? "보내는 중…" : "신청서 보내기"}</button>
          <Link className="btn" to={user ? "/" : "/login"}>돌아가기</Link>
        </div>
      </form>
    </div>
  );
}
