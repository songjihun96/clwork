import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useSeo } from "../seo";
import { RankingBadges, UniversityLogo } from "../components/UniversityCard";
import { EvaluationSection } from "../components/UniversityEval";

/** 대학 상세 — 기본정보 · 공시 지표 · 출처가 확인된 순위 · 우리 학교 진학 실적.
 *  우리 학교 실적은 ?school= 로 온 학교, 없으면 로그인한 학생의 학교 것을 서버가 고른다.
 *  볼 수 없거나 입력이 없으면 '학교별 실적 정보 없음'(0명이라고 말하지 않는다). */
export default function UniversityPage() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const navigate = useNavigate();
  const schoolId = sp.get("school") || undefined;
  const [d, setD] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    api.university(id, schoolId).then(setD).catch((e) => setError(e.message));
  }, [id, schoolId]);

  useSeo({ title: d ? `${d.university.name} 대학 정보` : "대학 정보", path: `/universities/${id}`, noindex: true });

  const back = (
    <button className="btn btn-ghost btn-sm" onClick={() => (window.history.length > 1 ? navigate(-1) : navigate("/"))}>
      ← 뒤로
    </button>
  );
  if (error) return <div className="wrap" style={{ padding: "40px 0 60px" }}>{back}<div className="empty" style={{ marginTop: 20 }}><p>{error}</p></div></div>;
  if (!d) return <div className="wrap" style={{ padding: 60 }}><div className="empty"><p>불러오는 중…</p></div></div>;

  const u = d.university;
  const sa = d.school_admission;

  return (
    <div className="wrap univ-page" style={{ padding: "24px 0 60px" }}>
      {back}

      <header className="univ-hero">
        <UniversityLogo university={u} size={72} />
        <div style={{ minWidth: 0 }}>
          <span className="label">대학 정보</span>
          <h1>{u.name}</h1>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {u.university_type_label && <span className="badge badge-cat">{u.university_type_label}</span>}
            {u.founding_type && <span className="badge">{u.founding_type}</span>}
            {u.region_label && <span className="badge">{u.region_label}</span>}
          </div>
        </div>
      </header>

      <div className="adm-grid">
        <section className="panel">
          <h4 className="adm-chart-title">기본 정보</h4>
          <dl className="adm-kv">
            <div><dt>소재지</dt><dd>{u.address || u.region_label || "—"}</dd></div>
            <div><dt>대학 유형</dt><dd>{u.university_type_label || "—"}</dd></div>
            <div><dt>설립 유형</dt><dd>{u.founding_type || "—"}</dd></div>
            <div>
              <dt>홈페이지</dt>
              <dd>{u.homepage ? <a href={u.homepage} target="_blank" rel="noreferrer">{u.homepage.replace(/^https?:\/\//, "")} ↗</a> : "—"}</dd>
            </div>
          </dl>
          <p className="adm-note">자료: {d.data_source}{d.synced_at ? ` · ${String(d.synced_at).slice(0, 10)} 갱신` : ""}</p>
        </section>

        <section className="panel univ-school-panel">
          <h4 className="adm-chart-title">우리 학교 진학 실적</h4>
          {!sa ? (
            <p className="adm-empty">학교별 실적 정보 없음 — 학교가 이 대학 진학 실적을 공개하지 않았거나 입력하지 않았습니다.</p>
          ) : (
            <>
              <p className="adm-note" style={{ marginTop: 0 }}>{sa.school.name} · 학교가 직접 입력한 집계입니다.</p>
              <table className="univ-year-table">
                <thead><tr><th>졸업 연도</th><th>진학 인원</th><th>학과</th></tr></thead>
                <tbody>
                  {sa.years.map((y) => (
                    <tr key={y.year}>
                      <td>{y.year}년</td>
                      <td><b>{y.masked ? "소수 인원" : `${y.count}명`}</b></td>
                      <td>{y.departments.map((x) => `${x.name}${x.masked ? "" : ` ${x.count}`}`).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {sa.small_count_threshold > 0 && (
                <p className="adm-note">※ {sa.small_count_threshold}명 미만은 "소수 인원"으로 표시합니다.</p>
              )}
              <Link className="btn btn-ghost btn-sm" to={`/schools/${sa.school.id}/admission`}>우리 학교 진학정보 전체 →</Link>
            </>
          )}
        </section>
      </div>

      <EvaluationSection evaluations={d.evaluations} />

      <Comparison c={d.comparison} notice={d.ranking_notice} />


      <section className="panel">
        <h4 className="adm-chart-title">대학 공시 지표</h4>
        {d.metrics.length === 0 ? (
          <p className="adm-empty">등록된 공시 지표가 없습니다.</p>
        ) : (
          <table className="univ-year-table">
            <thead><tr><th>지표</th><th>값</th><th>기준 연도</th><th>출처</th></tr></thead>
            <tbody>
              {d.metrics.map((m) => (
                <tr key={m.id}>
                  <td>{m.name}</td>
                  <td><b>{Number(m.value).toLocaleString()}</b>{m.unit}</td>
                  <td>{m.base_year}년</td>
                  <td>{m.source_url ? <a href={m.source_url} target="_blank" rel="noreferrer">{m.source} ↗</a> : m.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="adm-note">※ 공시 지표는 대학이 공시한 자료이며, 우리 학교 진학 실적(학교 입력 집계)과는 다른 자료입니다.</p>
      </section>
    </div>
  );
}

/** 전국·권역 비교. 공식 순위(평가 기관 발표)와 UDJ 계산 결과를 다른 상자·다른 이름표로 나눈다. */
function Comparison({ c, notice }) {
  const off = c.official || {};
  const hasOfficial = (off.domestic || []).length + (off.world || []).length + (off.intl_region || []).length > 0;
  const regionName = c.region?.name;
  return (
    <section className="panel">
      <h4 className="adm-chart-title">전국·권역 비교</h4>
      <p className="adm-note" style={{ marginTop: 0 }}>
        {c.region ? <>이 캠퍼스 소재지: {c.region.sido} · {regionName}{c.campus_label && c.campus_label !== "본교" ? ` · ${c.campus_label}` : ""}</>
          : "캠퍼스 소재지가 확인되지 않아 권역 비교를 하지 않습니다."}
      </p>

      <div className="univ-cmp-block">
        <div className="univ-cmp-head"><span className="univ-cmp-tag official">공식</span> 전국 기준</div>
        {(off.domestic || []).length ? <OfficialList items={off.domestic} /> : <p className="univ-rank-none">순위 정보 없음</p>}
      </div>
      {(off.world || []).length > 0 && (
        <div className="univ-cmp-block">
          <div className="univ-cmp-head"><span className="univ-cmp-tag official">공식</span> 세계 기준</div>
          <OfficialList items={off.world} />
        </div>
      )}
      {(off.intl_region || []).length > 0 && (
        <div className="univ-cmp-block">
          <div className="univ-cmp-head"><span className="univ-cmp-tag official">공식</span> 국제 권역 기준</div>
          <OfficialList items={off.intl_region} />
        </div>
      )}

      {c.region && (
        <div className="univ-cmp-block udj">
          <div className="univ-cmp-head"><span className="univ-cmp-tag udj">UDJ 계산</span> {regionName} 안에서</div>
          {c.region_positions.length === 0 && c.metric_ranks.length === 0 && <p className="univ-rank-none">순위 정보 없음</p>}
          {c.region_positions.length > 0 && (
            <ul className="univ-ranks">
              {c.region_positions.map((p, i) => (
                <li key={i} className="univ-rank univ-rank-udj">
                  {p.available ? (
                    <>
                      <div className="univ-rank-main">
                        <span className="univ-rank-scope">{p.region_name} 내 위치 · {p.field_name}</span>
                        <b>{p.region_rank_text}위</b><span className="univ-rank-src">/ {p.region_total}곳</span>
                        {p.percentile_label && <span className="univ-rank-pct">권역 내 {p.percentile_label}</span>}
                      </div>
                      <div className="univ-rank-src">
                        원본: {p.source?.attribution} {p.base_year}년 전국 {p.national_rank_text}위 · 비교 대상 = 원본 평가 대상 중 {p.region_name} 대학 {p.region_total}곳
                      </div>
                    </>
                  ) : (
                    <div className="univ-rank-src">{p.source?.attribution} {p.base_year}년 — {p.reason}</div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {c.metric_ranks.length > 0 && (
            <>
              <div className="univ-card-label" style={{ marginTop: 10 }}>공시 지표별 권역 순위</div>
              <ul className="univ-ranks">
                {c.metric_ranks.map((m) => (
                  <li key={`${m.code}-${m.source}`} className="univ-rank univ-rank-udj">
                    <div className="univ-rank-main">
                      <span className="univ-rank-scope">{m.label} ({m.value}{m.unit})</span>
                      <b>{m.region_name} {m.rank}위</b><span className="univ-rank-src">/ {m.region_total}곳</span>
                      {m.percentile_label && <span className="univ-rank-pct">{m.percentile_label}</span>}
                    </div>
                    <div className="univ-rank-src">{m.base_year}년 · 출처 {m.source} · {m.method}</div>
                  </li>
                ))}
              </ul>
            </>
          )}
          <details className="univ-cmp-how">
            <summary>UDJ 계산 기준</summary>
            <p>{c.notes.region_position}</p>
            <p>{c.notes.metric}</p>
            <p>권역 내 상위 % = 권역 내 순위 ÷ 권역 내 비교 대상 대학 수 × 100. 같은 순위는 같은 권역 순위로 셉니다.
              같은 대학의 본교·분교는 한 번만 셉니다. 비교 대상 수를 알 수 없으면 계산하지 않습니다.</p>
          </details>
        </div>
      )}
      {!hasOfficial && !c.region_positions.length && !c.metric_ranks.length && (
        <p className="adm-note">순위가 없다고 대학 수준이 낮다는 뜻은 아닙니다. 이용 권한과 출처가 확인된 자료만 싣습니다.</p>
      )}
      <p className="adm-note">※ {notice}</p>
    </section>
  );
}

function OfficialList({ items }) {
  return (
    <>
      <RankingBadges rankings={items} />
      {items.some((r) => r.target_desc || r.method_desc) && (
        <details className="univ-cmp-how">
          <summary>평가 대상·산정 방법</summary>
          {items.map((r) => (
            <p key={r.id}><b>{r.source?.attribution} {r.base_year}</b>{r.scope_region ? ` (${r.scope_region})` : ""} —
              평가 대상: {r.target_desc || "출처 미기재"} · 산정 방법: {r.method_desc || "출처 미기재"}</p>
          ))}
        </details>
      )}
    </>
  );
}
