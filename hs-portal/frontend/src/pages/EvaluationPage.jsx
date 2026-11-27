import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { useSeo } from "../seo";

/** UDJ 평가 기준 공개 — 모델 버전·영역·지표·가중치·방향·출처·기준 연도·산식·결측 처리. */
export default function EvaluationPage() {
  const { id } = useParams();
  const [m, setM] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.evaluation(id).then(setM).catch((e) => setError(e.message)); }, [id]);
  useSeo({ title: m ? `${m.label} 평가 기준` : "UDJ 평가 기준", path: `/evaluations/${id}` });
  if (error) return <div className="wrap" style={{ padding: 40 }}><div className="empty"><p>{error}</p></div></div>;
  if (!m) return <div className="wrap" style={{ padding: 60 }}><div className="empty"><p>불러오는 중…</p></div></div>;
  return (
    <div className="wrap univ-page" style={{ padding: "24px 0 60px" }}>
      <Link to="/universities?view=rank" className="btn btn-ghost btn-sm">← UDJ 비교 순위</Link>
      <h1 style={{ margin: "12px 0 4px" }}>{m.label} 평가 기준</h1>
      <p className="meta" style={{ marginTop: 0 }}>{m.eval_year}년 평가 · 비교 유형: {m.institution_types.join(", ")} · 결과 공개 {String(m.computed_at || "—").slice(0, 10)}</p>
      <div className="notice notice-info">{m.disclaimer}</div>
      {m.description && <p>{m.description}</p>}

      <section className="panel">
        <h4 className="adm-chart-title">영역과 지표</h4>
        {m.areas.map((a) => (
          <div key={a.code} style={{ marginBottom: 14 }}>
            <b>{a.name} — {a.weight}점</b>{a.description && <span className="meta"> · {a.description}</span>}
            <table className="univ-year-table">
              <thead><tr><th>지표</th><th>가중치</th><th>방향</th><th>단위</th><th>기준 연도</th><th>출처</th><th>필수</th></tr></thead>
              <tbody>{m.indicators.filter((i) => i.area_code === a.code).map((i) => (
                <tr key={i.code}>
                  <td>{i.name}{i.description && <div className="meta" style={{ fontSize: 11.5 }}>{i.description}</div>}</td>
                  <td>{i.weight}점</td><td>{i.direction === "lower" ? "낮을수록 높은 점수" : "높을수록 높은 점수"}</td>
                  <td>{i.unit}</td><td>{i.base_year}{i.disclosure_year ? ` (공시 ${i.disclosure_year})` : ""}</td>
                  <td>{i.metric_source}</td><td>{i.required ? "예" : "—"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ))}
      </section>

      <section className="panel">
        <h4 className="adm-chart-title">점수 계산 방법</h4>
        <p style={{ lineHeight: 1.8 }}>{m.method}</p>
        <p style={{ lineHeight: 1.8 }}>{m.region_note} 상위 % = 순위 ÷ 비교 대상 대학 수 × 100.</p>
        {Object.keys(m.groups || {}).length > 0 && (
          <table className="univ-year-table">
            <thead><tr><th>유형</th><th>평가 대상</th><th>순위에 든 대학</th><th>지표 데이터 확보율</th></tr></thead>
            <tbody>{Object.entries(m.groups).map(([t, g]) => (
              <tr key={t}><td>{t}</td><td>{g.universities}곳</td><td>{g.ranked}곳{g.rank_restricted ? " (비교 대상 부족 — 순위 비공개)" : ""}</td>
                <td style={{ fontSize: 12.5 }}>{Object.entries(g.coverage).map(([k, v]) => `${(m.indicators.find((i) => i.code === k) || {}).name || k} ${v}%`).join(" · ")}</td></tr>
            ))}</tbody>
          </table>
        )}
      </section>
    </div>
  );
}
