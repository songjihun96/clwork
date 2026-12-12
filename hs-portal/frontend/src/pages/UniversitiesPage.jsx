import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useSeo } from "../seo";
import { RankingBadges, UniversityLogo } from "../components/UniversityCard";
import { EvalBadge } from "../components/UniversityEval";

/** 대학 정보 — 대학 찾기 / UDJ 자체 비교 순위(전국·권역).
 *  순위는 UDJ 자체 지표(공식 순위 아님)이며, 비교 대상이 적으면 서버가 순위를 비워 보낸다. */
export default function UniversitiesPage() {
  useSeo({ title: "대학 정보", path: "/universities" });
  const [sp, setSp] = useSearchParams();
  const view = sp.get("view") === "rank" ? "rank" : "list";
  const setView = (v) => { const n = new URLSearchParams(sp); n.set("view", v); setSp(n, { replace: true }); };
  // 학생: 우리 학교가 공개한 진학정보가 있으면 바로 가는 길을 위에 둔다.
  const [myAdm, setMyAdm] = useState(null);
  useEffect(() => { api.studentAdmissionLink().then(setMyAdm).catch(() => setMyAdm(null)); }, []);
  return (
    <div className="wrap" style={{ padding: "24px 0 60px" }}>
      <span className="label">대학 정보</span>
      <h1 style={{ margin: "6px 0 10px" }}>대학 정보</h1>
      {myAdm?.available && (
        <Link to={`/schools/${myAdm.school_id}/admission`} className="notice notice-ok" style={{ display: "block", textDecoration: "none", marginBottom: 12 }}>
          <b>{myAdm.school_name} 졸업생 진학 실적</b> — 우리 학교 선배들이 진학한 대학을 대학 카드로 볼 수 있습니다. 보러 가기 →
        </Link>
      )}
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={view === "list"} className={`tab ${view === "list" ? "active" : ""}`} onClick={() => setView("list")}>대학 찾기</button>
        <button role="tab" aria-selected={view === "rank"} className={`tab ${view === "rank" ? "active" : ""}`} onClick={() => setView("rank")}>UDJ 비교 순위</button>
      </div>
      <div style={{ marginTop: 14 }}>{view === "list" ? <Finder /> : <Rankings />}</div>
    </div>
  );
}

function Finder() {
  const [f, setF] = useState({ q: "", university_type: "", region: "", page: 1 });
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const t = setTimeout(() => api.universities({ ...f, size: 20 }).then((r) => { setD(r); setError(""); })
      .catch((e) => setError(e.message)), 200);
    return () => clearTimeout(t);
  }, [JSON.stringify(f)]);
  return (
    <>
      <div className="adm-filters" role="search">
        <input className="input" style={{ maxWidth: 260 }} placeholder="대학명 검색" aria-label="대학명 검색" value={f.q}
          onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} />
        <select className="select" aria-label="대학 유형" value={f.university_type} onChange={(e) => setF({ ...f, university_type: e.target.value, page: 1 })}>
          <option value="">유형 전체</option>{d?.labels.university_types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
        </select>
        <select className="select" aria-label="지역" value={f.region} onChange={(e) => setF({ ...f, region: e.target.value, page: 1 })}>
          <option value="">지역 전체</option>{d?.labels.regions.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
        </select>
      </div>
      {error && <div className="notice notice-error">{error}</div>}
      {!d ? <div className="empty"><p>불러오는 중…</p></div> : d.items.length === 0 ? <div className="empty"><p>찾는 대학이 없습니다.</p></div> : (
        <div className="univ-grid">
          {d.items.map((u) => (
            <article key={u.id} className="univ-card">
              <Link to={`/universities/${u.id}`} className="univ-card-link">
                <div className="univ-card-head">
                  <UniversityLogo university={u} />
                  <div style={{ minWidth: 0 }}>
                    <h3 className="univ-card-name">{u.name}</h3>
                    <div className="univ-card-meta">{[u.institution_type, u.sido || u.region_label, u.founding_type, u.campus_type !== "main" ? u.campus_label : ""].filter(Boolean).join(" · ")}</div>
                  </div>
                </div>
              </Link>
              {u.evaluation ? <div className="univ-card-block"><EvalBadge e={u.evaluation} compact /></div> : null}
              <div className="univ-card-block">
                <div className="univ-card-label">공식 순위</div>
                <RankingBadges rankings={u.rankings} compact />
              </div>
            </article>
          ))}
        </div>
      )}
      {d && d.total > d.size && (
        <div className="row" style={{ gap: 8, marginTop: 12 }}>
          <button className="btn btn-ghost btn-sm" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>이전</button>
          <span className="meta">{f.page} / {Math.ceil(d.total / d.size)}</span>
          <button className="btn btn-ghost btn-sm" disabled={f.page * d.size >= d.total} onClick={() => setF({ ...f, page: f.page + 1 })}>다음</button>
        </div>
      )}
      {d && <p className="adm-note">※ {d.ranking_notice}</p>}
    </>
  );
}

