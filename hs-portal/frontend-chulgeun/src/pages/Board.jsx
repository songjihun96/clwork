import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import { Badge, Head, Loading, shortDate, useLoad, useToast } from "../ui.jsx";

const REASONS = ["내 상황과 달라요", "너무 일반적이에요", "더 구체적인 방법이 필요해요"];

function statusOf(p) {
  if (p.state === "adopted") return ["채택 완료", "s-green"];
  if (p.state === "closed") return ["닫힘", "s-blue"];
  if (p.reasking) return ["답변 다시 받는 중", "s-warm"];
  if (p.answer_count) return ["답변 " + p.answer_count + "개", "s-blue"];
  return ["답변 기다리는 중", "s-warm"];
}

export default function Board({ me }) {
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const [list, err, reloadList] = useLoad(() => api.get("/s/posts"));
  const [sel, setSel] = useState(null);
  const [post, setPost] = useState(null);
  const writing = sp.get("write") === "1";
  const [form, setForm] = useState({ title: "", body: "" });
  const [reask, setReask] = useState(false);
  const [why, setWhy] = useState(new Set());
  const [why2, setWhy2] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (list && sel === null && list.items.length) setSel(list.items[0].id);
  }, [list, sel]);
  useEffect(() => {
    if (!sel) return;
    setReask(false); setWhy(new Set()); setWhy2("");
    api.get(`/s/posts/${sel}`).then(setPost).catch((x) => toast(x.message));
  }, [sel, toast]);
  // AI 첫 답변을 기다리는 중이면 몇 초 뒤 다시 본다
  useEffect(() => {
    if (!post || post.ai_state !== "wait") return;
    const t = setTimeout(() => api.get(`/s/posts/${post.id}`).then(setPost).catch(() => {}), 4000);
    return () => clearTimeout(t);
  }, [post]);

  if (!list) return <Loading error={err} />;
  const setWriting = (on) => setSp(on ? { write: "1" } : {});

  const submit = async () => {
    setBusy(true);
    try {
      const p = await api.post("/s/posts", form);
      setForm({ title: "", body: "" });
      setWriting(false);
      reloadList();
      setSel(p.id);
      setPost(p);
      toast(p.danger ? "올렸어요. 걱정되는 내용이라 담당 선생님께 바로 알렸어요." : "올렸어요. 강사님 답변이 달리면 알려 드려요.");
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const act = async (path, body, msg) => {
    try { setPost(await api.post(`/s/posts/${post.id}/${path}`, body)); reloadList(); toast(msg); } catch (x) { toast(x.message); }
  };
  const del = async () => {
    if (!window.confirm("이 고민 글을 지울까요?")) return;
    try { await api.del(`/s/posts/${post.id}`); setSel(null); setPost(null); reloadList(); toast("지웠어요"); } catch (x) { toast(x.message); }
  };

  const ad = post?.answers?.find((a) => a.adopted);
  const open = post && post.state !== "adopted" && post.state !== "closed";

  return (
    <>
      <Head title="고민 게시판" sub="고민을 올리면 전문 강사님들이 답해 줘요. 내 글은 나와 우리 학교 담당 선생님만 볼 수 있고, 담당 선생님도 코멘트를 남길 수 있어요." />
      <div className="row">
        <aside className="side" style={{ flex: "1 1 280px" }}>
          <button className="btn" onClick={() => setWriting(!writing)}>{writing ? "쓰기 닫기" : "새 고민 쓰기"}</button>
          <h2 style={{ fontSize: 16 }}>내 질문 {list.items.length}개</h2>
          {list.items.map((x) => {
            const s = statusOf(x);
            return (
              <button key={x.id} className={"qitem" + (sel === x.id && !writing ? " on" : "")} onClick={() => { setWriting(false); setSel(x.id); }}>
                <span style={{ fontSize: 15, fontWeight: 700 }}>{x.title}</span>
                <span style={{ display: "flex", justifyContent: "space-between", alignItems: "center", width: "100%" }}>
                  <span className="small">{shortDate(x.created_at)}{x.comment_count ? " · 선생님 코멘트 " + x.comment_count : ""}</span><span className={"stat " + s[1]}>{s[0]}</span>
                </span>
              </button>
            );
          })}
          <section className="card col" style={{ gap: 8, padding: 20 }}>
            <h2 style={{ fontSize: 15 }}>학생상담인증마크</h2>
            <span className="small">강사님이 학생에게 채택받은 횟수로 받아요.</span>
            <span><span className="badge b-bd">반딧불</span> <span className="small">30회</span></span>
            <span><span className="badge b-gr">가로등</span> <span className="small">60회</span></span>
            <span><span className="badge b-dd">등대</span> <span className="small">100회</span></span>
          </section>
        </aside>
        <div className="wide">
          {writing || !post ? (
            writing || !list.items.length ? (
              <section className="card col" style={{ gap: 14 }}><h2>새 고민 쓰기</h2>
                <label className="field"><span>제목</span>
                  <input type="text" maxLength={120} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="예) 실수를 했는데 어떻게 말씀드려야 할까요?" />
                </label>
                <label className="field"><span>내용</span>
                  <textarea rows={7} maxLength={3000} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} placeholder="언제, 어떤 일이 있었는지 적어 주면 더 정확한 답을 받을 수 있어요" />
                </label>
                <div className="warm">이 글과 답변은 우리 학교 담당 선생님도 볼 수 있어요. 비밀글은 없어요. 회사 이름이나 사람 이름은 쓰지 않아도 돼요.</div>
                {!me.ai_ok && <p className="small">AI 첫 답변은 꺼져 있어요. 받으려면 <Link to="/me">내 정보</Link>에서 켜 주세요.</p>}
                <div style={{ display: "flex", gap: 8 }}>
                  <button className="btn" disabled={busy} onClick={submit}>{busy ? "올리는 중…" : "올리기"}</button>
                  {list.items.length > 0 && <button className="btn ghost" onClick={() => setWriting(false)}>취소</button>}
                </div>
              </section>
            ) : <Loading />
          ) : (
            <>
              <section className="card col" style={{ gap: 12 }}>
                <span className="small">{shortDate(post.created_at)} · 담당 선생님도 볼 수 있어요</span>
                <h2 style={{ fontSize: 21, lineHeight: 1.5 }}>{post.title}</h2>
                <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{post.body}</p>
                {post.answer_count === 0 && !post.comments?.length && <button className="chip" style={{ alignSelf: "flex-start" }} onClick={del}>글 지우기</button>}
              </section>
              {post.comments?.length > 0 && (
                <section className="tcm col" aria-labelledby="tcm-h">
                  <h2 id="tcm-h" style={{ fontSize: 16 }}>담당 선생님 코멘트 {post.comments.length}개</h2>
                  {post.comments.map((c) => (
                    <div key={c.id} className="tcm-item">
                      <div className="tcm-meta"><span className="tcm-tag">담당 선생님</span><b>{c.teacher}</b><span className="small">{shortDate(c.created_at)}{c.edited ? " · 고침" : ""}</span></div>
                      <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{c.body}</p>
                    </div>
                  ))}
                  <span className="small">우리 학교 담당 선생님이 남긴 말이에요. 강사님 답변처럼 채택하는 글은 아니에요.</span>
                </section>
              )}
              {post.danger && (
                <section className="warm col" style={{ gap: 8 }}>
                  <b>담당 선생님께 바로 알렸어요</b>
                  <span>걱정되는 내용이라 선생님이 먼저 연락할 거예요. 급하면 고용노동부 상담센터 1350, 위급하면 112·119에 바로 전화해요. 마음이 많이 힘들면 109(자살예방 상담)에 언제든 전화할 수 있어요.</span>
                </section>
              )}
              {post.ai_state === "done" && (
                <section style={{ background: "#EEF2FF", borderRadius: 16, padding: "18px 20px", display: "flex", flexDirection: "column", gap: 6 }}>
                  <span style={{ fontSize: 13, fontWeight: 700, color: "#1A3FA8" }}>AI 첫 답변 · 강사님 답변 전에 바로 드려요</span>
                  <p style={{ fontSize: 15, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{post.ai_answer}</p>
                </section>
              )}
              {post.ai_state === "wait" && <p className="small">AI 첫 답변을 쓰고 있어요…</p>}
              {post.answers.length ? (
                <>
                  <h2 style={{ fontSize: 16 }}>강사님 답변 {post.answers.length}개</h2>
                  {post.answers.map((a) => (
                    <section key={a.id} className={"ans" + (a.adopted ? " picked" : "")}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <b style={{ fontSize: 15 }}>{a.counselor}</b><Badge badge={a.badge} /><span className="small">채택 {a.adopt_count}회</span>
                        </span>
                        {a.adopted && <span className="stat s-green">{post.adopted_by === "teacher" ? "선생님이 추천한 답변" : "내가 채택한 답변"}</span>}
                      </div>
                      <p style={{ fontSize: 15, lineHeight: 1.7, color: "#343C52", whiteSpace: "pre-wrap" }}>{a.body}</p>
                      {open && <button className="btn line" style={{ alignSelf: "flex-start", height: 40 }} onClick={() => act("adopt", { answer_id: a.id }, "채택했어요. 고마워요!")}>이 답변 채택하기</button>}
                    </section>
                  ))}
                  {open && !ad && (post.reasking ? (
                    <section className="card col" style={{ gap: 8, background: "#FFF8F0" }}>
                      <span className="stat s-warm" style={{ alignSelf: "flex-start" }}>답변 다시 받는 중</span>
                      <p className="sub">강사님들께 다시 열렸어요. 새 답변이 달리면 알려 드려요. 위 답변도 마음이 바뀌면 채택할 수 있어요.</p>
                    </section>
                  ) : reask ? (
                    <section className="card col" style={{ gap: 12, boxShadow: "0 0 0 2px #2453D4" }}>
                      <h2 style={{ fontSize: 16 }}>답변 다시 받기</h2>
                      <p className="small">지금 답변은 채택하지 않고, 강사님들께 다시 답변을 부탁해요. 무엇이 부족했는지 알려 주면 더 맞는 답을 받을 수 있어요.</p>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {REASONS.map((w) => (
                          <button key={w} className={"chip" + (why.has(w) ? " on" : "")} aria-pressed={why.has(w)} onClick={() => { const s = new Set(why); s.has(w) ? s.delete(w) : s.add(w); setWhy(s); }}>{w}</button>
                        ))}
                      </div>
                      <label className="field"><span>덧붙일 내용 (선택)</span>
                        <textarea rows={3} maxLength={1000} value={why2} onChange={(e) => setWhy2(e.target.value)} placeholder="예) 선배들이 일부러 피하는 느낌이라 먼저 말 걸기가 어려워요" />
                      </label>
                      <div style={{ display: "flex", gap: 8 }}>
                        <button className="btn" onClick={() => act("reask", { reasons: [...why], note: why2 }, "강사님들께 다시 부탁했어요")}>다시 받기</button>
                        <button className="btn ghost" onClick={() => setReask(false)}>취소</button>
                      </div>
                    </section>
                  ) : (
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", borderTop: "1px solid #E6E9F1", paddingTop: 14 }}>
                      <p className="small" style={{ flex: "1 1 300px" }}>도움이 된 답변이 없나요? 채택하지 않고 답변을 다시 받을 수 있어요. 3일 안에 채택하지 않으면 알림을 보내고, 7일이 지나면 담당 선생님이 도움이 된 답변을 추천할 수 있어요.</p>
                      <button className="btn ghost" onClick={() => setReask(true)}>도움이 된 답변이 없어요 · 답변 다시 받기</button>
                    </div>
                  ))}
                  {post.state === "closed" && <p className="small">14일 동안 채택하지 않아 닫힌 글이에요. 같은 고민이 남았다면 새로 써 주세요.</p>}
                </>
              ) : (
                <section className="card col">
                  <span className="stat s-warm" style={{ alignSelf: "flex-start" }}>강사님 답변 기다리는 중 · {post.days + 1}일째</span>
                  <p className="sub">강사님 답변이 달리면 알림을 보내 드려요. 급하면 한 주 체크하기에서 선생님께 바로 알릴 수 있어요.</p>
                  <Link className="btn line" style={{ alignSelf: "flex-start" }} to="/checkin">선생님께 알리기</Link>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}
