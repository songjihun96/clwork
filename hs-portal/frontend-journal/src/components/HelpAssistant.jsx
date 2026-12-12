import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api";
import ReflectView from "./ReflectView";

/** 기록해 AI 사용 도우미(2026-10-24, 학생 리뷰 반영).
 *
 *  화면 오른쪽 아래 단추로 여닫는다. 작성 화면을 가리지 않게 작은 단추만 떠 있고, 누를 때만 창이 열린다.
 *  · 자주 묻는 질문은 AI 를 부르지 않고 공식 안내(서버 help_kb)를 바로 보여 준다.
 *  · 직접 묻는 질문만 서버 → AI 로 간다. 서버가 공식 안내 안에서만 답하게 하고, 화면 이동 링크도
 *    서버가 안내 자료에서 고른 것만 보여 준다(AI 가 만든 주소를 쓰지 않는다).
 *  · 대화는 이 화면(브라우저 메모리)에만 있다. 서버에 저장하지 않고, 새로고침하면 사라진다.
 *  · 답은 글자로만 보여 준다(HTML 로 그리지 않는다).
 *  일지 칸에서 'AI 도우미에게 묻기'를 누르면 openHelp() 로 그 칸 정보와 함께 열린다. */

const EVT = "kh-help";
// '홈으로'·'자기소개서로'처럼 받침에 맞춰 조사를 고른다(받침 없음·ㄹ 받침 → 로, 그 밖의 받침 → 으로).
function toParticle(word) {
  const c = (word || "").trim().slice(-1).charCodeAt(0);
  if (c < 0xac00 || c > 0xd7a3) return "(으)로";
  const jong = (c - 0xac00) % 28;
  return jong === 0 || jong === 8 ? "로" : "으로";
}
let guidesCache = null;
export function loadGuides() {
  if (!guidesCache) guidesCache = api.helpGuides().catch((e) => { guidesCache = null; throw e; });
  return guidesCache;
}
/** 다른 화면에서 도우미를 연다. context: { kind, field_key, label } · question: 미리 채울 질문 */
export function openHelp(detail = {}) {
  window.dispatchEvent(new CustomEvent(EVT, { detail: { type: "open", ...detail } }));
}
/** 지금 쓰고 있는 칸을 알려 둔다(질문할 때 그 칸 안내를 함께 참고한다). */
export function setHelpContext(context) {
  window.dispatchEvent(new CustomEvent(EVT, { detail: { type: "context", context } }));
}

