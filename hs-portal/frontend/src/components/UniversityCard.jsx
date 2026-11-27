import { useState } from "react";
import { Link } from "react-router-dom";
import { EvalBadge } from "./UniversityEval";

/* 대학 카드 · 로고 · 순위 배지.
 *
 * 세 가지를 한 카드 안에서도 칸을 나눠 그린다.
 *   · 대학 기본정보(로고·이름·유형·지역)
 *   · 공식 순위 — 출처·기준 연도를 늘 함께. 출처가 다르면 배지도 따로(합치지 않는다)
 *   · 우리 학교 진학 인원 — 학교가 직접 입력한 집계(순위와 다른 칸, 다른 색)
 * 서버는 이용 권한이 확인된 로고·순위만 보낸다. 없으면 대체 이미지와 '순위 정보 없음'. */

export function UniversityLogo({ university, size = 48 }) {
  const [broken, setBroken] = useState(false);
  const u = university || {};
  const style = { width: size, height: size, flex: `0 0 ${size}px` };
  if (u.logo_url && !broken) {
    return (
      <img className="univ-logo" src={u.logo_url} alt={`${u.name} 로고`} style={style}
        loading="lazy" onError={() => setBroken(true)} />
    );
  }
  // 로고가 없거나 깨지면 대학명 첫 글자로 된 대체 이미지.
  return (
    <span className="univ-logo univ-logo-fallback" style={{ ...style, fontSize: Math.round(size * 0.42) }}
      role="img" aria-label={`${u.name || "대학"} (로고 없음)`}>
      {u.logo_initial || (u.name || "?").slice(0, 1)}
    </span>
  );
}

export function RankingBadges({ rankings, compact = false }) {
  if (!rankings || rankings.length === 0) {
    return <p className="univ-rank-none">공식 순위 정보 없음</p>;
  }
  return (
    <ul className="univ-ranks">
      {rankings.map((r) => (
        <li key={r.id} className={`univ-rank univ-rank-${r.scope}`}>
          <div className="univ-rank-main">
            <span className="univ-rank-scope">{r.scope_label} 대학 순위{r.field !== "overall" ? ` · ${r.field_name}` : ""}</span>
            <b>{r.rank_text}{/^\d|=|T/i.test(r.rank_text) && !/위$/.test(r.rank_text) ? "위" : ""}</b>
            {r.is_tied && <span className="univ-rank-tag">공동</span>}
            {r.percentile_label && <span className="univ-rank-pct">{r.percentile_label}</span>}
          </div>
          <div className="univ-rank-src">
            {r.base_year}년 기준 · {r.source?.attribution || r.source?.provider}
            {r.total_ranked && !compact ? ` · 평가 대상 ${r.total_ranked.toLocaleString()}개교` : ""}
          </div>
        </li>
      ))}
    </ul>
  );
}

export default function UniversityCard({ card, schoolId, yearLabel }) {
  const u = card.university;
  const a = card.admission;
  const to = u.id ? `/universities/${u.id}${schoolId ? `?school=${schoolId}` : ""}` : null;
  const head = (
    <div className="univ-card-head">
      <UniversityLogo university={u} />
      <div style={{ minWidth: 0 }}>
        <h3 className="univ-card-name">{u.name}</h3>
        <div className="univ-card-meta">
          {[u.university_type_label, u.region_label, u.founding_type].filter(Boolean).join(" · ")}
        </div>
      </div>
    </div>
  );
  return (
    <article className="univ-card">
      {to ? <Link to={to} className="univ-card-link">{head}</Link> : head}

      <div className="univ-card-block">
        <div className="univ-card-label">공식 순위</div>
        {card.linked ? <RankingBadges rankings={card.rankings} compact />
          : <p className="univ-rank-none">대학 정보가 연결되지 않아 순위를 표시하지 않습니다.</p>}
      </div>

      {card.evaluation && <div className="univ-card-block"><EvalBadge e={card.evaluation} compact /></div>}

      <div className="univ-card-block univ-card-school">
        <div className="univ-card-label">우리 학교 진학 {yearLabel ? `· ${yearLabel}` : ""}</div>
        <div className="univ-card-count">{a.masked ? "소수 인원" : `${a.count.toLocaleString()}명`}</div>
        <ul className="univ-card-depts">
          {a.departments.slice(0, 4).map((d) => (
            <li key={d.name}><span>{d.name}</span><span>{d.masked ? "소수" : `${d.count}명`}</span></li>
          ))}
          {a.departments.length > 4 && <li className="univ-card-more">외 {a.departments.length - 4}개 학과</li>}
        </ul>
      </div>

      <div className="univ-card-foot">
        {to && <Link to={to} className="btn btn-ghost btn-sm">대학 정보</Link>}
        {u.homepage && (
          <a className="btn btn-ghost btn-sm" href={u.homepage} target="_blank" rel="noreferrer">
            홈페이지 ↗
          </a>
        )}
      </div>
    </article>
  );
}
