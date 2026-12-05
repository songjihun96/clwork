import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, download } from "../api.js";
import { Head, Loading, mdDow, useLoad, useToast } from "../ui.jsx";

const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const draftKey = (k) => "chulgeun_draft_" + k;
const SPARK = (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z" /><path d="M19 15l.8 2.2 2.2.8-2.2.8L19 21l-.8-2.2-2.2-.8 2.2-.8z" />
  </svg>
);

// 자기소개서 항목 카테고리는 업무일지·자기개발일지에만(회의록 제외). 문구는 기록해 ResumeCategoryPicker 와 같게.
const RESUME_KINDS = new Set(["work", "selfdev"]);
function ResumeCategoryPicker({ categories, selected, onToggle }) {
  if (!categories.length) return null;
  return (
    <section className="resume-cats col" aria-labelledby="resume-cats-title">
      <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
        <span id="resume-cats-title" className="resume-cats-title">자기소개서 항목 카테고리 선택</span>
        <span className="small">{selected.size ? `${selected.size}개 선택` : "선택 안 함"}</span>
      </div>
      <p className="small resume-cats-desc">
        나중에 자기소개서를 작성할 때 오늘 작성한 내용이 어느 항목에서 사용되면 좋을지
        선택하여 저장합니다. 여러 개를 고를 수 있습니다.
      </p>
      <div className="resume-cats-list">
        {categories.map((c, i) => (
          <label key={c.key} className={"resume-cat" + (selected.has(c.key) ? " on" : "")}>
            <input type="checkbox" checked={selected.has(c.key)} onChange={() => onToggle(c.key)} />
            <span className="resume-cat-no">{i + 1}</span>
            <span>{c.label}</span>
          </label>
        ))}
      </div>
    </section>
  );
}

