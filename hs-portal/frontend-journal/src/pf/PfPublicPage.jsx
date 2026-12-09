// 로그인 없이 보는 공개 포트폴리오(/p/:publicId)와 공유 링크(/pf-share/:token).
// 무엇이 보일지는 전부 서버가 정한다. 여기서는 받은 것만 그린다.
import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { Gallery, PfImg } from "./components";
import { fmtPeriod, pf } from "./pfApi";

const REASONS = { privacy: "개인정보 노출", inappropriate: "부적절한 사진·내용", copyright: "저작권 침해", false: "허위 내용", other: "기타" };

function useMeta(title, noindex) {
  useEffect(() => {
    const prev = document.title;
    if (title) document.title = title;
    let tag = document.querySelector('meta[name="robots"]');
    const created = !tag;
    if (!tag) { tag = document.createElement("meta"); tag.name = "robots"; document.head.appendChild(tag); }
    const prevContent = tag.content;
    tag.content = noindex ? "noindex, nofollow" : "index, follow";
    return () => { document.title = prev; if (created) tag.remove(); else tag.content = prevContent; };
  }, [title, noindex]);
}

export default function PfPublicPage({ shared = false }) {
  const { publicId, token } = useParams();
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(null);
  const [cat, setCat] = useState("");
  const [report, setReport] = useState(null);

  useEffect(() => {
    setD(null); setErr("");
    (shared ? pf.sharedPage(token) : pf.publicPage(publicId)).then(setD).catch((e) => setErr(e.message));
  }, [publicId, token, shared]);

  const name = d?.profile?.display_name || "포트폴리오";
  useMeta(d ? `${name} — 포트폴리오` : "포트폴리오", shared || !d?.indexable);

  const acts = useMemo(() => (d?.activities || []).filter((a) => !cat || a.category === cat), [d, cat]);
  const usedCats = useMemo(() => {
    const s = new Set((d?.activities || []).map((a) => a.category));
    return (d?.categories || []).filter((c) => s.has(c.key));
  }, [d]);

  if (err) return (
    <div className="pfh-public"><div className="empty" style={{ padding: 48 }}>
      <h1 style={{ fontSize: 22 }}>볼 수 없는 페이지예요</h1><p className="meta">{err}</p></div></div>
  );
  if (!d) return <div className="pfh-public"><p role="status">불러오는 중…</p></div>;

  const p = d.profile;
  if (d.scope === "activity") {
    return (
      <div className="pfh-public">
        <p className="meta">{p.display_name || "학생"}님이 공유한 활동{d.expires_at ? ` · ${String(d.expires_at).slice(0, 10)}까지 볼 수 있어요` : ""}</p>
        <ActivityBody a={d.activity} />
        <ReportBar onReport={() => setReport({ target_type: "activity", target_id: d.activity.id })} />
        {report && <ReportModal target={report} onClose={() => setReport(null)} />}
      </div>
    );
  }

  return (
    <div className="pfh-public">
      <header className="pfh-hero">
        <div className="pfh-avatar">{p.avatar_url ? <PfImg authed={false} src={p.avatar_url} alt="" /> : (p.display_name || "?").slice(0, 1)}</div>
        <div style={{ flex: 1, minWidth: 220 }}>
          <h1>{p.display_name || "포트폴리오"}</h1>
          {p.headline && <p className="pfh-headline">{p.headline}</p>}
          {(p.school_name || p.contact_email || p.contact_phone) && (
            <p className="meta">{[p.school_name, p.department, p.contact_email, p.contact_phone].filter(Boolean).join(" · ")}</p>)}
          {p.skills.length > 0 && <div className="pfh-chips" style={{ marginTop: 8 }}>{p.skills.map((s) => <span key={s} className="pfh-chip">{s}</span>)}</div>}
          {p.links.length > 0 && <div className="pfh-actions" style={{ marginTop: 10 }}>{p.links.map((l) => (
            <a key={l.url} className="btn btn-sm" href={l.url} target="_blank" rel="noopener noreferrer nofollow">{l.label}</a>))}</div>}
        </div>
      </header>
      {shared && d.expires_at && <p className="notice">이 링크는 {String(d.expires_at).slice(0, 10)}까지 볼 수 있어요.</p>}
      {p.bio && <section className="pfh-pub-section"><h2>소개</h2><p style={{ whiteSpace: "pre-wrap", lineHeight: 1.8 }}>{p.bio}</p></section>}

      {d.featured.length > 0 && (
        <section className="pfh-pub-section"><h2>대표 활동</h2>
          {d.featured.map((a) => (
            <article key={a.id} className="pfh-feature">
              <div className="pfh-feature-img">{a.cover ? <PfImg authed={false} src={a.cover.url} alt={a.cover.alt_text || a.title} /> : null}</div>
              <div className="pfh-feature-body">
                <span className="badge">{a.category_label}</span>
                <h3 style={{ margin: "8px 0 4px", fontSize: 20 }}>{a.title}</h3>
                <p className="meta">{fmtPeriod(a)}</p>
                {a.summary && <p style={{ lineHeight: 1.7 }}>{a.summary}</p>}
                <button type="button" className="btn btn-sm" onClick={() => setOpen(d.activities.find((x) => x.id === a.id) || a)}>자세히 보기</button>
              </div>
            </article>))}
        </section>)}

      <section className="pfh-pub-section"><h2>활동 {d.activities.length}개</h2>
        {usedCats.length > 1 && (
          <div className="pfh-subtabs" role="tablist" aria-label="카테고리">
            <button type="button" role="tab" aria-selected={!cat} onClick={() => setCat("")}>전체</button>
            {usedCats.map((c) => <button key={c.key} type="button" role="tab" aria-selected={cat === c.key} onClick={() => setCat(c.key)}>{c.label}</button>)}
          </div>)}
        {acts.length === 0 ? <p className="meta">공개된 활동이 없어요.</p> : (
          <div className="pfh-grid">{acts.map((a) => (
            <button key={a.id} type="button" className="pfh-card" style={{ textAlign: "left", font: "inherit", cursor: "pointer", padding: 0 }} onClick={() => setOpen(a)}>
              <div className="pfh-card-cover">{a.cover ? <PfImg authed={false} src={a.cover.thumbnail_url} alt={a.cover.alt_text || ""} />
                : <div className="pfh-card-empty">{a.category_label.slice(0, 2)}</div>}</div>
              <div className="pfh-card-body"><span className="badge">{a.category_label}</span>
                <b className="pfh-card-title">{a.title}</b><span className="meta">{fmtPeriod(a)}</span>
                {a.summary && <p className="pfh-card-sum">{a.summary}</p>}</div>
            </button>))}</div>)}
      </section>

      {d.timeline && d.timeline.total > 0 && (
        <section className="pfh-pub-section"><h2>타임라인</h2>
          <div className="pfh-tl">{d.timeline.groups.map((g) => (
            <div key={g.key} className="pfh-tl-group"><h2>{g.label}</h2>
              {g.items.map((it) => (
                <button key={it.id} type="button" className="pfh-tl-item" style={{ width: "100%", font: "inherit", textAlign: "left", cursor: "pointer" }}
                  onClick={() => setOpen(d.activities.find((x) => x.id === it.id))}>
                  <div style={{ minWidth: 0 }}><span className="meta">{fmtPeriod(it)} · {it.category_label}</span><br /><b>{it.title}</b></div>
                </button>))}
            </div>))}</div>
        </section>)}

      {d.gallery && d.gallery.length > 0 && (
        <section className="pfh-pub-section"><h2>사진</h2><Gallery images={d.gallery} authed={false} max={12} /></section>)}

      {d.achievements.length > 0 && (
        <section className="pfh-pub-section"><h2>성과</h2>
          <ul style={{ lineHeight: 1.8 }}>{d.achievements.map((x) => <li key={x.id}><b>{x.title}</b> — <span style={{ whiteSpace: "pre-wrap" }}>{x.achievements}</span></li>)}</ul>
        </section>)}

      <ReportBar onReport={() => setReport({ target_type: "profile", public_id: p.public_id })} />
      <p className="pfh-footer-note">기록해 포트폴리오 · 학생이 직접 기록하고 공개한 내용입니다.</p>

      {open && (
        <div className="veil" role="dialog" aria-modal="true" aria-label={open.title} onClick={(e) => e.target === e.currentTarget && setOpen(null)}>
          <div className="modal pfh-modal-wide">
            <div className="row"><div className="spacer" /><button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(null)}>닫기</button></div>
            <ActivityBody a={open} />
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setReport({ target_type: "activity", target_id: open.id }); setOpen(null); }}>이 활동 신고</button>
          </div>
        </div>)}
      {report && <ReportModal target={report} onClose={() => setReport(null)} />}
    </div>
  );
}

