// 노동법 궁금해요(출근해 시안 labor 조각). 서버가 공식 자료 목록(data/labor)에서 근거를 찾을 때만 답하고,
// 근거가 없거나 위험한 말이면 답을 지어내지 않고 1350·고민 게시판으로 안내한다.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, LABOR_KEY_PREFIX } from "../api.js";
import { Head, Loading, shortDate, useLoad, useToast } from "../ui.jsx";

function Fallback({ hotline, why }) {
  const phone = hotline?.phone || "1350";
  return (
    <div className="warm col" style={{ gap: 8 }}>
      <b>{why}</b>
      <span>고용노동부 고객상담센터 <a href={`tel:${phone}`} style={{ fontWeight: 700 }}>{phone}</a>에 전화하거나, 고민 게시판에 물어보세요. 담당 선생님께 알리려면 한 주 체크하기를 써요.</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <a className="btn line" style={{ height: 40 }} href={`tel:${phone}`}>{phone}에 전화하기</a>
        <Link className="btn ghost" style={{ height: 40 }} to="/board">고민 게시판에 묻기</Link>
      </div>
    </div>
  );
}

function Answer({ a, meta }) {
  if (a.state !== "answered") {
    return <Fallback hotline={meta.hotline} why={a.state === "danger"
      ? "지금 많이 힘든 상황일 수 있어요. 혼자 견디지 말고 바로 도움을 받아요."
      : "공식 자료에서 이 질문의 근거를 찾지 못했어요. 지어내서 답하지 않을게요."} />;
  }
  return (
    <>
      <p style={{ fontSize: 15, lineHeight: 1.75, color: "#343C52", whiteSpace: "pre-wrap" }}>{a.answer}</p>
      {a.sources?.length > 0 && (
        <div style={{ background: "#F5F6FA", borderRadius: 12, padding: "12px 14px", display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="small" style={{ fontWeight: 700 }}>출처</span>
          {a.sources.map((s) => (
            <a key={s.url + s.title} href={s.url} target="_blank" rel="noopener noreferrer" style={{ fontSize: 14, fontWeight: 500 }}>
              {s.org ? s.org + " · " : ""}{s.title}<span aria-hidden="true"> ↗</span>
            </a>
          ))}
        </div>
      )}
    </>
  );
}

// 서버는 누가 무엇을 물었는지 남기지 않는다(labor_questions 는 학교·주제 개수만).
// 그래서 '내가 물어본 질문'은 이 기기(localStorage)에만, 계정마다 따로 최근 30개까지 둔다. 로그아웃하면 지운다(App.jsx).
const HIST_MAX = 30;
const histKey = (me) => LABOR_KEY_PREFIX + (me?.id ?? "x");
function readHist(me) {
  try {
    const v = JSON.parse(window.localStorage.getItem(histKey(me)) || "[]");
    return Array.isArray(v) ? v : [];
  } catch { return []; }
}
function writeHist(me, items) {
  try {
    if (items.length) window.localStorage.setItem(histKey(me), JSON.stringify(items.slice(0, HIST_MAX)));
    else window.localStorage.removeItem(histKey(me));
  } catch { /* 저장 공간이 없거나 막힌 브라우저면 목록만 못 남김 */ }
}

export default function Labor({ me, onChange }) {
  const toast = useToast();
  const [meta, err] = useLoad(() => api.get("/s/labor/meta"));
  const [hist, setHistState] = useState(() => readHist(me));
  const setHist = (items) => { const v = items.slice(0, HIST_MAX); setHistState(v); writeHist(me, v); };
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [cur, setCur] = useState(null);           // 지금 보는 답 { question, ...ask 응답 }
  const [failed, setFailed] = useState("");       // 503 등 AI 를 못 쓸 때
  if (!meta) return <Loading error={err} />;

  const consent = async () => {
    try { onChange(await api.patch("/me", { labor_ai_ok: true })); toast("동의했어요. 이제 물어볼 수 있어요."); } catch (x) { toast(x.message); }
  };
  const ask = async (e) => {
    e.preventDefault();
    const text = q.trim();
    if (text.length < 5) return toast("궁금한 것을 5자 이상 적어 주세요.");
    setBusy(true); setFailed("");
    try {
      const r = await api.post("/s/labor/ask", { question: text });
      const item = {
        lid: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        question: text, state: r.state, topic: r.topic || "",
        answer: r.answer || "", sources: r.sources || [], created_at: new Date().toISOString(),
      };
      setCur(item);
      setHist([item, ...hist]);
      setQ("");
    } catch (x) {
      if (x.status === 503) setFailed(x.message);
      else toast(x.message);
    } finally { setBusy(false); }
  };
  const del = (h) => {
    if (!window.confirm("이 질문을 이 기기의 목록에서 지울까요?")) return;
    setHist(hist.filter((x) => x.lid !== h.lid));
    if (cur?.lid === h.lid) setCur(null);
  };
  const delAll = () => {
    if (!window.confirm("이 기기에 남은 질문을 모두 지울까요?")) return;
    setHist([]);
    setCur(null);
  };
  const topicLabel = Object.fromEntries((meta.topics || []).map((t) => [t.key, t.label]));
  const canAsk = meta.ai_ready && me.labor_ai_ok;

  return (
    <>
      <Head title="노동법 궁금해요" sub="고용노동부, 국가법령정보센터 같은 공식 자료에 있는 내용만으로 답해요." />
      {!meta.ai_ready ? (
        <Fallback hotline={meta.hotline} why="지금은 AI 답변을 쓸 수 없어요." />
      ) : !me.labor_ai_ok ? (
        <section className="card col" style={{ gap: 12 }}>
          <h2>처음 한 번, 동의가 필요해요</h2>
          <p className="sub" style={{ lineHeight: 1.7 }}>질문 글만 AI 업체(Anthropic)로 보내 공식 자료와 맞춰 답을 만들어요. 이름·학교·회사는 보내지 않아요. 질문에 이름이나 회사 이름은 적지 말아 주세요. 동의는 내 정보에서 언제든 끌 수 있어요.</p>
          <button className="btn" style={{ alignSelf: "flex-start" }} onClick={consent}>동의하고 물어보기</button>
        </section>
      ) : (
        <form className="card col" style={{ gap: 12 }} onSubmit={ask}>
          <label className="field"><span>궁금한 것을 물어보세요</span>
            <span style={{ display: "flex", gap: 8 }}>
              <input type="text" value={q} maxLength={1000} onChange={(e) => setQ(e.target.value)} placeholder="예) 수습 기간에도 최저임금을 받나요?" style={{ flex: 1 }} />
              <button className="btn" disabled={busy || !canAsk}>{busy ? "찾는 중…" : "물어보기"}</button>
            </span>
          </label>
          {meta.topics?.length > 0 && (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <span className="small" style={{ fontWeight: 700, marginRight: 4 }}>이런 걸 물어볼 수 있어요</span>
              {meta.topics.map((t) => <span key={t.key} className="chip" style={{ display: "inline-flex", alignItems: "center" }}>{t.label}</span>)}
            </div>
          )}
        </form>
      )}
      {failed && <Fallback hotline={meta.hotline} why={failed} />}
      <div className="row">
        <section className="card wide" style={{ gap: 14 }}>
          {cur ? (
            <>
              <span className="sub">Q. {cur.question}</span>
              {cur.topic && topicLabel[cur.topic] && <span className="small">주제 · {topicLabel[cur.topic]}</span>}
              <Answer a={cur} meta={meta} />
            </>
          ) : <p className="sub">질문하면 여기에 답이 나와요. 아래 내가 물어본 질문을 눌러 다시 볼 수도 있어요.</p>}
          {meta.notice && <p className="small" style={{ lineHeight: 1.6 }}>{meta.notice}</p>}
          <div className="col" style={{ gap: 8, borderTop: "1px solid #EEF0F5", paddingTop: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <h2 style={{ fontSize: 16, flex: 1 }}>내가 물어본 질문</h2>
              {hist.length > 0 && <button className="chip" onClick={delAll}>모두 지우기</button>}
            </div>
            <p className="small" style={{ lineHeight: 1.6 }}>질문과 답은 서버에 남기지 않고 이 기기에만 최근 {HIST_MAX}개까지 보관해요. 로그아웃하면 지워져요. 함께 쓰는 컴퓨터라면 다 본 뒤 지워 주세요.</p>
            {hist.length ? hist.map((h) => (
              <div key={h.lid} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <button className="rec" style={{ flex: 1, border: "none", textAlign: "left", cursor: "pointer" }} onClick={() => setCur(h)}>
                  <span className="small">{shortDate(h.created_at)} · </span>{h.question}
                </button>
                <button className="chip" aria-label={`${h.question} 지우기`} onClick={() => del(h)}>지우기</button>
              </div>
            )) : <p className="small">아직 물어본 질문이 없어요.</p>}
          </div>
        </section>
        <aside className="side">
          <h2 style={{ fontSize: 16 }}>내 상황이 걱정된다면</h2>
          <Link className="link-row" to="/checkin">선생님께 알리기 (한 주 체크하기)<span aria-hidden="true">›</span></Link>
          <Link className="link-row" to="/board">고민 게시판에 묻기<span aria-hidden="true">›</span></Link>
          <a className="link-row" href={`tel:${meta.hotline?.phone || "1350"}`}>{meta.hotline?.name || "고용노동부 고객상담센터"} {meta.hotline?.phone || "1350"}<span aria-hidden="true">›</span></a>
          {meta.sources?.length > 0 && (
            <section className="card col" style={{ gap: 6, padding: "18px 20px" }}>
              <span className="small" style={{ fontWeight: 700 }}>답에 쓰는 공식 자료</span>
              {meta.sources.map((s) => <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer" style={{ fontSize: 14 }}>{s.org}<span aria-hidden="true"> ↗</span></a>)}
            </section>
          )}
          <p className="small" style={{ lineHeight: 1.6 }}>이 답변은 공식 자료를 쉽게 정리한 것이며 법률 상담을 대신하지 않아요. 내 상황에 맞는 답은 상담센터에 물어보세요.</p>
        </aside>
      </div>
    </>
  );
}
