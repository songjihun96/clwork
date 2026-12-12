import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../auth";
import { dot, fmtSize, pv } from "../../previewApi";
import { errMsg, okMsg } from "../../toast";
import { ConsentCheck, askConsents } from "./Consent";
import { loginHref } from "./SchoolPreview";

const REQ = "자료 요청";
const CONTACT = /(01[016789]|0\d{1,2})[\s.-]?\d{3,4}[\s.-]?\d{4}|[\w.+-]+@[\w-]+\.[\w.]+|카톡|카카오톡|오픈채팅|인스타|instagram|텔레그램/i;

const placeOf = (q) => (q.department ? `${q.department} 문의` : "학교 문의");
const answererOf = (dept) => (dept ? `${dept} 담당 선생님` : "입학 담당 선생님");

/** 학교·학과에 문의하기. 자주 묻는 문의(선생님이 고른 것) → 문의 남기기 → 내 문의(로그인한 본인 것만). */
export default function PublicQA({ school, b, focus }) {
  const { user } = useAuth();
  // 문의는 모든 플랜(무료 포함). 자주 묻는 문의는 베이직부터라 서버가 플랜에 없으면 비워 준다.
  return <QA school={school} b={b} focus={focus} user={user} />;
}

function QA({ school, b, focus, user }) {
  const [dept, setDept] = useState(focus.dept || "");
  const types = dept ? b.qtypes.dept : b.qtypes.school;
  const [qtype, setQtype] = useState(types[0]);
  const [text, setText] = useState("");
  const [sensitive, setSensitive] = useState(false);
  const [consent, setConsent] = useState(false);
  const [provide, setProvide] = useState(false);
  const [sensConsent, setSensConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [mine, setMine] = useState(null);
  const [filter, setFilter] = useState("all");
  const isStudent = user?.role === "student";
  const C = askConsents(school.short_name || school.name);

  useEffect(() => { if (!types.includes(qtype)) setQtype(types[0]); }, [dept]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!user) { setMine(null); return; }
    pv.myInquiries(school.id).then(setMine).catch(() => setMine([]));
  }, [school.id, user?.id]);

  // 쓰는 중에 비슷한 자주 묻는 문의를 먼저 보여 준다(같은 질문 줄이기).
  const similar = useMemo(() => {
    const keys = [...new Set(text.split(/\s+/).filter((w) => w.length >= 2).map((w) => w.slice(0, 2)))];
    if (!keys.length) return [];
    return b.faq.map((q) => ({ q, n: keys.filter((k) => q.text.includes(k)).length }))
      .filter((x) => x.n >= Math.min(2, keys.length)).sort((a, c) => c.n - a.n).slice(0, 2).map((x) => x.q);
  }, [text, b.faq]);

  const submit = async () => {
    setMsg(null);
    const t = text.trim();
    if (t.length < 5) return setMsg(errMsg("5자 이상 적어 주세요."));
    if (CONTACT.test(t)) return setMsg(errMsg("전화번호·카톡·인스타 같은 연락처는 적을 수 없어요. 답변은 「내 문의」와 이메일로 받아요."));
    if (!consent) return setMsg(errMsg("개인정보 수집·이용에 동의해 주세요."));
    if (!provide) return setMsg(errMsg("문의 내용을 학교에 전달하는 데(제3자 제공) 동의해 주세요."));
    const sens = sensitive && qtype !== REQ;
    if (sens && !sensConsent) return setMsg(errMsg("민감한 내용이면 민감정보 처리에 동의해 주세요. 동의하지 않으면 건강 정보는 빼고 남겨 주세요."));
    setBusy(true);
    try {
      const r = await pv.ask(school.id, { department: dept, qtype, text: t, sensitive: sens, consent, provide_consent: provide, sensitive_consent: sens && sensConsent });
      setMsg(okMsg(r.message) || { type: "ok", text: r.message });
      pv.act(school.id);
      setText(""); setSensitive(false); setSensConsent(false);
      setMine((m) => [r.item, ...(m || [])]);
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const list = (mine || []).filter((q) => filter === "all" || (filter === "req" ? q.qtype === REQ : filter === "school" ? !q.department : q.department === filter));

  return (
    <>
      <div className="pv-sec-title"><h2>학교·학과에 문의하기</h2><span className="pv-sub">학교 담당 선생님이 직접 답해요</span></div>
      {!school.can_quick_inquiry && (
        <div className="notice notice-info">
          이 학교는 아직 우리동네 직업계고에 학교 계정을 열지 않아, 답변이 늦거나 어려울 수 있어요.
        </div>
      )}

      {b.faq.length > 0 && (
        <div className="panel">
          <div className="pv-head"><h3>자주 묻는 문의</h3><span className="pv-sub">선생님이 골라 올린 질문과 답이에요. 묻기 전에 먼저 확인해 보세요</span></div>
          <div style={{ display: "grid", gap: 8 }}>
            {b.faq.map((q) => (
              <details key={q.id} className="pv-q" id={`faq-${q.id}`}>
                <summary style={{ cursor: "pointer", fontWeight: 600, fontSize: 14 }}>
                  <span className={`badge ${q.department ? "" : "badge-cat"}`} style={{ marginRight: 6 }}>{placeOf(q)}</span>{q.text}
                </summary>
                <div className="a" style={{ marginTop: 8 }}>{q.answer}</div>
                <div className="pv-sub">{answererOf(q.department)}{q.answer_date ? ` · ${dot(q.answer_date)}` : ""}</div>
              </details>
            ))}
          </div>
        </div>
      )}

      <div className="panel">
        <div className="pv-head"><h3>문의 남기기</h3><span className="pv-sub">{user ? "답변이 달리면 이메일로 알려 드려요" : "먼저 써 두세요. 올릴 때 계정만 확인해요"}</span></div>
        <div className="pv-form">
          <div className="two">
            <div className="field">
              <label className="label" htmlFor="pv-ask-dept">문의할 곳</label>
              <select id="pv-ask-dept" className="select" value={dept} onChange={(e) => setDept(e.target.value)}>
                <option value="">학교에 문의</option>
                <optgroup label="학과에 문의">
                  {b.depts.map((d) => <option key={d.name} value={d.name}>{d.name}에 문의</option>)}
                </optgroup>
              </select>
              <span className="pv-sub"><b>{answererOf(dept)}</b>이 답해요.{sensitive ? " 담당 선생님만 열어 볼 수 있어요." : ""}</span>
            </div>
            <div className="field">
              <span className="label">무엇이 궁금한가요?</span>
              <div className="pv-chips">
                {types.map((t) => <button type="button" key={t} className="pv-chip" aria-pressed={qtype === t} onClick={() => setQtype(t)}>{t}</button>)}
              </div>
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor="pv-ask-text">문의 내용</label>
            <textarea id="pv-ask-text" className="textarea" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)}
              placeholder={qtype === REQ ? "예: 학과별 3년 교육과정표와 기숙사 신청서를 받고 싶어요." : "예: 1학년 때 실습은 일주일에 몇 시간 하나요?"} />
            {similar.length > 0 && (
              <div className="notice" style={{ display: "grid", gap: 4 }}>
                <b style={{ fontSize: 13 }}>혹시 이 질문인가요? 이미 답이 있어요</b>
                {similar.map((q) => (
                  <a key={q.id} href={`#faq-${q.id}`} onClick={() => { const el = document.getElementById(`faq-${q.id}`); if (el) el.open = true; }}
                    style={{ fontSize: 13, color: "var(--signal-deep)" }}>{q.text}</a>
                ))}
              </div>
            )}
          </div>
          {qtype === REQ && (
            <div className="notice notice-info" style={{ lineHeight: 1.7 }}>
              <b>자료 요청은 이렇게 받아요.</b> 필요한 자료를 적어 올리면 담당 선생님이 파일이나 링크로 보내 드려요.
              도착하면 이메일이 가고, 이 화면 「내 문의」에서 <b>요청한 본인만</b> 내려받을 수 있어요.
              {b.library.length > 0 && " 먼저 자료실에 있는지 확인해 보세요."}
            </div>
          )}
          {qtype !== REQ && (
            <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13.5, cursor: "pointer" }}>
              <input type="checkbox" checked={sensitive} onChange={(e) => setSensitive(e.target.checked)} style={{ marginTop: 3 }} />
              <span><b>민감한 내용이에요</b> (성적·건강·가정 형편) · 담당 선생님만 열어 보고, 열어 본 기록이 남아요</span>
            </label>
          )}
          {qtype !== REQ && sensitive && (
            <div className="pv-sub" style={{ marginLeft: 24 }}>
              진단명·병원 기록처럼 자세한 건강 정보는 쓰지 말고, 필요하면 학교에 전화로 알려 주세요.
            </div>
          )}
          <div className="pv-consent">
            <ConsentCheck id="ask-c1" checked={consent} onChange={setConsent} {...C.collect} />
            <ConsentCheck id="ask-c2" checked={provide} onChange={setProvide} {...C.provide} />
            {qtype !== REQ && sensitive && (
              <ConsentCheck id="ask-c3" checked={sensConsent} onChange={setSensConsent} {...C.sensitive} />
            )}
            <span className="pv-sub">문의는 나와 학교 선생님만 봐요. 답변이 달리면 우리동네 직업계고 계정 이메일로 알려 드려요.</span>
          </div>
          {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
          <div className="pv-row" style={{ justifyContent: "space-between" }}>
            <span className="pv-sub">전화번호·SNS 아이디는 쓸 수 없어요.</span>
            {!user ? (
              <Link className="btn btn-signal" to={loginHref("qa")}>로그인하고 문의 올리기</Link>
            ) : !isStudent ? (
              <span className="pv-sub">중학생·학부모 계정으로 남길 수 있어요.</span>
            ) : b.me.child_blocked ? (
              <span className="pv-sub">만 14세 미만은 직접 문의할 수 없어요. 보호자 계정으로 문의해 주세요.</span>
            ) : (
              <button className="btn btn-signal" onClick={submit} disabled={busy}>{busy ? "올리는 중…" : "문의 올리기"}</button>
            )}
          </div>
        </div>
      </div>

      <div className="pv-sec-title" style={{ marginTop: 6 }}><h2 style={{ fontSize: 19 }}>내 문의</h2><span className="pv-sub">다른 사람의 문의는 보이지 않아요. 나와 선생님만 봐요</span></div>
      {!user ? (
        <div className="panel pv-row" style={{ justifyContent: "space-between" }}>
          <span>로그인하면 내가 남긴 문의와 선생님 답변을 볼 수 있어요.</span>
          <Link className="btn btn-signal btn-sm" to={loginHref("qa")}>로그인하고 내 문의 보기</Link>
        </div>
      ) : mine === null ? null : mine.length === 0 ? (
        <div className="empty" style={{ padding: 28 }}><p>아직 남긴 문의가 없어요. 위에서 첫 문의를 남겨 보세요.</p></div>
      ) : (
        <>
          <div className="iv-regions pv-filter">
            {[["all", "전체"], ["req", REQ], ["school", "학교"], ...b.depts.filter((d) => mine.some((q) => q.department === d.name)).map((d) => [d.name, d.name])].map(([v, n]) => (
              <button key={v} className={`iv-region ${filter === v ? "on" : ""}`} onClick={() => setFilter(v)}>{n}</button>
            ))}
          </div>
          <div style={{ display: "grid", gap: 10 }}>
            {list.map((q) => <MyQuestion key={q.id} q={q} />)}
          </div>
        </>
      )}
    </>
  );
}