function ActivityBody({ a }) {
  const rows = [["description", "상세 설명"], ["role", "담당 역할"], ["process", "활동 과정"], ["outcome", "활동 결과"], ["achievements", "성과"]];
  return (
    <article>
      <span className="badge">{a.category_label}</span>
      <h2 style={{ margin: "8px 0 4px" }}>{a.title}</h2>
      <p className="meta">{fmtPeriod(a)}</p>
      {a.summary && <p className="pfh-lead">{a.summary}</p>}
      {a.images?.length > 0 && <div style={{ margin: "12px 0 20px" }}><Gallery images={a.images} authed={false} /></div>}
      <div className="pfh-dl">
        {rows.filter(([k]) => a[k]).map(([k, l]) => <div key={k}><h3>{l}</h3><p>{a[k]}</p></div>)}
        {a.skills?.length > 0 && <div><h3>사용 기술 및 역량</h3><div className="pfh-chips">{a.skills.map((s) => <span key={s} className="pfh-chip">{s}</span>)}</div></div>}
        {a.links?.length > 0 && <div><h3>참고 링크</h3><ul>{a.links.map((l) => <li key={l.url}><a href={l.url} target="_blank" rel="noopener noreferrer nofollow">{l.label}</a></li>)}</ul></div>}
        {a.files?.length > 0 && <div><h3>첨부 파일</h3><ul>{a.files.map((f) => <li key={f.id}><a href={`${f.url}&download=1`} rel="nofollow">{f.name}</a></li>)}</ul></div>}
      </div>
    </article>
  );
}