function Rankings() {
  const [models, setModels] = useState(null);
  const [mid, setMid] = useState(null);
  const [meta, setMeta] = useState(null);
  const [f, setF] = useState({ institution_type: "", region: "", page: 1 });
  const [d, setD] = useState(null);
  const [regions, setRegions] = useState([]);
  useEffect(() => {
    api.evaluations().then((r) => { setModels(r); if (r.items[0]) setMid(r.items[0].id); }).catch(() => setModels({ items: [] }));
  }, []);
  useEffect(() => {
    if (!mid) return;
    api.evaluation(mid).then((m) => { setMeta(m); setF((x) => ({ ...x, institution_type: x.institution_type || m.institution_types[0] || "" })); }).catch(() => {});
  }, [mid]);
  useEffect(() => {
    if (!mid || !f.institution_type) return;
    api.evaluationRankings(mid, { ...f, size: 30 }).then((r) => {
      setD(r);
      if (!f.region) {
        // 권역 목록은 이 유형 순위표에 나온 권역으로(설정에서 오는 이름 그대로)
        const seen = new Map();
        r.items.forEach((x) => x.region_code && seen.set(x.region_code, x.region_name || x.region_code));
        setRegions((prev) => (prev.length ? prev : [...seen.entries()]));
      }
    }).catch(() => setD(null));
  }, [mid, JSON.stringify(f)]);

  if (!models) return <div className="empty"><p>불러오는 중…</p></div>;
  if (models.items.length === 0) return <div className="empty"><p>대학 순위 정보를 준비하고 있어요. 잠시 뒤 다시 확인해 주세요.</p></div>;
  return (
    <>
      <div className="notice notice-info">{models.disclaimer}</div>
      <div className="adm-filters" style={{ marginTop: 10 }}>
        <select className="select" aria-label="평가 모델" value={mid || ""} onChange={(e) => { setMid(Number(e.target.value)); setRegions([]); setF({ institution_type: "", region: "", page: 1 }); }}>
          {models.items.map((m) => <option key={m.id} value={m.id}>{m.label} · {m.eval_year}년</option>)}
        </select>
        <select className="select" aria-label="대학 유형" value={f.institution_type} onChange={(e) => { setRegions([]); setF({ institution_type: e.target.value, region: "", page: 1 }); }}>
          {(meta?.institution_types || []).map((t) => <option key={t} value={t}>{t} 기준</option>)}
        </select>
        <select className="select" aria-label="권역" value={f.region} onChange={(e) => setF({ ...f, region: e.target.value, page: 1 })}>
          <option value="">전국</option>{regions.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
        </select>
        {mid && <Link className="btn btn-ghost btn-sm" to={`/evaluations/${mid}`}>평가 기준·산식</Link>}
      </div>
      {!d ? <div className="empty"><p>불러오는 중…</p></div> : d.status === "pending" ? <div className="empty"><p>데이터 검증 중 — 아직 공개된 결과가 없습니다.</p></div> : (
        <div className="panel" style={{ marginTop: 10 }}>
          <p className="adm-note" style={{ marginTop: 0 }}>
            {d.institution_type} 기준 · {f.region ? `${d.region_name} 안에서(점수는 전국과 같음)` : "전국"} · 결과 공개 {String(d.computed_at || "").slice(0, 10)}
          </p>
          {d.items.length === 0 ? <p className="adm-empty">순위 정보 없음</p> : (
            <div className="nm-table-wrap">
              <table className="table">
                <thead><tr><th>순위</th><th>대학</th><th>종합 비교 점수</th><th>상위 %</th><th>시·도</th></tr></thead>
                <tbody>{d.items.map((x) => {
                  const rank = f.region ? x.region_rank : x.national_rank;
                  const p = f.region ? x.region_percentile : x.national_percentile;
                  return (
                    <tr key={x.university.id}>
                      <td>{rank ? `${rank}위` : "비교 대상 부족"}</td>
                      <td><Link to={`/universities/${x.university.id}`} className="row" style={{ gap: 8, color: "inherit" }}>
                        <UniversityLogo university={x.university} size={28} /> {x.university.name}</Link></td>
                      <td><b>{x.total_score}</b></td>
                      <td>{p != null ? `상위 ${p}%` : "—"}</td>
                      <td>{x.university.sido || "—"}</td>
                    </tr>
                  );
                })}</tbody>
              </table>
            </div>
          )}
          {d.total > d.size && (
            <div className="row" style={{ gap: 8, marginTop: 10 }}>
              <button className="btn btn-ghost btn-sm" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>이전</button>
              <span className="meta">{f.page} / {Math.ceil(d.total / d.size)}</span>
              <button className="btn btn-ghost btn-sm" disabled={f.page * d.size >= d.total} onClick={() => setF({ ...f, page: f.page + 1 })}>다음</button>
            </div>
          )}
          <p className="adm-note">※ {d.region_note} 평가 데이터가 부족하거나 대상에서 빠진 대학은 이 표에 없으며, 그것이 대학 수준이 낮다는 뜻은 아닙니다.</p>
        </div>
      )}
    </>
  );
}
