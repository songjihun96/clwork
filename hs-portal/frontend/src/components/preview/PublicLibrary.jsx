import { useState } from "react";
import { dot, fmtSize, pv } from "../../previewApi";
import { MaterialSubscribe } from "../SchoolDetailView";

/** 자료실: 분류별 자료 내려받기 + 새 자료 이메일 알림(우동직 「안내 자료 받기」 동의와 같은 것). */
export default function PublicLibrary({ school, b }) {
  const [cat, setCat] = useState("all");
  const cats = b.lib_categories.filter((c) => b.library.some((x) => x.category === c));
  const list = b.library.filter((x) => cat === "all" || x.category === cat);
  return (
    <>
      <div className="pv-sec-title"><h2>자료실</h2><span className="pv-sub">입학 안내·학교 소개·입학 전 준비 자료</span></div>
      {cats.length > 1 && (
        <div className="iv-regions pv-filter">
          {[["all", "전체"], ...cats.map((c) => [c, c])].map(([v, n]) => (
            <button key={v} className={`iv-region ${cat === v ? "on" : ""}`} onClick={() => setCat(v)}>{n}</button>
          ))}
        </div>
      )}
      <div className="panel" style={{ display: "grid", gap: 8 }}>
        {list.map((f) => (
          <div key={f.id} className="pv-file">
            <div className="ic">{f.type}</div>
            <div className="grow">
              <div className="pv-row" style={{ fontSize: 12, color: "var(--steel)" }}><span className="badge">{f.category}</span><span>{dot(f.date)} · {fmtSize(f.size)} · 내려받기 {f.downloads}</span></div>
              <b style={{ marginTop: 4 }}>{f.title}</b>
              {f.description && <span className="pv-sub">{f.description}</span>}
            </div>
            <a className="btn btn-ghost btn-sm" href={pv.libraryUrl(f.id)}
              onClick={() => { pv.view(school.id, `lib:${f.id}`); pv.act(school.id); }}>내려받기</a>
          </div>
        ))}
      </div>
      <MaterialSubscribe schoolId={school.id} schoolName={school.name} />
    </>
  );
}