// 탭마다 '내가 쓴 기록 모아 보기'(2026-12-05 강승구 요청): 날짜순 목록, 누르면 다시 보기·고치기, Word 내려받기와 연결.
function MyList({ K, kind, meta, items, err, onOpen, onWrite, onDownload }) {
  const [asc, setAsc] = useState(false);
  if (!items) return <Loading error={err} />;
  const rows = [...items].sort((a, b) => (asc ? 1 : -1) * (a.entry_date.localeCompare(b.entry_date) || a.id - b.id));
  const tag = Object.fromEntries(meta.ncs.map((t) => [t.key, t.hashtag]));
  const months = [];
  rows.forEach((r) => {
    const m = r.entry_date.slice(0, 7);
    if (!months.length || months[months.length - 1].m !== m) months.push({ m, rows: [] });
    months[months.length - 1].rows.push(r);
  });
  return (
    <section className="card col" style={{ gap: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <h2>내가 쓴 {K.label} {items.length}편</h2>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button className={"chip" + (!asc ? " on" : "")} aria-pressed={!asc} onClick={() => setAsc(false)}>최근 날짜부터</button>
          <button className={"chip" + (asc ? " on" : "")} aria-pressed={asc} onClick={() => setAsc(true)}>처음 날짜부터</button>
        </div>
      </div>
      {items.length ? months.map((g) => (
        <div key={g.m} className="col" style={{ gap: 0 }}>
          <span className="mylist-month">{Number(g.m.slice(0, 4))}년 {Number(g.m.slice(5, 7))}월 · {g.rows.length}편</span>
          {g.rows.map((r) => {
            const k2 = K.fields[1]?.key;
            return (
              <button key={r.id} className="mylist-item" onClick={() => onOpen(r)}>
                <span className="small">{mdDow(r.entry_date)}</span>
                <b>{r.title || "(내용 없음)"}</b>
                {k2 && r.content[k2] && <span className="mylist-sub">{K.fields[1].label}: {r.content[k2]}</span>}
                {r.ncs.length > 0 && <span className="small" style={{ color: "#2453D4" }}>{r.ncs.map((t) => tag[t]).filter(Boolean).join(" ")}</span>}
              </button>
            );
          })}
        </div>
      )) : (
        <div className="col" style={{ gap: 10 }}>
          <p className="sub">아직 쓴 {K.label}가 없어요.</p>
          <button className="btn line" style={{ alignSelf: "flex-start" }} onClick={onWrite}>첫 {K.label} 쓰기</button>
        </div>
      )}
      {items.length > 0 && (
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", borderTop: "1px solid #EEF0F5", paddingTop: 14 }}>
          <button className="btn line" onClick={onDownload}>{K.label} 전체 Word로 내려받기</button>
          <span className="small">기간을 골라 받으려면 오른쪽 'Word로 내려받기'를 써요.</span>
        </div>
      )}
    </section>
  );
}

export default function Log() {
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const [meta] = useLoad(() => api.get("/s/records/meta"));
  const [list, listErr, reloadList] = useLoad(() => api.get("/s/records", { limit: 8 }));
  const kind = sp.get("k") || "work";
  const view = sp.get("v") === "list" ? "list" : "write";
  const [mine, mineErr, reloadMine] = useLoad(() => api.get("/s/records", { kind, limit: 200 }), [kind]);
  const [editId, setEditId] = useState(null);
  const [date, setDate] = useState(todayIso());
  const [content, setContent] = useState({});
  const [tags, setTags] = useState(new Set());
  const [cats, setCats] = useState(new Set());
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [dl, setDl] = useState({ kind: "", period: "month", start: "", end: "" });

  // 쓰던 내용(새 기록)은 이 기기에 자동 저장
  useEffect(() => {
    if (editId) return;
    try {
      const raw = JSON.parse(localStorage.getItem(draftKey(kind)) || "null");
      setContent(raw?.content || {});
      setTags(new Set(raw?.tags || []));
      // 예전 임시 글에는 resume_categories 가 없을 수 있음
      setCats(new Set(Array.isArray(raw?.resume_categories) ? raw.resume_categories : []));
    } catch { setContent({}); setTags(new Set()); setCats(new Set()); }
    setDate(todayIso());
    setNote("");
  }, [kind, editId]);
  useEffect(() => {
    if (editId) return;
    const has = Object.values(content).some((v) => v && v.trim()) || tags.size || cats.size;
    if (has) localStorage.setItem(draftKey(kind), JSON.stringify({ content, tags: [...tags], resume_categories: [...cats] }));
  }, [content, tags, cats, kind, editId]);

  const K = useMemo(() => meta?.kinds.find((x) => x.key === kind), [meta, kind]);
  if (!meta || !K) return <Loading error={listErr} />;

  const switchKind = (k) => { setEditId(null); setSp(view === "list" ? { k, v: "list" } : { k }); };
  const setView = (v) => { if (v === view) return; setEditId(null); setSp(v === "list" ? { k: kind, v: "list" } : { k: kind }); };
  const toggleTag = (t) => { const s = new Set(tags); s.has(t) ? s.delete(t) : s.add(t); setTags(s); };
  const toggleCat = (c) => { const s = new Set(cats); s.has(c) ? s.delete(c) : s.add(c); setCats(s); };
  const resumeCats = meta.resume_categories || [];
  const showCats = RESUME_KINDS.has(kind);
  const auto = async () => {
    try {
      const r = await api.post("/s/records/suggest-ncs", { content });
      if (!r.keys.length) { setNote("쓴 내용이 짧아 고르기 어려워요. 조금 더 적거나 직접 골라 주세요."); return; }
      setTags(new Set(r.keys));
      setNote("출근해가 쓴 내용을 읽고 " + r.labels.map((t) => "#" + t).join(" ") + "을 골랐어요. 눌러서 바꿀 수 있어요.");
    } catch (x) { toast(x.message); }
  };
  const save = async () => {
    setBusy(true);
    try {
      // 정해진 순서로 보냄. 회의록은 항상 빈 목록.
      const resume_categories = showCats ? resumeCats.map((c) => c.key).filter((k) => cats.has(k)) : [];
      const body = { kind, entry_date: date, content, ncs: [...tags], resume_categories };
      if (editId) await api.put(`/s/records/${editId}`, body);
      else { await api.post("/s/records", body); localStorage.removeItem(draftKey(kind)); }
      toast(`${K.label}를 저장했어요`);
      setEditId(null);
      setContent({}); setTags(new Set()); setCats(new Set()); setNote("");
      reloadList(); reloadMine();
    } catch (x) { toast(x.message); } finally { setBusy(false); }
  };
  const openRecord = (r) => {
    setSp({ k: r.kind });   // 쓰기 화면에서 다시 보기·고치기
    setEditId(r.id);
    setDate(r.entry_date);
    setContent(r.content);
    setTags(new Set(r.ncs));
    setCats(new Set(Array.isArray(r.resume_categories) ? r.resume_categories : []));
    setNote("");
    window.scrollTo(0, 0);
  };
  const remove = async () => {
    if (!window.confirm("이 기록을 지울까요? 지우면 되돌릴 수 없어요.")) return;
    try { await api.del(`/s/records/${editId}`); toast("지웠어요"); setEditId(null); reloadList(); reloadMine(); } catch (x) { toast(x.message); }
  };
  const doDownload = async () => {
    try { await download("/s/records/export", dl, "출근해_기록.docx"); } catch (x) { toast(x.message); }
  };
  const kindDownload = async () => {
    try { await download("/s/records/export", { kind, period: "all" }, `출근해_${K.label}.docx`); } catch (x) { toast(x.message); }
  };
  const count = list?.counts?.[kind];

  return (
    <>
      <Head title="기록 쓰기" sub="쓴 기록은 내 것이에요. 언제든 Word로 내려받을 수 있어요." />
      <div className="row">
        <div className="wide">
          <div className="tabs" role="tablist">
            {meta.kinds.map((l) => (
              <button key={l.key} className={"tab" + (kind === l.key ? " on" : "")} role="tab" aria-selected={kind === l.key} onClick={() => switchKind(l.key)}>{l.label}</button>
            ))}
          </div>
          <div className="seg" role="group" aria-label={K.label + " 보기"}>
            <button className={view === "write" ? "on" : ""} aria-pressed={view === "write"} onClick={() => setView("write")}>{editId ? "다시 보기·고치기" : "새로 쓰기"}</button>
            <button className={view === "list" ? "on" : ""} aria-pressed={view === "list"} onClick={() => setView("list")}>내가 쓴 {K.label}{count != null ? ` ${count}` : ""}</button>
          </div>
          {view === "list" ? (
            <MyList K={K} kind={kind} meta={meta} items={mine?.items} err={mineErr} onOpen={openRecord} onWrite={() => setView("write")} onDownload={kindDownload} />
          ) : (
          <section className="card col" style={{ gap: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
              <h2>{K.label} · {mdDow(date)}{editId ? " 고치기" : ""}</h2>
              <span className="small">{editId ? "저장해야 바뀌어요" : "자동 저장 켜짐"}</span>
            </div>
            <label className="field" style={{ maxWidth: 220 }}><span>날짜</span>
              <input type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
            </label>
            {K.fields.map((f) => (
              <label className="field" key={f.key}><span>{f.label}</span>
                {f.rows > 1
                  ? <textarea rows={f.rows} placeholder={"예) " + f.example} value={content[f.key] || ""} onChange={(e) => setContent({ ...content, [f.key]: e.target.value })} />
                  : <input type="text" placeholder={"예) " + f.example} value={content[f.key] || ""} onChange={(e) => setContent({ ...content, [f.key]: e.target.value })} />}
              </label>
            ))}
            <div className="col" style={{ gap: 8 }}>
              <span style={{ fontSize: 14, fontWeight: 700 }}>#NCS 직업기초능력 태그</span>
              <p className="small" style={{ lineHeight: 1.6 }}>오늘 기록에 맞는 능력을 직접 골라 주세요. 고르기 애매하면 <b style={{ color: "#1A2238" }}>출근해에게 맡기기</b>를 누르세요. 쓴 내용을 읽고 맞는 능력을 대신 골라 드려요. 골라 준 태그도 눌러서 바꿀 수 있어요.</p>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {meta.ncs.map((t) => (
                  <button key={t.key} className={"chip" + (tags.has(t.key) ? " on" : "")} aria-pressed={tags.has(t.key)} title={t.desc} onClick={() => toggleTag(t.key)}>{t.hashtag}</button>
                ))}
              </div>
              <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                <button className="btn line" style={{ height: 40, fontSize: 14 }} onClick={auto}>{SPARK}출근해에게 맡기기</button>
                <span className="small" role="status">{note}</span>
              </div>
            </div>
            {showCats && <ResumeCategoryPicker categories={resumeCats} selected={cats} onToggle={toggleCat} />}
            <div className="warm">회사 기밀(도면, 고객사 이름, 단가 등)은 쓰지 마세요. 내려받아 다른 회사에 낼 수 있는 내용만 적어요.</div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button className="btn" disabled={busy} onClick={save}>{busy ? "저장하는 중…" : "저장하기"}</button>
              {editId && <button className="btn ghost" onClick={() => setEditId(null)}>새로 쓰기</button>}
              {editId && <button className="btn ghost" onClick={remove}>지우기</button>}
              {editId && <button className="btn ghost" onClick={() => setView("list")}>목록으로</button>}
            </div>
          </section>
          )}
        </div>
        <aside className="side">
          <section className="card col"><h2>최근 기록</h2>
            {list?.items.length ? list.items.map((r) => (
              <button key={r.id} onClick={() => openRecord(r)} style={{ display: "flex", flexDirection: "column", gap: 2, padding: "10px 0", border: "none", borderBottom: "1px solid #EEF0F5", background: "none", textAlign: "left" }}>
                <span className="small">{mdDow(r.entry_date)} · {r.kind_label}</span>
                <span style={{ fontSize: 15 }}>{r.title || "(제목 없음)"}</span>
              </button>
            )) : <p className="small">아직 쓴 기록이 없어요.</p>}
            {list && <span className="small">지금까지 업무일지 {list.counts.work} · 회의록 {list.counts.meeting} · 자기개발일지 {list.counts.selfdev}</span>}
          </section>
          <section className="card col"><h2>Word로 내려받기</h2>
            <label className="field"><span>종류</span>
              <select value={dl.kind} onChange={(e) => setDl({ ...dl, kind: e.target.value })}>
                <option value="">전체</option>
                {meta.kinds.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
              </select>
            </label>
            <label className="field"><span>기간</span>
              <select value={dl.period} onChange={(e) => setDl({ ...dl, period: e.target.value })}>
                <option value="month">이번 달</option><option value="3months">최근 3개월</option>
                <option value="all">현장실습 전체</option><option value="custom">직접 고르기</option>
              </select>
            </label>
            {dl.period === "custom" && (
              <div style={{ display: "flex", gap: 8 }}>
                <label className="field" style={{ flex: 1 }}><span>시작</span><input type="date" value={dl.start} onChange={(e) => setDl({ ...dl, start: e.target.value })} /></label>
                <label className="field" style={{ flex: 1 }}><span>끝</span><input type="date" value={dl.end} onChange={(e) => setDl({ ...dl, end: e.target.value })} /></label>
              </div>
            )}
            <button className="btn line" onClick={doDownload}>Word 내려받기</button>
            <span className="small">학교 이용 기간 안에는 언제든 내려받을 수 있어요.</span>
          </section>
        </aside>
      </div>
    </>
  );
}