function MyQuestion({ q }) {
  const [err, setErr] = useState("");
  const dl = async (f) => {
    setErr("");
    try { await pv.downloadReqFile(f.id, f.title); } catch (e) { setErr(e.message); }
  };
  return (
    <article className="pv-q">
      <div className="pv-row" style={{ fontSize: 12.5, color: "var(--steel)" }}>
        <span className={`badge ${q.department ? "" : "badge-cat"}`}>{placeOf(q)}</span>
        <span className="badge">{q.qtype === REQ ? "📎 " : ""}{q.qtype}</span>
        {q.sensitive && <span className="badge badge-important">민감한 문의 · 담당 선생님만</span>}
        <span>{dot(q.date)}</span>
      </div>
      <div style={{ fontSize: 14.5, whiteSpace: "pre-wrap" }}>{q.text}</div>
      {q.status === "answered" ? (
        <>
          <div className="a">{q.answer}</div>
          <div className="pv-sub">{answererOf(q.department)} · {dot(q.answer_date)}</div>
          {q.files.length > 0 && (
            <div style={{ display: "grid", gap: 6 }}>
              <b style={{ fontSize: 13 }}>📎 받은 자료 {q.files.length}개 <span className="pv-sub">· 나만 볼 수 있어요</span></b>
              {q.files.map((f) => (
                <div key={f.id} className="pv-file">
                  <div className="ic">{f.kind === "link" ? "링크" : (f.title.split(".").pop() || "파일").toUpperCase().slice(0, 4)}</div>
                  <div className="grow"><b>{f.title}</b>
                    <span className="pv-sub">{f.size ? fmtSize(f.size) : ""}{f.kind === "lib" ? " · 자료실 자료" : ""}{f.until && !f.expired ? ` · ${dot(f.until)}까지 받을 수 있어요` : ""}{f.expired ? " · 받을 수 있는 기간이 지났어요" : ""}</span></div>
                  {f.kind === "link" ? (
                    <a className="btn btn-ghost btn-sm" href={f.url} target="_blank" rel="noreferrer">열기 ↗</a>
                  ) : f.kind === "lib" ? (
                    <a className="btn btn-signal btn-sm" href={pv.libraryUrl(f.library_id)}>내려받기</a>
                  ) : !f.expired && (
                    <button className="btn btn-signal btn-sm" onClick={() => dl(f)}>내려받기</button>
                  )}
                </div>
              ))}
              {err && <div className="notice notice-error">{err}</div>}
            </div>
          )}
        </>
      ) : (
        <div className="pv-sub">{answererOf(q.department)}이 {q.qtype === REQ ? "자료를" : "답변을"} 준비하고 있어요.</div>
      )}
    </article>
  );
}
