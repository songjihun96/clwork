// 상담 강사(강사잇다) 화면: 모든 학교의 고민 글을 보고 답한다. 학생 이름·학교·반·회사는 가려져 있다.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Badge, Head, Loading, shortDate, useLoad, useToast } from "../ui.jsx";

const TABS = [["open", "답변 기다리는 글"], ["mine", "내가 답한 글"], ["done", "채택·종료"]];

export default function Counselor() {
  const toast = useToast();
  const [tab, setTab] = useState("open");
  const [list, err, reloadList] = useLoad(() => api.get("/c/posts", { tab }), [tab]);
  const [stats, , reloadStats] = useLoad(() => api.get("/c/stats"));
  const [sel, setSel] = useState(null);
  const [p, setP] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (list) setSel(list.items[0]?.id || null); }, [list]);
  useEffect(() => {
    if (!sel) { setP(null); return; }
    api.get(`/c/posts/${sel}`).then((x) => { setP(x); setText(x.my_answer?.body || ""); }).catch((x) => toast(x.message));
  }, [sel, toast]);

  const send = async () => {
    setBusy(true);
    try {
      const x = await api.post(`/c/posts/${p.id}/answer`, { body: text });
      setP(x);
      reloadList(); reloadStats();
      toast(p.my_answer ? "답변을 고쳤어요" : "답변을 올렸어요. 학생에게 알림이 가요.");
    } catch (e) { toast(e.message); } finally { setBusy(false); }
  };
  const open = p && p.state !== "adopted" && p.state !== "closed";

  return (
    <>
      <Head title="고민 게시판" sub="직업계고 현장실습생과 졸업 1년 차 신입의 고민이에요. 학생 이름·학교·회사는 가려서 보여요. 채택받은 답변 수로 학생상담인증마크를 받아요." />
      {stats && (
        <section className="card" style={{ display: "flex", gap: 24, flexWrap: "wrap", alignItems: "center" }}>
          <span className="col" style={{ gap: 2 }}><span className="small">내 답변</span><b style={{ fontSize: 24 }}>{stats.answers}개</b></span>
          <span className="col" style={{ gap: 2 }}><span className="small">채택</span><b style={{ fontSize: 24 }}>{stats.adopt_count}회 <Badge badge={stats.badge} /></b></span>
          <span className="small" style={{ flex: "1 1 260px" }}>
            {stats.next ? `${stats.left ?? stats.next.left}회 더 채택받으면 ${stats.next.name} 마크를 받아요.` : "가장 높은 등대 마크를 받았어요."} 같은 학생에게 받은 채택은 {stats.same_student_cap}회까지만 세요.
          </span>
        </section>
      )}
      <div className="tabs">
        {TABS.map(([k, label]) => <button key={k} className={"tab" + (tab === k ? " on" : "")} onClick={() => setTab(k)}>{label}</button>)}
      </div>
      {!list ? <Loading error={err} /> : (
        <div className="row">
          <aside className="side" style={{ flex: "1 1 300px" }}>
            {list.items.length ? list.items.map((b) => (
              <button key={b.id} className={"qitem" + (sel === b.id ? " on" : "")} onClick={() => setSel(b.id)}>
                <span style={{ fontSize: 15, fontWeight: 700 }}>{b.title}</span>
                <span style={{ display: "flex", justifyContent: "space-between", width: "100%", alignItems: "center" }}>
                  <span className="small">{shortDate(b.created_at)} · 답변 {b.answer_count}개{b.answered_by_me ? " · 내가 답함" : ""}</span>
                  {b.danger && <span className="stat s-warm">선생님이 함께 봐요</span>}
                </span>
              </button>
            )) : <p className="small">여기에 해당하는 글이 없어요.</p>}
          </aside>
          {p && (
            <div className="wide">
              <section className="card col" style={{ gap: 10 }}>
                <span className="small">{shortDate(p.created_at)} · 직업계고 현장실습생</span>
                <h2 style={{ fontSize: 20, lineHeight: 1.5 }}>{p.title}</h2>
                <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{p.body}</p>
              </section>
              {p.danger && <div className="warm">걱정되는 내용이 있어 학생의 담당 선생님께 이미 알렸어요. 답변에는 1350(고용노동부)·112·119처럼 바로 도움받을 곳도 함께 적어 주세요.</div>}
              {p.ai_answer && (
                <section style={{ background: "#EEF2FF", borderRadius: 16, padding: "16px 20px" }}>
                  <span style={{ fontSize: 13, fontWeight: 700, color: "#1A3FA8" }}>AI 첫 답변(학생이 먼저 본 내용)</span>
                  <p style={{ fontSize: 15, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{p.ai_answer}</p>
                </section>
              )}
              {p.reasks.map((r, i) => (
                <section key={i} className="card col" style={{ gap: 6, background: "#FFF8F0" }}>
                  <span className="stat s-warm" style={{ alignSelf: "flex-start" }}>학생이 답변을 다시 부탁했어요 · {shortDate(r.created_at)}</span>
                  {r.reasons.length > 0 && <span style={{ fontSize: 14 }}>{r.reasons.join(" · ")}</span>}
                  {r.note && <p className="sub" style={{ whiteSpace: "pre-wrap" }}>{r.note}</p>}
                </section>
              ))}
              {p.answers.filter((a) => !a.mine).map((a) => (
                <section key={a.id} className={"ans" + (a.adopted ? " picked" : "")}>
                  <span style={{ display: "flex", alignItems: "center", gap: 8 }}><b>{a.counselor}</b><Badge badge={a.badge} /><span className="small">채택 {a.adopt_count}회</span>{a.adopted && <span className="stat s-green">채택됨</span>}</span>
                  <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{a.body}</p>
                </section>
              ))}
              {open ? (
                <section className="card col" style={{ gap: 12, boxShadow: "0 0 0 2px #2453D4" }}>
                  <h2 style={{ fontSize: 16 }}>{p.my_answer ? "내 답변 고치기" : "답변 쓰기"}</h2>
                  <textarea rows={7} maxLength={3000} value={text} onChange={(e) => setText(e.target.value)} style={{ border: "1px solid #DDE1EA", borderRadius: 12, padding: "12px 14px", lineHeight: 1.6 }}
                    placeholder="학생이 오늘 바로 해 볼 수 있는 방법을 구체적으로 적어 주세요. 참으라고만 하지 말고, 법·안전 문제는 선생님이나 1350에 알리도록 안내해 주세요." />
                  <span className="small">20자 이상 · 학생 개인정보를 묻지 마세요.</span>
                  <button className="btn" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={send}>{busy ? "올리는 중…" : p.my_answer ? "고친 답변 올리기" : "답변 올리기"}</button>
                </section>
              ) : p.answers.filter((a) => a.mine).map((a) => (
                <section key={a.id} className={"ans" + (a.adopted ? " picked" : "")}>
                  <span style={{ display: "flex", gap: 8, alignItems: "center" }}><b>내 답변</b>{a.adopted && <span className="stat s-green">채택됨</span>}</span>
                  <p style={{ fontSize: 15, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{a.body}</p>
                </section>
              ))}
            </div>
          )}
        </div>
      )}
    </>
  );
}
