// 자기소개서 작성(이직용, 출근해 시안 resume 조각을 서버 약속에 맞게 줄임).
// 항목은 일지에서 고르는 자기소개서 항목 카테고리(resume_categories)와 같다. 오른쪽에 그 항목을 고른 내 업무일지·자기개발일지가 나온다.
// AI 초안은 서버가 ai_ready 를 줄 때만 보이고, 초안은 저장되지 않으며 [본문에 넣기]를 눌러야 들어간다.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../api.js";
import { Head, Loading, mdDow, shortDate, useLoad, useToast } from "../ui.jsx";

const MAX = 1500;
const KIND = { work: "업무일지", selfdev: "자기개발일지", meeting: "회의록" };
const recText = (r) => [r.title, ...Object.values(r.content || {})].filter((x) => typeof x === "string" && x.trim()).join(" · ");

function Side({ cat, me, aiReady, onInsert }) {
  const toast = useToast();
  const [recs, err] = useLoad(() => api.get(`/s/resume/${encodeURIComponent(cat.key)}/records`), [cat.key]);
  const [pick, setPick] = useState(new Set());
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setPick(new Set()); setDraft(null); }, [cat.key]);
  const make = async () => {
    setBusy(true);
    try { setDraft((await api.post(`/s/resume/${encodeURIComponent(cat.key)}/draft`, { record_ids: [...pick] })).draft); } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const flip = (id) => { const s = new Set(pick); s.has(id) ? s.delete(id) : s.add(id); setPick(s); };
  return (
    <section className="card col" style={{ gap: 12, padding: 22 }}>
      <h2 style={{ fontSize: 17 }}>이 항목에 쓸 만한 내 기록</h2>
      <span className="small"><b style={{ color: "#2453D4" }}>{cat.label}</b></span>
      {!recs ? <Loading error={err} /> : recs.items.length ? recs.items.map((r) => (
        <div key={r.id} className="col" style={{ gap: 6, border: "1px solid #E6E9F1", borderRadius: 12, padding: "12px 14px" }}>
          <span className="small"><b style={{ color: "#1A2238" }}>{KIND[r.kind] || "기록"}</b> · {mdDow(r.entry_date)}</span>
          <span style={{ fontSize: 14, lineHeight: 1.55 }}>{recText(r)}</span>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="chip" onClick={() => onInsert(recText(r) + " ")}>원문을 본문에 넣기</button>
            {aiReady && me.ai_ok && (
              <button className={"chip" + (pick.has(r.id) ? " on" : "")} aria-pressed={pick.has(r.id)} onClick={() => flip(r.id)}>{pick.has(r.id) ? "✓ AI 재료" : "AI 재료로 고르기"}</button>
            )}
          </div>
        </div>
      )) : <p className="small" style={{ lineHeight: 1.6 }}>아직 이 항목을 고른 기록이 없어요. <Link to="/log?k=work">업무일지</Link>·<Link to="/log?k=selfdev">자기개발일지</Link>를 쓸 때 '자기소개서 항목 카테고리'에서 이 항목을 골라 두면 여기에 모여요.</p>}
      {aiReady && (me.ai_ok ? (
        <div className="col" style={{ gap: 8 }}>
          <button className="btn line" style={{ height: 40, alignSelf: "flex-start" }} disabled={busy || !recs?.items.length} onClick={make}>
            {busy ? "만드는 중…" : pick.size ? `고른 기록 ${pick.size}개로 AI 초안` : "최근 기록으로 AI 초안"}
          </button>
          <span className="small">내 기록에 있는 내용으로만 만들어요. 이름·학교·회사·연락처는 가리고 보내요.</span>
        </div>
      ) : <p className="small">AI 초안을 쓰려면 <Link to="/me">내 정보</Link>에서 AI 이용에 동의해 주세요.</p>)}
      {draft !== null && (
        <div style={{ background: "#FFF8F0", border: "1px solid #F2C9A5", borderRadius: 12, padding: "12px 14px", display: "flex", flexDirection: "column", gap: 8 }}>
          <span className="small" style={{ fontWeight: 700, color: "#A3470C" }}>AI 초안 · 아직 본문에 들어가지 않았어요</span>
          <p style={{ fontSize: 14, lineHeight: 1.7, whiteSpace: "pre-wrap" }}>{draft}</p>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn" style={{ height: 38 }} onClick={() => { onInsert(draft); setDraft(null); toast("초안을 넣었어요. 꼭 내 말로 고쳐 써 주세요"); }}>본문에 넣기</button>
            <button className="btn ghost" style={{ height: 38 }} onClick={() => setDraft(null)}>지우기</button>
          </div>
        </div>
      )}
    </section>
  );
}

