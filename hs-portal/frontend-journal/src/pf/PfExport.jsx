// PDF 내보내기. 활동·기간·카테고리를 고르고, 미리보기 후 저장하거나 인쇄한다.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBox, Loading, PfImg, PfNav, Section } from "./components";
import { fmtPeriod, fmtSize, pf } from "./pfApi";

async function allActivities() {
  const out = [];
  for (let page = 1; page <= 20; page += 1) {
    const r = await pf.list({ page, size: 50, sort: "start", order: "asc" });
    out.push(...r.items);
    if (out.length >= r.total || r.items.length === 0) break;
  }
  return out;
}

export default function PfExport() {
  const [acts, setActs] = useState(null);
  const [meta, setMeta] = useState(null);
  const [sel, setSel] = useState(new Set());
  const [opt, setOpt] = useState({ title: "", closing: "", orientation: "portrait", order: "start_asc",
    include_photos: true, include_details: true, include_profile: true, include_gallery: true,
    include_school: false, include_contact: false, page_numbers: true, show_date: true,
    photos_per_activity: 4, published_only: false, date_from: "", date_to: "", cover_media_id: "" });
  const [cats, setCats] = useState([]);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [preview, setPreview] = useState(null);
  const [hist, setHist] = useState([]);
  const frame = useRef();

  useEffect(() => {
    Promise.all([allActivities(), pf.meta(), pf.exports()])
      .then(([a, m, h]) => { setActs(a); setMeta(m); setHist(h); setSel(new Set(a.map((x) => x.id))); })
      .catch((e) => setErr(e.message));
  }, []);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);

  if (err && !acts) return <div className="wrap page"><PfNav /><ErrorBox error={err} /></div>;
  if (!acts) return <Loading />;
  if (acts.length === 0) return (
    <div className="wrap page pfh"><PfNav /><div className="empty"><p>PDF로 만들 활동이 아직 없어요.</p>
      <Link to="/pf/new" className="btn btn-primary">활동 기록하기</Link></div></div>
  );

  const set = (k, v) => setOpt((o) => ({ ...o, [k]: v }));
  const toggle = (id) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const visible = acts.filter((a) => (!cats.length || cats.includes(a.category))
    && (!opt.date_from || (a.end_date || a.start_date || "9999") >= opt.date_from)
    && (!opt.date_to || (a.start_date || "0000") <= opt.date_to)
    && (!opt.published_only || a.status === "published"));
  const chosen = visible.filter((a) => sel.has(a.id));
  const covers = acts.filter((a) => a.cover).map((a) => a.cover);

  const build = async (inline) => {
    setErr(""); setBusy(inline ? "preview" : "download");
    try {
      const body = { ...opt, activity_ids: chosen.map((a) => a.id), categories: cats, inline,
        cover_media_id: opt.cover_media_id || null, date_from: opt.date_from || null, date_to: opt.date_to || null,
        photos_per_activity: Number(opt.photos_per_activity) };
      const r = await pf.exportPdf(body);
      const url = URL.createObjectURL(r.blob);
      if (inline) setPreview({ url, pages: r.pages, size: r.blob.size, name: r.name });
      else {
        const el = document.createElement("a"); el.href = url; el.download = r.name || "portfolio.pdf"; document.body.appendChild(el); el.click(); el.remove();
        setTimeout(() => URL.revokeObjectURL(url), 3000);
      }
      pf.exports().then(setHist).catch(() => {});
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  return (
    <div className="wrap page pfh">
      <PfNav />
      <h1 style={{ marginTop: 0 }}>PDF로 내보내기</h1>
      <p className="pfh-lead">제출용·면접용 포트폴리오를 PDF로 만들어요. 나만 보기 활동도 PDF에는 넣을 수 있어요(파일은 내 기기에만 저장돼요).</p>
      {err && <ErrorBox error={err} />}

      <Section step="1" title={`넣을 활동 (${chosen.length}개 선택)`}>
        <div className="pfh-filters">
          <input className="input" type="date" aria-label="시작" value={opt.date_from} onChange={(e) => set("date_from", e.target.value)} />
          <input className="input" type="date" aria-label="끝" value={opt.date_to} onChange={(e) => set("date_to", e.target.value)} />
          <label className="pfh-check"><input type="checkbox" checked={opt.published_only} onChange={(e) => set("published_only", e.target.checked)} /> 완성된 것만</label>
        </div>
        <div className="pfh-chips" style={{ marginBottom: 8 }}>
          {meta.categories.filter((c) => acts.some((a) => a.category === c.key)).map((c) => (
            <label key={c.key} className="pfh-chip pfh-check"><input type="checkbox" checked={cats.includes(c.key)}
              onChange={() => setCats(cats.includes(c.key) ? cats.filter((x) => x !== c.key) : [...cats, c.key])} />{c.label}</label>))}
        </div>
        <div className="row" style={{ marginBottom: 6 }}>
          <button type="button" className="btn btn-sm" onClick={() => setSel(new Set([...sel, ...visible.map((a) => a.id)]))}>모두 선택</button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSel(new Set())}>모두 해제</button>
        </div>
        <ul className="pfh-journals">{visible.map((a) => (
          <li key={a.id}><label className="pfh-check" style={{ flex: 1, minWidth: 0 }}>
            <input type="checkbox" checked={sel.has(a.id)} onChange={() => toggle(a.id)} />
            <span className="pfh-ellipsis">{a.title}</span></label>
            <span className="meta">{a.category_label} · {fmtPeriod(a)}{a.image_count ? ` · 사진 ${a.image_count}` : ""}</span></li>))}
        </ul>
      </Section>

      <Section step="2" title="구성" defaultOpen={false} hint="기본값 그대로 써도 깔끔하게 나와요.">
        <div className="pfh-2col">
          <label className="field"><span className="label">표지 제목</span>
            <input className="input" value={opt.title} maxLength={80} placeholder="포트폴리오" onChange={(e) => set("title", e.target.value)} /></label>
          <label className="field"><span className="label">순서</span>
            <select className="select" value={opt.order} onChange={(e) => set("order", e.target.value)}>
              <option value="start_asc">오래된 활동부터</option><option value="start_desc">최근 활동부터</option></select></label>
          <label className="field"><span className="label">용지 방향</span>
            <select className="select" value={opt.orientation} onChange={(e) => set("orientation", e.target.value)}>
              <option value="portrait">세로 (A4)</option><option value="landscape">가로 (A4)</option></select></label>
          <label className="field"><span className="label">활동당 사진 수</span>
            <select className="select" value={opt.photos_per_activity} onChange={(e) => set("photos_per_activity", e.target.value)}>
              {[0, 1, 2, 4, 6, 8].map((n) => <option key={n} value={n}>{n === 0 ? "사진 없음" : `${n}장까지`}</option>)}</select></label>
        </div>
        {[["include_profile", "자기소개·역량"], ["include_details", "활동 상세 내용"], ["include_photos", "활동 사진"],
          ["include_gallery", "남은 사진 모아보기"], ["include_school", "학교 이름"], ["include_contact", "연락처"],
          ["page_numbers", "쪽 번호"], ["show_date", "만든 날짜"]].map(([k, l]) => (
          <label key={k} className="pfh-check"><input type="checkbox" checked={!!opt[k]} onChange={(e) => set(k, e.target.checked)} /> {l}</label>))}
        <label className="field" style={{ marginTop: 8 }}><span className="label">마무리 글 (선택)</span>
          <textarea className="textarea" rows={3} value={opt.closing} onChange={(e) => set("closing", e.target.value)} /></label>
        {covers.length > 0 && (<>
          <span className="label">표지 사진</span>
          <div className="pfh-chips">
            <button type="button" className={`btn btn-sm ${!opt.cover_media_id ? "btn-primary" : ""}`} onClick={() => set("cover_media_id", "")}>없음</button>
            {covers.slice(0, 12).map((c) => (
              <button key={c.id} type="button" onClick={() => set("cover_media_id", c.id)} aria-label="이 사진을 표지로"
                style={{ width: 64, height: 64, padding: 0, borderRadius: 8, overflow: "hidden", cursor: "pointer",
                  border: opt.cover_media_id === c.id ? "3px solid var(--color-primary)" : "1px solid var(--line)" }}>
                <PfImg src={c.thumbnail_url} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} /></button>))}
          </div></>)}
      </Section>

      <div className="pfh-actions" style={{ margin: "16px 0" }}>
        <button type="button" className="btn" disabled={!chosen.length || !!busy} onClick={() => build(true)}>{busy === "preview" ? "만드는 중…" : "미리보기"}</button>
        <button type="button" className="btn btn-primary" disabled={!chosen.length || !!busy} onClick={() => build(false)}>{busy === "download" ? "만드는 중…" : "PDF 저장"}</button>
        {!chosen.length && <span className="meta">활동을 하나 이상 골라 주세요.</span>}
      </div>

      {preview && (
        <div className="panel">
          <div className="row"><b>미리보기</b><span className="meta">{preview.pages}쪽 · {fmtSize(preview.size)}</span><div className="spacer" />
            <a className="btn btn-sm" href={preview.url} download={preview.name || "portfolio.pdf"}>저장</a>
            <button type="button" className="btn btn-sm" onClick={() => { try { frame.current.contentWindow.print(); } catch { window.open(preview.url); } }}>인쇄</button>
            <a className="btn btn-sm btn-ghost" href={preview.url} target="_blank" rel="noopener noreferrer">새 창</a></div>
          <iframe ref={frame} title="PDF 미리보기" src={preview.url} style={{ width: "100%", height: "75vh", border: "1px solid var(--line)", borderRadius: 8, marginTop: 8 }} />
          <p className="meta">휴대폰에서 미리보기가 안 보이면 ‘새 창’이나 ‘저장’을 눌러 주세요.</p>
        </div>)}

      {hist.length > 0 && (
        <details style={{ marginTop: 24 }}><summary className="meta">최근 내보내기 기록</summary>
          <ul className="meta">{hist.map((h) => (
            <li key={h.id}>{new Date(h.created_at + "Z").toLocaleString("ko-KR")} · {h.status === "failed" ? "실패" : `활동 ${h.activity_count}개 · ${h.page_count}쪽 · ${fmtSize(h.size)}`}</li>))}</ul>
        </details>)}
    </div>
  );
}
