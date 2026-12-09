// 타임라인. 세로형(기본·모바일)·카드형·연도별 보기. 묶음 기준과 정렬을 바꿀 수 있다.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ErrorBox, Loading, PfImg, PfNav, useIsMobile, VisBadge } from "./components";
import { ActivityCard } from "./PfDashboard";
import { fmtPeriod, pf } from "./pfApi";

const GROUPS = { year: "연도별", school_year: "학년도별", semester: "학기별", grade: "학년별", month: "월별" };
const SORTS = { start: "시작일", end: "종료일", created: "작성일" };

export default function PfTimeline() {
  const mobile = useIsMobile();
  const [sp, setSp] = useSearchParams();
  const group = sp.get("group") || "year";
  const sort = sp.get("sort") || "start";
  const order = sp.get("order") || "desc";
  const category = sp.get("category") || "";
  const view = sp.get("view") || "vertical";
  const [data, setData] = useState(null);
  const [meta, setMeta] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => { pf.meta().then(setMeta).catch(() => {}); }, []);
  useEffect(() => {
    setData(null); setErr("");
    pf.timeline({ group, sort, order, category }).then(setData).catch((e) => setErr(e.message));
  }, [group, sort, order, category]);

  const upd = (k, v) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n, { replace: true }); };
  const effView = mobile && view === "cards" ? "vertical" : view;
  const titleOf = {};
  data?.groups.forEach((g) => g.items.forEach((it) => { titleOf[it.id] = it.title; }));

  return (
    <div className="wrap page pfh">
      <PfNav />
      <h1 style={{ marginTop: 0 }}>타임라인</h1>
      <div className="pfh-filters">
        <select className="select" aria-label="묶음 기준" value={group} onChange={(e) => upd("group", e.target.value)}>
          {Object.entries(GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select className="select" aria-label="정렬 기준" value={sort} onChange={(e) => upd("sort", e.target.value)}>
          {Object.entries(SORTS).map(([k, v]) => <option key={k} value={k}>{v} 기준</option>)}</select>
        <select className="select" aria-label="정렬 순서" value={order} onChange={(e) => upd("order", e.target.value)}>
          <option value="desc">최신순</option><option value="asc">오래된순</option></select>
        <select className="select" aria-label="카테고리" value={category} onChange={(e) => upd("category", e.target.value)}>
          <option value="">전체 카테고리</option>
          {meta?.categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select>
      </div>
      <div className="pfh-subtabs" role="tablist" aria-label="보기 방식">
        {[["vertical", "세로형"], ...(mobile ? [] : [["cards", "카드형"]]), ["years", "연도별 요약"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={effView === k} onClick={() => upd("view", k)}>{l}</button>))}
      </div>

      {err && <ErrorBox error={err} />}
      {!data && !err && <Loading />}
      {data && data.total === 0 && (
        <div className="empty"><p>아직 타임라인에 보일 활동이 없어요.</p>
          <Link to="/pf/new" className="btn btn-primary">첫 활동 기록하기</Link></div>
      )}
      {data && data.total > 0 && effView === "vertical" && (
        <div className="pfh-tl">
          {data.groups.map((g) => (
            <div key={g.key} className="pfh-tl-group">
              <h2>{g.label} <span className="meta">{g.items.length}개</span></h2>
              {g.items.map((it) => (
                <Link key={it.id} to={`/pf/${it.id}`} className="pfh-tl-item">
                  <div className="pfh-tl-img">{it.cover ? <PfImg src={it.cover.thumbnail_url} alt="" />
                    : <div className="pfh-card-empty" style={{ fontSize: 16 }}>{it.category_label.slice(0, 2)}</div>}</div>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="row" style={{ gap: 6 }}><span className="meta">{fmtPeriod(it)}</span><VisBadge v={it.visibility} />
                      {it.status === "draft" && <span className="badge badge-new">작성 중</span>}</div>
                    <b className="pfh-card-title">{it.title}</b>
                    <span className="meta">{it.category_label}{it.image_count ? ` · 사진 ${it.image_count}` : ""}</span>
                    {it.overlaps.length > 0 && (
                      <div className="pfh-tl-overlap">기간이 겹치는 활동: {it.overlaps.slice(0, 3).map((o) => titleOf[o]).filter(Boolean).join(", ")}
                        {it.overlaps.length > 3 ? ` 외 ${it.overlaps.length - 3}개` : ""}</div>)}
                  </div>
                </Link>
              ))}
            </div>
          ))}
        </div>
      )}
      {data && data.total > 0 && effView === "cards" && data.groups.map((g) => (
        <section key={g.key} style={{ marginBottom: 24 }}>
          <h2>{g.label}</h2>
          <div className="pfh-grid">{g.items.map((it) => <ActivityCard key={it.id} a={it} />)}</div>
        </section>
      ))}
      {data && data.total > 0 && effView === "years" && (
        <div className="panel">
          {data.groups.map((g) => (
            <div key={g.key} className="pfh-year-row" style={{ padding: "10px 0", borderBottom: "1px solid var(--line)" }}>
              <b>{g.label}</b>
              <div className="pfh-chips">{g.items.map((it) => (
                <Link key={it.id} to={`/pf/${it.id}`} className="pfh-chip" style={{ textDecoration: "none", color: "inherit" }}>
                  {it.title}</Link>))}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