function ReportBar({ onReport }) {
  return <div style={{ textAlign: "center", marginTop: 32 }}><button type="button" className="btn btn-sm btn-ghost" onClick={onReport}>문제가 있는 내용 신고</button></div>;
}

function ReportModal({ target, onClose }) {
  const [reason, setReason] = useState("privacy");
  const [detail, setDetail] = useState("");
  const [done, setDone] = useState("");
  const [err, setErr] = useState("");
  return (
    <div className="veil" role="dialog" aria-modal="true" aria-label="신고" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <h3 style={{ marginTop: 0 }}>신고하기</h3>
        {done ? <p className="notice notice-ok">{done}</p> : (
          <>
            <label className="field"><span className="label">사유</span>
              <select className="select" value={reason} onChange={(e) => setReason(e.target.value)}>
                {Object.entries(REASONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label className="field"><span className="label">자세한 내용 (선택)</span>
              <textarea className="textarea" rows={3} maxLength={500} value={detail} onChange={(e) => setDetail(e.target.value)} /></label>
            {err && <p className="pfh-err">{err}</p>}
          </>)}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>닫기</button>
          {!done && <button type="button" className="btn btn-danger" onClick={() => pf.report({ ...target, reason, detail })
            .then((r) => setDone(r.message)).catch((e) => setErr(e.message))}>신고</button>}
        </div>
      </div>
    </div>
  );
}
