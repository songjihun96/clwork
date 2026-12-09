import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ErrorBox, PfNav } from "./components";
import { ActivityCard } from "./PfDashboard";
import { pf, VIS_LABEL } from "./pfApi";

export default function PfList() {
  const [sp, setSp] = useSearchParams();
  const [meta, setMeta] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState(sp.get("q") || "");
  const params = Object.fromEntries(sp.entries());
  const key = sp.toString();

  useEffect(() => { pf.meta().then(setMeta).catch(() => {}); }, []);
  useEffect(() => {
    setData(null); setError("");
    pf.list({ size: 12, sort: "start", order: "desc", ...Object.fromEntries(new URLSearchParams(key)) })
      .then(setData).catch((e) => setError(e.message));
  }, [key]);

  const set = (k, v) => {
    const n = new URLSearchParams(sp);
    if (v === "" || v == null) n.delete(k); else n.set(k, v);
    if (k !== "page") n.delete("page");
    setSp(n);
  };

  return (
    <div className="wrap page pfh">
      <PfNav />
      <div className="row pfh-head">
        <h1 style={{ margin: 0 }}>내 포트폴리오</h1>
        <div className="spacer" />
        <Link to="/pf/new" className="btn btn-primary">+ 새 포트폴리오</Link>
      </div>
      <form className="pfh-filters" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }} role="search">
        <input className="input" placeholder="제목·내용·태그 검색" value={q} onChange={(e) => setQ(e.target.value)}
          aria-label="검색어" />
        <select className="select" value={params.category || ""} onChange={(e) => set("category", e.target.value)} aria-label="카테고리">
          <option value="">모든 카테고리</option>
          {meta?.categories.filter((c) => c.enabled).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
        </select>
        <select className="select" value={params.grade || ""} onChange={(e) => set("grade", e.target.value)} aria-label="학년">
          <option value="">모든 학년</option>
          {[1, 2, 3].map((g) => <option key={g} value={g}>{g}학년</option>)}
        </select>
        <select className="select" value={params.visibility || ""} onChange={(e) => set("visibility", e.target.value)} aria-label="공개 범위">
          <option value="">모든 공개 범위</option>
          {Object.entries(VIS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select className="select" value={params.status || ""} onChange={(e) => set("status", e.target.value)} aria-label="상태">
          <option value="">작성 중 + 완성</option>
          <option value="draft">작성 중</option>
          <option value="published">완성</option>
        </select>
        <select className="select" value={`${params.sort || "start"}:${params.order || "desc"}`} aria-label="정렬"
          onChange={(e) => { const [s, o] = e.target.value.split(":"); const n = new URLSearchParams(sp); n.set("sort", s); n.set("order", o); n.delete("page"); setSp(n); }}>
          <option value="start:desc">시작일 최신순</option>
          <option value="start:asc">시작일 오래된순</option>
          <option value="end:desc">종료일 최신순</option>
          <option value="created:desc">작성일 최신순</option>
          <option value="updated:desc">최근 수정순</option>
          <option value="title:asc">제목순</option>
        </select>
        <button className="btn" type="submit">검색</button>
      </form>
      {params.tag && (
        <p className="meta">태그 <b>#{params.tag}</b> <button type="button" className="btn btn-sm btn-ghost" onClick={() => set("tag", "")}>해제</button></p>
      )}

      {error && <ErrorBox error={error} />}
      {!data && !error && <p role="status">불러오는 중…</p>}
      {data && (data.items.length === 0 ? (
        <div className="empty"><h3>조건에 맞는 포트폴리오가 없어요</h3>
          <p>검색어나 필터를 바꿔 보세요.</p></div>
      ) : (
        <>
          <p className="meta">{data.total}개</p>
          <div className="pfh-grid">{data.items.map((a) => <ActivityCard key={a.id} a={a} />)}</div>
          {data.pages > 1 && (
            <nav className="pfh-pager" aria-label="페이지">
              <button type="button" className="btn btn-sm" disabled={data.page <= 1} onClick={() => set("page", data.page - 1)}>이전</button>
              <span>{data.page} / {data.pages}</span>
              <button type="button" className="btn btn-sm" disabled={data.page >= data.pages} onClick={() => set("page", data.page + 1)}>다음</button>
            </nav>
          )}
        </>
      ))}
    </div>
  );
}
