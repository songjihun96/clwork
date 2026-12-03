import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";

/** 예상 면접 질문 30개(2026-11).
 *  저장된 자기소개서(항목을 모두 합쳐 300자 이상)로 AI 가 면접 질문을 만든다.
 *  자소서 확인 · 직무·전공 · 인성·태도 세 갈래로 나누고, 만들 때마다 모두 남긴다. */
export default function InterviewQuestions() {
  const { id } = useParams();
  const [letter, setLetter] = useState(null);
  const [data, setData] = useState(null);        // 서버 목록 응답
  const [selected, setSelected] = useState(null); // 보고 있는 묶음 id
  const [filter, setFilter] = useState("all");
  const [aiOk, setAiOk] = useState(null);
  const [pdfOk, setPdfOk] = useState(true);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);
  const [queue, setQueue] = useState(null);
  const [dl, setDl] = useState("");
  const [msg, setMsg] = useState(null);
  const [error, setError] = useState("");

  const load = async (pick) => {
    const d = await api.interviewQuestions(id);
    setData(d);
    setSelected((cur) => pick ?? (d.sets.some((s) => s.id === cur) ? cur : d.sets[0]?.id ?? null));
  };

  useEffect(() => {
    api.coverLetter(id).then(setLetter).catch((e) => setError(e.message));
    load().catch((e) => setError(e.message));
    api.aiStatus().then(setAiOk).catch(() => setAiOk({ available: false }));
    api.journalMeta().then((m) => setPdfOk(m.pdf_available !== false)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const make = async () => {
    setBusy(true);
    setTick(0);
    setQueue(null);
    setMsg(null);
    try {
      const { job_id } = await api.makeInterviewQuestions(id);
      const result = await api.waitAiJob(job_id, {
        onTick: (sec, job) => { setTick(sec); setQueue(job?.queue_position ?? null); },
      });
      await load(result.set_id);
      setFilter("all");
      setMsg(result.short
        ? { type: "error", text: `질문을 ${result.count}개만 만들었습니다. 다시 만들면 30개를 채워 볼 수 있습니다.` }
        : { type: "ok", text: "면접 질문 30개를 만들었습니다. 아래에서 확인해 보세요." });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const consent = async () => {
    try {
      await api.setAiConsent(true);
      setAiOk(await api.aiStatus());
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    }
  };

  const download = async (fmt) => {
    setDl(fmt);
    try {
      await api.downloadInterviewQuestions(selected, fmt);
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setDl("");
    }
  };

  const remove = async () => {
    if (!confirm("이 면접 질문 묶음을 지울까요? 지우면 되돌릴 수 없습니다.")) return;
    try {
      await api.deleteInterviewQuestions(selected);
      await load();   // 지운 묶음이 없으니 가장 최근 묶음을 보여 준다
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    }
  };

  if (error) {
    return (
      <div className="wrap page" style={{ maxWidth: 860 }}>
        <div className="notice notice-error">{error}</div>
        <Link className="btn" to="/cover-letters" style={{ marginTop: 12 }}>자기소개서 목록</Link>
      </div>
    );
  }
  if (!data || !letter) return <div className="wrap page"><p>불러오는 중…</p></div>;

  const ready = data.letter_chars >= data.min_chars;
  const current = data.sets.find((s) => s.id === selected) || null;
  const catLabel = Object.fromEntries(data.categories.map((c) => [c.key, c.label]));
  const shown = current
    ? current.questions.filter((q) => filter === "all" || q.category === filter) : [];
  const canAi = aiOk?.available && aiOk?.consented;

  return (
    <div className="wrap page iq-page" style={{ maxWidth: 860 }}>
      <Link to={`/cover-letters/${id}`} className="meta" style={{ textDecoration: "none" }}>
        ← 자기소개서로 돌아가기
      </Link>
      <span className="label" style={{ display: "block", marginTop: 12 }}>자기소개서 · {letter.title || "제목 없음"}</span>
      <h1 style={{ marginTop: 4 }}>예상 면접 질문 {data.total}개</h1>
      <p style={{ color: "var(--steel)", fontSize: 14, lineHeight: 1.8, marginTop: 6 }}>
        내가 저장한 자기소개서를 읽고 면접관이 물을 법한 질문을 만듭니다.
        {" "}{data.categories.map((c) => `${c.label} ${c.count}개`).join(" · ")}로 나눠 보여 드려요.
        자기소개서에 적은 내용만 근거로 묻습니다.
      </p>

      <div className="panel" style={{ marginTop: 16 }}>
        <div className="row" style={{ alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <div style={{ flex: "1 1 260px" }}>
            <b>자기소개서 {data.letter_chars.toLocaleString()}자</b>
            <span className="meta"> / {data.min_chars}자 이상이면 만들 수 있어요</span>
            {!ready && (
              <div className="meta" style={{ marginTop: 4, color: "var(--color-warning)" }}>
                {data.min_chars - data.letter_chars}자 더 쓰고 저장하면 면접 질문을 만들 수 있습니다.
              </div>
            )}
          </div>
          {canAi ? (
            <button className="btn btn-primary" onClick={make} disabled={busy || !ready}>
              {busy
                ? (queue ? `앞에 ${queue}명 기다리는 중…` : `만드는 중… ${tick}초`)
                : data.sets.length ? "새로 30개 만들기" : "면접 질문 30개 만들기"}
            </button>
          ) : aiOk && aiOk.available ? (
            <button className="btn btn-primary" onClick={consent}>AI 이용에 동의하고 시작</button>
          ) : (
            <span className="meta">AI 기능을 지금은 쓸 수 없습니다.</span>
          )}
        </div>
        {busy && (
          <p className="meta" style={{ margin: "10px 0 0" }}>
            30개를 만드느라 1분쯤 걸릴 수 있어요. 이 화면을 그대로 두세요.
          </p>
        )}
        {aiOk && aiOk.available && !aiOk.consented && (
          <p className="meta" style={{ margin: "10px 0 0", lineHeight: 1.7 }}>
            면접 질문은 AI 가 자기소개서를 읽고 만듭니다. 이름 같은 개인정보는 가린 뒤 보냅니다.
            동의는 내 정보에서 언제든 거둘 수 있습니다.
          </p>
        )}
      </div>

      {msg && (
        <div className={`notice ${msg.type === "ok" ? "notice-ok" : "notice-error"}`} style={{ marginTop: 12 }}>
          {msg.text}
        </div>
      )}

      {data.sets.length === 0 ? (
        <div className="empty" style={{ marginTop: 20 }}>
          <h3>아직 만든 면접 질문이 없습니다</h3>
          <p>자기소개서를 다 썼다면 위 버튼을 눌러 보세요.</p>
        </div>
      ) : (
        <>
          <div className="row iq-toolbar" style={{ marginTop: 20, gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <label className="meta" htmlFor="iq-set">만든 날</label>
            <select id="iq-set" value={selected ?? ""} onChange={(e) => setSelected(Number(e.target.value))}
              style={{ maxWidth: "100%" }}>
              {data.sets.map((s, i) => (
                <option key={s.id} value={s.id}>
                  {fmtDate(s.created_at)} · {s.count}개{i === 0 ? " (최근)" : ""}
                </option>
              ))}
            </select>
            <div className="spacer" />
            <button className="btn" onClick={() => download("docx")} disabled={!current || !!dl}>
              {dl === "docx" ? "만드는 중…" : "워드로 받기"}
            </button>
            <button className="btn" onClick={() => download("pdf")} disabled={!current || !!dl || !pdfOk}
              title={pdfOk ? "" : "지금은 PDF 를 만들 수 없습니다. 워드로 받아 주세요"}>
              {dl === "pdf" ? "만드는 중…" : "PDF로 받기"}
            </button>
            <button className="btn btn-ghost" onClick={remove} disabled={!current}>지우기</button>
          </div>

          {current?.letter_changed && (
            <div className="notice" style={{ marginTop: 12 }}>
              이 질문을 만든 뒤 자기소개서를 고쳤습니다. 고친 글로 다시 만들려면 <b>새로 30개 만들기</b>를 누르세요.
            </div>
          )}

          {current && (
            <>
              <div className="iq-filter" role="tablist" style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 14 }}>
                {[["all", `전체 ${current.count}`],
                  ...data.categories.map((c) => [c.key,
                    `${c.label} ${current.questions.filter((q) => q.category === c.key).length}`])]
                  .map(([key, label]) => (
                    <button key={key} role="tab" aria-selected={filter === key}
                      className={`btn ${filter === key ? "btn-primary" : "btn-ghost"}`}
                      style={{ padding: "5px 12px", fontSize: 13 }}
                      onClick={() => setFilter(key)}>
                      {label}
                    </button>
                  ))}
              </div>

              <ol className="iq-list" style={{ listStyle: "none", padding: 0, margin: "12px 0 0" }}>
                {shown.map((q, i) => (
                  <li key={q.id} className="panel" style={{ marginTop: i ? 8 : 0, padding: "14px 16px" }}>
                    {(filter === "all" && (i === 0 || shown[i - 1].category !== q.category)) && (
                      <div className="label" style={{ marginBottom: 6 }}>{catLabel[q.category] || q.category}</div>
                    )}
                    <div style={{ display: "flex", gap: 10 }}>
                      <b style={{ color: "var(--signal)", minWidth: 26 }}>{q.id}.</b>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 600, lineHeight: 1.6 }}>{q.question}</div>
                        {q.intent && (
                          <div className="meta" style={{ marginTop: 4, lineHeight: 1.6 }}>
                            질문 의도 · {q.intent}
                          </div>
                        )}
                        {q.source && (
                          <div className="meta" style={{ marginTop: 2, lineHeight: 1.6 }}>
                            관련 항목 · {q.source}
                          </div>
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
              <p className="meta" style={{ marginTop: 14, lineHeight: 1.7 }}>
                AI 가 만든 예상 질문입니다. 실제 면접 질문과 다를 수 있어요. 답은 내 경험대로,
                내 말로 준비하세요.
              </p>
            </>
          )}
        </>
      )}
    </div>
  );
}

function fmtDate(v) {
  // 서버는 UTC 로 준다(끝에 Z 가 없다). 한국 시각으로 보여 준다.
  const s = String(v || "");
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`);
  if (Number.isNaN(d.getTime())) return s.slice(0, 16).replace("T", " ");
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