export default function HelpAssistant() {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState(null);
  const [guides, setGuides] = useState(null);
  const [msgs, setMsgs] = useState([]);       // { role, text, sources, follow_up, answered, official }
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);   // { text, retry }
  const [context, setContext] = useState(null);
  const [mode, setMode] = useState("ask");    // ask(질문하기) · reflect(회고하기)
  const fabRef = useRef(null);
  const inputRef = useRef(null);
  const listRef = useRef(null);

  // 화면이 바뀌면 칸 정보는 버린다(다른 화면의 칸을 참고하지 않게).
  useEffect(() => { setContext(null); }, [location.pathname]);

  useEffect(() => {
    const on = (e) => {
      const d = e.detail || {};
      if (d.type === "context") setContext(d.context || null);
      if (d.type === "open") {
        if (d.context) setContext(d.context);
        if (d.question) setInput(d.question);
        if (d.mode) setMode(d.mode);
        setOpen(true);
      }
    };
    window.addEventListener(EVT, on);
    return () => window.removeEventListener(EVT, on);
  }, []);

  useEffect(() => {
    document.body.classList.add("has-ha");
    return () => document.body.classList.remove("has-ha");
  }, []);

  useEffect(() => {
    if (!open) return;
    api.helpStatus(location.pathname).then(setStatus).catch(() => setStatus(null));
    loadGuides().then(setGuides).catch(() => {});
  }, [open, location.pathname]);

  // 넓은 화면에서는 창이 열린 동안 본문을 왼쪽으로 비켜 작성 칸을 가리지 않게 한다(styles.css body.ha-open).
  useEffect(() => {
    document.body.classList.toggle("ha-open", open);
    return () => document.body.classList.remove("ha-open");
  }, [open]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [msgs, busy, error]);

  const close = () => { setOpen(false); setTimeout(() => fabRef.current?.focus(), 0); };
  const canAsk = !!status && status.enabled && status.ready && status.consented;
  // 상태를 받아 입력칸이 켜진 뒤에 커서를 옮긴다(꺼진 칸에는 커서가 가지 않는다).
  useEffect(() => { if (open && canAsk && mode === "ask") inputRef.current?.focus(); }, [open, canAsk, mode]);
  // 열려 있는 동안에는 커서가 어디 있든 Esc 로 닫는다.
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const showFaq = (id) => {
    const f = guides?.faq.find((x) => x.id === id);
    if (!f) return;
    setMsgs((m) => [...m, { role: "user", text: f.title },
      { role: "assistant", text: f.answer, official: true, answered: true,
        sources: f.links.length ? [{ id: f.id, title: f.title, links: f.links }] : [] }]);
  };

  const send = async (text) => {
    const message = (text ?? input).trim();
    if (!message || busy) return;
    setError(null);
    const history = msgs.filter((m) => !m.official).slice(-6).map((m) => ({ role: m.role, text: m.text }));
    setMsgs((m) => [...m, { role: "user", text: message }]);
    setInput("");
    setBusy(true);
    try {
      const r = await api.helpChat({ message, history, page: location.pathname,
        kind: context?.kind || "", field_key: context?.field_key || "" });
      setMsgs((m) => [...m, { role: "assistant", text: r.answer, sources: r.sources, follow_up: r.follow_up, answered: r.answered }]);
      setStatus((s) => (s ? { ...s, chat_left: r.left } : s));
    } catch (e) {
      // 보낸 질문은 그대로 두고, 같은 질문으로 다시 보낼 수 있게 한다.
      setMsgs((m) => m.slice(0, -1));
      setInput(message);
      setError({ text: e.message, retry: e.status !== 400 && e.status !== 403 });
    } finally {
      setBusy(false);
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  };

  const onKey = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); }
  };

  return (
    <>
      <button ref={fabRef} type="button" className="ha-fab" aria-expanded={open} aria-controls="ha-panel"
        onClick={() => (open ? close() : setOpen(true))}>
        <span aria-hidden="true">?</span> {open ? "닫기" : "AI 도우미"}
      </button>
      {open && (
        <section id="ha-panel" className="ha-panel" role="dialog" aria-label="기록해 AI 도우미">
          <header className="ha-head">
            <b>기록해 AI 도우미</b>
            <span className="spacer" />
            {mode === "ask" && msgs.length > 0 && (
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setMsgs([]); setError(null); }}>
                대화 지우기
              </button>
            )}
            <button type="button" className="btn btn-sm btn-ghost" onClick={close} aria-label="도우미 닫기">✕</button>
          </header>
          <div className="ha-tabs" role="tablist" aria-label="도우미 기능">
            {[["ask", "질문하기"], ["reflect", "회고하기"]].map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={mode === k} className={`ha-tab${mode === k ? " on" : ""}`}
                onClick={() => setMode(k)}>{label}</button>
            ))}
          </div>

          {mode === "reflect" ? <ReflectView status={status} canAsk={canAsk} onLeave={close} /> : (<>
          <div className="ha-body" ref={listRef} aria-live="polite">
            {msgs.length === 0 && (
              <div className="ha-intro">
                {/* 일지 3종을 모두 적는다(첫 이용자 UX 2026-12) */}
                <p>기록해 이용 방법, 수업일지·학교생활일지·외부활동/학습일지·자기소개서 쓰는 방법을 물어보세요.</p>
                {context?.label && <p className="meta">지금 보고 있는 칸: <b>{context.label}</b></p>}
              </div>
            )}
            {status && !canAsk && (
              <div className="notice" style={{ fontSize: 13 }}>
                {!status.enabled ? "AI 도우미가 지금은 꺼져 있어요."
                  : !status.ready ? "AI 도우미가 아직 준비되지 않았어요."
                    : "AI 도우미에 직접 질문하려면 AI 사용 동의가 필요해요(요청한 글은 이름·학교·연락처를 가린 뒤 미국의 AI 서비스로 전송돼요)."}
                {" "}아래 자주 묻는 질문은 바로 볼 수 있어요.
                {status.enabled && status.ready && !status.consented && (
                  <div style={{ marginTop: 6 }}>
                    <button type="button" className="btn btn-sm btn-primary" onClick={async () => {
                      try {
                        await api.setAiConsent(true);
                        setStatus(await api.helpStatus(location.pathname));
                      } catch (e) { setError({ text: e.message, retry: false }); }
                    }}>AI 사용에 동의하기</button>
                  </div>
                )}
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`ha-msg ha-${m.role}`}>
                <div className="ha-bubble">{m.text}</div>
                {m.role === "assistant" && (
                  <div className="ha-foot">
                    {m.official && <span className="badge">공식 안내</span>}
                    {m.answered === false && <span className="badge badge-new">안내 자료로 확인할 수 없음</span>}
                    {(m.sources || []).flatMap((s) => s.links).map((l) => (
                      <Link key={l.path} className="ha-link" to={l.path}>{l.label}{toParticle(l.label)} 가기 →</Link>
                    ))}
                  </div>
                )}
                {m.follow_up && <div className="ha-follow">{m.follow_up}</div>}
              </div>
            ))}
            {busy && <div className="ha-msg ha-assistant"><div className="ha-bubble ha-wait"><span className="spinner" aria-hidden="true" /> 답을 찾는 중…</div></div>}
            {error && (
              <div className="notice notice-error" style={{ fontSize: 13 }}>
                {error.text}
                {error.retry && <> <button type="button" className="btn btn-sm" onClick={() => send()}>다시 시도</button></>}
              </div>
            )}
          </div>

          {guides && (
            <div className="ha-chips" aria-label="자주 묻는 질문">
              {(status?.suggested?.length ? status.suggested : guides.faq.slice(0, 4)).map((f) => (
                <button key={f.id} type="button" className="ha-chip" onClick={() => showFaq(f.id)}>{f.title}</button>
              ))}
            </div>
          )}

          <div className="ha-input">
            <textarea ref={inputRef} rows={2} maxLength={500} value={input} disabled={!canAsk || busy}
              placeholder={canAsk ? "궁금한 점을 적어 주세요 (Enter 보내기, Shift+Enter 줄바꿈)" : "자주 묻는 질문을 눌러 보세요"}
              aria-label="AI 도우미에게 질문" onChange={(e) => setInput(e.target.value)} onKeyDown={onKey} />
            <button type="button" className="btn btn-primary btn-sm" disabled={!canAsk || busy || !input.trim()} onClick={() => send()}>
              보내기
            </button>
          </div>
          </>)}
          <p className="ha-note">
            AI 답변은 참고용이에요. 무엇을 쓰고 낼지는 직접 정해요. 전화번호 같은 개인정보는 적지 마세요.
            대화는 저장되지 않아요{status && canAsk ? ` · 오늘 ${status.chat_left}번 더 물을 수 있어요` : ""}.
          </p>
        </section>
      )}
    </>
  );
}