export default function CoverLetter({ me }) {
  const toast = useToast();
  const [d, err, reload] = useLoad(() => api.get("/s/resume"));
  const [text, setText] = useState({});           // 고치는 중인 글 {key: body}
  const [cur, setCur] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!d) return;
    setText(Object.fromEntries(d.categories.map((c) => [c.key, c.body || ""])));
    setCur((k) => k || d.categories[0]?.key || null);
  }, [d]);
  if (!d) return <Loading error={err} />;
  const cats = d.categories;
  // 문항(questions)은 서버가 항목 키(category)에 이어 내려준다. 대표 확인 전 '초안'이면 그렇게 표시한다.
  const qsBy = {};
  for (const q of d.questions || []) if (q?.category && q?.text) (qsBy[q.category] ||= []).push(q);
  const draftQs = (d.questions || []).length > 0 && (d.questions_status || "초안") === "초안";
  const dirty = cats.filter((c) => (text[c.key] ?? "") !== (c.body || ""));
  const over = cats.filter((c) => (text[c.key] || "").length > MAX);
  const save = async () => {
    if (over.length) return toast(`${MAX}자를 넘은 항목이 있어요. 줄인 뒤 저장해 주세요.`);
    setBusy(true);
    try {
      for (const c of dirty) await api.put(`/s/resume/${encodeURIComponent(c.key)}`, { body: text[c.key] || "" });
      toast("저장했어요");
      reload();
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const copyAll = () => {
    const t = cats.map((c, i) => (text[c.key] ? `${i + 1}. ${c.label}\n${text[c.key]}` : "")).filter(Boolean).join("\n\n");
    if (!t) return toast("아직 쓴 항목이 없어요.");
    (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(() => toast("쓴 항목을 복사했어요"), () => toast("복사할 수 없는 환경이에요"));
  };
  const exportDoc = () => {
    if (dirty.length) return toast("저장하지 않은 글이 있어요. 먼저 저장해 주세요.");
    download("/s/resume/export", {}, "출근해_자기소개서.docx").catch((x) => toast(x.message));
  };
  const insert = (s) => { if (cur) setText((t) => ({ ...t, [cur]: (t[cur] || "") + s })); };
  const curCat = cats.find((c) => c.key === cur);

  return (
    <>
      <Head title="자기소개서 작성 (이직용)" sub="항목을 모두 채울 필요는 없어요. 칸을 누르면 오른쪽에 그 항목에 쓸 만한 내 업무일지·자기개발일지가 나와요." />
      {draftQs && <p className="small" style={{ lineHeight: 1.6 }}>항목 아래 문항은 아직 초안이에요. 문구와 순서가 바뀔 수 있어요.</p>}
      <div className="row">
        <section className="card wide" style={{ gap: 0 }}>
          {cats.map((c, i) => {
            const n = (text[c.key] || "").length;
            return (
              <div key={c.key} className="col" style={{ gap: 8, padding: "18px 0", borderTop: i ? "1px solid #EEF0F5" : "none" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <span style={{ width: 24, height: 24, borderRadius: 12, background: "#EEF0F5", fontSize: 12, fontWeight: 700, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>{i + 1}</span>
                  <span style={{ fontSize: 15, fontWeight: 700, flex: 1 }}>{c.label}</span>
                  {c.record_count > 0 && <span className="stat s-blue">기록 {c.record_count}편</span>}
                  <span className="small" style={n > MAX ? { color: "#C2410C", fontWeight: 700 } : undefined}>{n} / {MAX}자</span>
                </div>
                {qsBy[c.key]?.map((q) => (
                  <span key={q.no ?? q.text} className="small" style={{ lineHeight: 1.55 }}>
                    {q.no ? `문항 ${q.no}. ` : ""}{q.text}{draftQs && <span className="stat s-warm" style={{ marginLeft: 6 }}>초안</span>}
                  </span>
                ))}
                <label className="field"><span className="sr">{i + 1}번 {c.label}</span>
                  <textarea rows={4} value={text[c.key] || ""} onFocus={() => setCur(c.key)} onChange={(e) => setText({ ...text, [c.key]: e.target.value })}
                    style={cur === c.key ? { borderColor: "#2453D4", boxShadow: "0 0 0 1px #2453D4" } : undefined}
                    placeholder={c.short ? `${c.short} — 겪은 일과 그때 한 행동을 구체적으로 적으세요` : "겪은 일과 그때 한 행동을 구체적으로 적으세요"} />
                </label>
                {c.updated_at && <span className="small">마지막 저장 {shortDate(c.updated_at)}</span>}
              </div>
            );
          })}
          <div className="col" style={{ gap: 12, paddingTop: 18, borderTop: "1px solid #EEF0F5" }}>
            <h2 style={{ fontSize: 16 }}>저장하고 내보내기</h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <button className="btn" disabled={busy || !dirty.length} onClick={save}>{busy ? "저장하는 중…" : dirty.length ? `저장 (${dirty.length}개 항목)` : "저장됨"}</button>
              <button className="btn ghost" onClick={copyAll}>전체 복사</button>
              <button className="btn ghost" onClick={exportDoc}>Word로 받기</button>
            </div>
            <p className="small">글은 나만 봐요. Word로 받기는 저장한 글만 들어가요.</p>
          </div>
        </section>
        <aside className="side" style={{ flex: "1 1 320px", position: "sticky", top: 76 }}>
          {curCat && <Side cat={curCat} me={me} aiReady={!!d.ai_ready} onInsert={insert} />}
        </aside>
      </div>
    </>
  );
}
