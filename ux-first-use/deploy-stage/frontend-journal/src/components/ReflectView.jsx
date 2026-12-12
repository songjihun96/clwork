import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";

/** AI 회고 도우미(2026-10-27) — 도우미 창의 '회고하기' 탭.
 *
 *  · 오늘 돌아보기: 질문에 하나씩 답하면 → [일지로 정리하기] → 초안 미리보기 → [이 내용으로 일지 쓰기]
 *    누르면 새 일지 작성 화면에 미리 채워진다. 저장은 학생이 그 화면에서 [저장]을 눌러야 된다(자동 저장 없음).
 *  · 이번 주 돌아보기: 내 최근 일지를 읽고 잘한 점·다음에 해 볼 것을 정리한다(근거 일지 링크).
 *  대화는 이 창에만 있고 서버에 저장하지 않는다. */
const KINDS = [
  { kind: "lesson", title: "오늘 수업 돌아보기", desc: "질문에 답하면 수업일지 초안으로 정리해요" },
  { kind: "diary", title: "오늘 하루 돌아보기", desc: "질문에 답하면 학교생활일지 초안으로 정리해요" },
];

export default function ReflectView({ status, canAsk, onLeave }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [phase, setPhase] = useState("menu");     // menu · chat · draft · week
  const [kind, setKind] = useState("lesson");
  const [turns, setTurns] = useState([]);         // { role, text }
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState(null);
  const [care, setCare] = useState("");
  const [ready, setReady] = useState(false);
  const [draft, setDraft] = useState(null);
  const [week, setWeek] = useState(null);
  const [days, setDays] = useState(7);
  const listRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [turns, busy, error, draft, week]);
  useEffect(() => { if (phase === "chat" && !busy) inputRef.current?.focus(); }, [phase, busy]);

  const fail = (e, retry) => setError({ text: e.message, retry });

  const start = async (k) => {
    setKind(k); setTurns([]); setDraft(null); setCare(""); setReady(false); setError(null);
    setPhase("chat"); setBusy("q");
    try {
      const r = await api.helpReflect({ kind: k, history: [], message: "" });
      setTurns([{ role: "assistant", text: r.reply }]);
    } catch (e) { fail(e, false); } finally { setBusy(""); }
  };

  const answer = async () => {
    const message = input.trim();
    if (!message || busy) return;
    setError(null);
    const history = turns;
    setTurns([...history, { role: "user", text: message }]);
    setInput(""); setBusy("q");
    try {
      const r = await api.helpReflect({ kind, history, message });
      setTurns((t) => [...t, { role: "assistant", text: r.reply }]);
      if (r.care) setCare(r.care_note);
      if (r.ready) setReady(true);
    } catch (e) {
      setTurns(history); setInput(message);
      fail(e, e.status !== 400 && e.status !== 403 && e.status !== 429);
    } finally { setBusy(""); }
  };

  const makeDraft = async () => {
    setBusy("draft"); setError(null);
    try {
      setDraft(await api.helpReflectDraft({ kind, history: turns }));
      setPhase("draft");
    } catch (e) { fail(e, false); } finally { setBusy(""); }
  };

  const useDraft = () => {
    navigate(`/journals/new?kind=${kind}`, { state: { draft: { kind, title: draft.title, fields: draft.fields } } });
    onLeave();
  };

  const reviewWeek = async () => {
    setPhase("week"); setWeek(null); setBusy("week"); setError(null);
    try { setWeek(await api.helpReviewWeek({ days })); } catch (e) { fail(e, false); } finally { setBusy(""); }
  };

  const answered = turns.filter((t) => t.role === "user").length;

  return (
    <>
      <div className="ha-body" ref={listRef} aria-live="polite">
        {phase === "menu" && (
          <div className="rf-menu">
            <p className="rf-hello">{user?.name ? `${user.name}님, ` : ""}오늘 하루 어땠어요? 질문에 답하다 보면 일지가 저절로 정리돼요.</p>
            {!canAsk && status && (
              <div className="notice" style={{ fontSize: 13 }}>
                {!status.enabled ? "AI 도우미가 지금은 꺼져 있어요." : !status.ready ? "AI 도우미가 아직 준비되지 않았어요."
                  : "AI 사용 동의를 거둔 상태라 회고 도우미를 쓸 수 없어요."}
              </div>
            )}
            {KINDS.map((k) => (
              <button key={k.kind} type="button" className="rf-card" disabled={!canAsk} onClick={() => start(k.kind)}>
                <b>{k.title}</b><span>{k.desc}</span>
              </button>
            ))}
            <div className="rf-card rf-week">
              <b>이번 주 돌아보기</b>
              <span>내가 쓴 일지를 읽고 잘한 점과 다음에 해 볼 것을 정리해요</span>
              <div className="row" style={{ gap: 6, marginTop: 6 }}>
                <select className="select" style={{ width: "auto", padding: "4px 8px" }} value={days}
                  onChange={(e) => setDays(Number(e.target.value))} aria-label="돌아볼 기간">
                  <option value={7}>최근 7일</option><option value={14}>최근 14일</option><option value={30}>최근 30일</option>
                </select>
                <button type="button" className="btn btn-sm" disabled={!canAsk} onClick={reviewWeek}>돌아보기</button>
              </div>
            </div>
          </div>
        )}

        {(phase === "chat" || phase === "draft") && turns.map((m, i) => (
          <div key={i} className={`ha-msg ha-${m.role}`}><div className="ha-bubble">{m.text}</div></div>
        ))}
        {care && <div className="notice rf-care" role="alert">{care}</div>}
        {busy && (
          <div className="ha-msg ha-assistant"><div className="ha-bubble ha-wait"><span className="spinner" aria-hidden="true" />
            {busy === "draft" ? " 일지로 정리하는 중…" : busy === "week" ? " 내 일지를 읽는 중…" : " 생각하는 중…"}</div></div>
        )}

        {phase === "draft" && draft && (
          <div className="fg-result rf-draft" role="region" aria-label="일지 초안">
            <b>일지 초안 미리보기</b>
            <p className="fg-small">내가 한 말만으로 정리했어요. 아직 저장되지 않았어요.</p>
            {draft.title && <p className="fg-line"><b>제목</b> {draft.title}</p>}
            {draft.fields.map((f) => <p key={f.key} className="fg-line"><b>{f.label}</b><br />{f.text}</p>)}
            {draft.warnings.map((w) => <div key={w} className="notice" style={{ fontSize: 13 }}>{w}</div>)}
            <div className="fg-actions">
              <button type="button" className="btn btn-sm btn-primary" onClick={useDraft}>이 내용으로 일지 쓰기</button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPhase("chat")}>더 이야기하기</button>
            </div>
          </div>
        )}

        {phase === "week" && week && (
          <div className="fg-result rf-draft" role="region" aria-label="이번 주 돌아보기">
            <b>최근 {week.days}일 돌아보기 · 일지 {week.count}편</b>
            <p className="fg-line" style={{ marginTop: 6 }}>{week.summary}</p>
            <Lst title="잘한 점" items={week.strengths} />
            <Lst title="자주 보이는 모습" items={week.patterns} />
            <Lst title="다음에 해 볼 것" items={week.next} />
            <Lst title="생각해 볼 질문" items={week.questions} />
            {week.cited.length > 0 && (
              <div className="fg-list"><b>참고한 일지</b>
                <ul>{week.cited.map((j) => (
                  <li key={j.id}><Link to={`/journals/${j.id}`} onClick={onLeave}>{j.date} · {j.title}</Link></li>
                ))}</ul>
              </div>
            )}
            <p className="fg-small">AI 정리는 참고용이에요. 내 일지에 없는 내용이 있다면 무시해 주세요.</p>
          </div>
        )}

        {error && (
          <div className="notice notice-error" style={{ fontSize: 13 }}>
            {error.text}
            {error.retry && <> <button type="button" className="btn btn-sm" onClick={answer}>다시 시도</button></>}
          </div>
        )}
      </div>

      {phase !== "menu" && (
        <div className="ha-chips">
          <button type="button" className="ha-chip" onClick={() => { setPhase("menu"); setError(null); setCare(""); }}>← 처음으로</button>
          {phase === "chat" && (
            <button type="button" className={`ha-chip${ready ? " rf-ready" : ""}`} disabled={answered < 1 || !!busy} onClick={makeDraft}>
              일지로 정리하기
            </button>
          )}
        </div>
      )}
      {phase === "chat" && (
        <div className="ha-input">
          <textarea ref={inputRef} rows={2} maxLength={500} value={input} disabled={!!busy}
            placeholder="편하게 답해 주세요. 없으면 '없어요'라고 적어도 돼요 (Enter 보내기)" aria-label="회고 질문에 답하기"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); answer(); } }} />
          <button type="button" className="btn btn-primary btn-sm" disabled={!!busy || !input.trim()} onClick={answer}>보내기</button>
        </div>
      )}
    </>
  );
}

function Lst({ title, items }) {
  if (!items || !items.length) return null;
  return <div className="fg-list"><b>{title}</b><ul>{items.map((x) => <li key={x}>{x}</li>)}</ul></div>;
}
