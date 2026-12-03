import { useEffect, useState } from "react";
import { dot, pv } from "../../previewApi";

/** 학교 소식: 특성화고신문에 실린 이 학교 기사(학교 태그 기준, 자동으로 모인다). */
export default function PublicNews({ school }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  useEffect(() => { pv.press(school.id, page, 10).then(setData).catch(() => setData(null)); }, [school.id, page]);
  if (!data) return <div className="empty"><p>불러오는 중…</p></div>;
  return (
    <>
      <div className="pv-sec-title"><h2>학교 소식</h2><span className="pv-sub">특성화고신문에 실린 {school.short_name || school.name} 기사가 자동으로 모여요</span></div>
      <div className="panel" style={{ display: "grid", gap: 12 }}>
        {data.items.map((a) => (
          <a key={a.id} href={a.url} target="_blank" rel="noreferrer"
            style={{ display: "flex", gap: 12, textDecoration: "none", color: "inherit", border: "1px solid var(--line)", borderRadius: "var(--radius-sm)", padding: 10, alignItems: "flex-start" }}>
            {a.thumbnail ? (
              <div style={{ width: 92, height: 68, borderRadius: 8, flexShrink: 0, background: `#f0e6de url(${a.thumbnail}) center/cover no-repeat` }} />
            ) : (
              <div style={{ width: 92, height: 68, borderRadius: 8, flexShrink: 0, background: "var(--signal-soft)", display: "grid", placeItems: "center", color: "var(--signal-deep)" }}>
                <span className="msi" aria-hidden="true" style={{ fontSize: 28 }}>newspaper</span>
              </div>
            )}
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontWeight: 600, fontSize: 14, lineHeight: 1.4, marginBottom: 3 }}>{a.title}</div>
              {a.summary && <p style={{ fontSize: 12.5, color: "var(--steel)", margin: 0, lineHeight: 1.5, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{a.summary}</p>}
              <div style={{ display: "flex", gap: 8, marginTop: 5, alignItems: "center" }}>
                <span className="badge badge-cat">특성화고신문</span>
                {a.date && <span style={{ fontSize: 11.5, color: "var(--steel-light)" }}>{dot(a.date)}</span>}
                <span style={{ fontSize: 11.5, color: "var(--signal-deep)" }}>원문 보기 →</span>
              </div>
            </div>
          </a>
        ))}
        {data.pages > 1 && (
          <nav className="pv-pager" aria-label="기사 페이지">
            {Array.from({ length: data.pages }, (_, i) => (
              <button key={i} aria-current={page === i + 1 ? "page" : "false"} onClick={() => setPage(i + 1)}>{i + 1}</button>
            ))}
          </nav>
        )}
      </div>
    </>
  );
}
