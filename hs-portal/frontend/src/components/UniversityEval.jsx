import { Link } from "react-router-dom";

/* UDJ 자체 비교 평가 표시 — 공식 순위와 섞이지 않게 늘 'UDJ 자체 지표' 이름표와 다른 상자로 그린다.
 * 순위·백분위는 서버가 비교 대상 부족이면 비워 보낸다(여기서 만들지 않는다). */

const pct = (v) => (v == null ? "" : `상위 ${String(v).replace(/\.0$/, "")}%`);

export function EvalBadge({ e, compact = false }) {
  if (!e) return null;
  return (
    <div className="univ-eval-mini">
      <div className="univ-cmp-head" style={{ marginBottom: 4 }}>
        <span className="univ-cmp-tag udj">UDJ 자체 지표</span>
        <span className="meta" style={{ fontSize: 11.5 }}>{e.model_label} · {e.eval_year}년 평가 · 공식 순위 아님</span>
      </div>
      {e.status !== "ranked" ? (
        <div className="univ-rank-none">{e.status_label}{!compact && e.reason ? ` — ${e.reason}` : ""}</div>
      ) : (
        <div className="univ-eval-line">
          <b>{e.total_score}점</b>
          {e.national_rank ? <span>{e.institution_type} 전국 {e.national_rank}위/{e.national_n} · {pct(e.national_percentile)}</span>
            : <span>{e.institution_type} 비교 대상 부족(순위 비공개)</span>}
          {e.region_rank ? <span>{e.region_name} {e.region_rank}위/{e.region_n} · {pct(e.region_percentile)}</span>
            : e.region_code ? <span>{e.region_name || "권역"} 비교 대상 부족</span> : null}
        </div>
      )}
    </div>
  );
}

export function EvaluationSection({ evaluations }) {
  if (!evaluations || evaluations.length === 0) {
    return (
      <section className="panel">
        <h4 className="adm-chart-title">UDJ 자체 비교 평가</h4>
        <p className="adm-empty">순위 정보 없음 — 공개된 UDJ 평가 모델이 아직 없습니다.</p>
      </section>
    );
  }
  return evaluations.map((e) => (
    <section className="panel univ-eval" key={e.model.id}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
        <h4 className="adm-chart-title" style={{ margin: 0 }}>
          <span className="univ-cmp-tag udj">UDJ 자체 지표</span> {e.model.label} · {e.model.eval_year}년 평가
        </h4>
        <Link to={`/evaluations/${e.model.id}`} className="meta">평가 기준·산식 보기 →</Link>
      </div>
      <p className="adm-note" style={{ marginTop: 6 }}>{e.disclaimer}</p>

      {e.status !== "ranked" ? (
        <div className="univ-cmp-block udj">
          <b>{e.status_label}</b>
          {e.reason && <p className="univ-rank-src" style={{ margin: "4px 0 0" }}>{e.reason}</p>}
          <p className="univ-rank-src" style={{ margin: "4px 0 0" }}>
            평가에서 빠졌거나 데이터가 부족하다는 뜻이며, 대학 수준이 낮다는 뜻이 아닙니다.
          </p>
        </div>
      ) : (
        <>
          <div className="univ-eval-head">
            <div className="stat"><span className="label">종합 비교 점수</span><div className="stat-value">{e.total_score}</div>
              <div className="adm-card-sub">0~100 · 같은 유형({e.institution_type}) 대학끼리의 상대 점수</div></div>
            <div className="stat"><span className="label">전국({e.institution_type})</span>
              <div className="stat-value">{e.national_rank ? `${e.national_rank}위` : "—"}</div>
              <div className="adm-card-sub">{e.national_rank ? `${e.national_n}곳 중 · ${pct(e.national_percentile)}` : "비교 대상 부족(순위 비공개)"}</div></div>
            <div className="stat"><span className="label">권역({e.region_name || "소재지 모름"})</span>
              <div className="stat-value">{e.region_rank ? `${e.region_rank}위` : "—"}</div>
              <div className="adm-card-sub">{e.region_rank ? `${e.region_n}곳 중 · ${pct(e.region_percentile)}` : e.region_code ? "비교 대상 부족(순위 비공개)" : "소재지가 확인되지 않음"}</div></div>
          </div>
          <p className="adm-note">권역 순위는 전국과 같은 점수로 같은 권역·같은 유형 대학끼리만 다시 매긴 순위입니다. '상위 %'는 UDJ 평가 집단 안에서의 상대 위치입니다.</p>

          <h5 className="univ-card-label" style={{ marginTop: 10 }}>영역별 점수</h5>
          <div className="univ-area-bars">
            {(e.areas || []).map((a) => {
              const v = e.area_scores[a.code];
              return (
                <div key={a.code} className="univ-area-row">
                  <span>{a.name} <small className="meta">({a.weight}점)</small></span>
                  <div className="univ-area-track" role="img" aria-label={`${a.name} ${v == null ? "데이터 부족" : `${v}점`}`}>
                    {v != null && <div className="univ-area-bar" style={{ width: `${v}%` }} />}
                  </div>
                  <b>{v == null ? "데이터 부족" : v}</b>
                </div>
              );
            })}
          </div>

          <details className="univ-cmp-how" open>
            <summary>적용된 지표·가중치·원본 값</summary>
            <div className="nm-table-wrap">
              <table className="univ-year-table">
                <thead><tr><th>지표</th><th>가중치</th><th>원본 값</th><th>지표 순위</th><th>지표 점수</th><th>기준 연도·출처</th></tr></thead>
                <tbody>
                  {Object.entries(e.indicators || {}).map(([code, x]) => (
                    <tr key={code}>
                      <td>{x.name}<div className="meta" style={{ fontSize: 11 }}>{x.direction === "lower" ? "낮을수록 높은 점수" : "높을수록 높은 점수"}</div></td>
                      <td>{x.weight}점</td>
                      <td>{x.value == null ? "자료 없음" : `${Number(x.value).toLocaleString()}${x.unit}`}</td>
                      <td>{x.rank ? `${x.rank}/${x.n}` : "—"}</td>
                      <td>{x.score == null ? "계산 안 함" : x.score}</td>
                      <td>{x.base_year}년 · {x.source}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>적용된 가중치 {e.weight_coverage}점 / 100점 — 자료가 없는 지표는 0점이 아니라 계산에서 빠집니다.</p>
          </details>
        </>
      )}
    </section>
  ));
}
