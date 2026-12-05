// 홈 첫 화면 시안 D·E·F(2026-12-04, 개발 서버 전용 비교용). 홈 주소에 ?v=d / ?v=e / ?v=f 를 붙이면 바뀐다.
// 모두 지금 있는 API·검색 주소만 쓴다(학교 검색 /api/schools, 지도용 /api/schools/map, 일정 /api/events).
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";

/** 학과 계열 키 → 아이콘(Material Symbols) */
export const FIELD_ICON = {
  it: "computer", electronic: "bolt", machine: "precision_manufacturing", construction: "construction",
  chemical: "science", design: "palette", fashion: "checkroom", food: "restaurant",
  business: "business_center", tourism: "flight", media: "movie", agri: "agriculture",
  health: "health_and_safety", edu: "translate",
};

const qs = (o) => {
  const p = new URLSearchParams(Object.entries(o).filter(([, v]) => v)).toString();
  return p ? `?${p}` : "";
};

// 조건에 맞는 학교는 클릭(조회) 많은 순 — 전체 누적, 같거나 0이면 가나다순(2026-12-05 강승구 요청).
const KO = new Intl.Collator("ko");
const byViews = (arr) => [...arr].sort((a, b) => (b.view_count || 0) - (a.view_count || 0) || KO.compare(a.name, b.name));

/* ---------------- D. 관심 분야 타일형 ---------------- */

export function HeroD({ meta }) {
  const navigate = useNavigate();
  const [region, setRegion] = useState("");
  const [counts, setCounts] = useState({});
  const fields = meta.dept_fields || [];
  // 계열마다 학교 수(지역을 바꾸면 다시 센다). 결과 수만 받는다(size=1).
  useEffect(() => {
    if (!fields.length) return undefined;
    let alive = true;
    setCounts({});
    Promise.all(fields.map((f) => api.schools({ dept_field: f.key, region, size: 1 })
      .then((d) => [f.key, d.total]).catch(() => [f.key, null])))
      .then((pairs) => { if (alive) setCounts(Object.fromEntries(pairs)); });
    return () => { alive = false; };
  }, [region, fields.length]);   // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section className="wrap vd-hero" aria-labelledby="vd-title">
      <div className="vd-head">
        <div>
          <h1 id="vd-title" className="home-title">무엇을 배우고 싶나요?</h1>
          <p className="home-lead">관심 분야를 누르면 그 학과가 있는 직업계고를 모아 보여 드려요.</p>
        </div>
        <div className="vd-region">
          <label htmlFor="vd-region">지역</label>
          <select id="vd-region" className="select" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">전국</option>
            {(meta.regions || []).map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>
      </div>
      <ul className="vd-tiles">
        {fields.map((f) => (
          <li key={f.key}>
            <Link to={`/search${qs({ dept_field: f.key, region })}`} className="vd-tile">
              <span className="msi" aria-hidden="true">{FIELD_ICON[f.key] || "school"}</span>
              <span className="vd-tile-name">{f.label}</span>
              <span className="vd-tile-count">{counts[f.key] == null ? " " : `${counts[f.key]}곳`}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="vd-foot">
        <span>잘 모르겠다면</span>
        <Link to="/quiz" className="home-more">진로 테스트로 찾기 <span aria-hidden="true">→</span></Link>
        <span aria-hidden="true" className="vd-dot">·</span>
        <button type="button" className="g-text-btn" onClick={() => navigate("/search")}>학교 이름으로 찾기</button>
      </div>
    </section>
  );
}

/* ---------------- E. 질문 길잡이형 ---------------- */
function Chip({ on, onClick, children }) {
  return <button type="button" className={`ve-chip${on ? " on" : ""}`} aria-pressed={on} onClick={onClick}>{children}</button>;
}
const TOP_REGIONS = ["서울", "경기", "인천", "부산"];
const TOP_FIELDS = ["it", "design", "food", "machine", "business", "media"];

export function HeroE({ meta }) {
  const [region, setRegion] = useState("");
  const [field, setField] = useState("");
  const [dorm, setDorm] = useState("any"); // any | need
  const [allRegions, setAllRegions] = useState(false);
  const [allFields, setAllFields] = useState(false);
  const [list, setList] = useState(null);

  // 지도용 목록은 기숙사 여부까지 담고 있어 한 번에 센다(검색 화면에는 기숙사 조건이 없다).
  useEffect(() => {
    let alive = true;
    setList(null);
    api.schoolsForMap({ region, dept_field: field })
      .then((d) => { if (alive) setList(Array.isArray(d) ? d : []); })
      .catch(() => { if (alive) setList([]); });
    return () => { alive = false; };
  }, [region, field]);

  const matched = useMemo(() => byViews((list || []).filter((s) => dorm !== "need" || s.dormitory === true)), [list, dorm]);
  const regions = meta.regions || [];
  const fields = meta.dept_fields || [];
  const shownRegions = allRegions ? regions : regions.filter((r) => TOP_REGIONS.includes(r));
  const shownFields = allFields ? fields : fields.filter((f) => TOP_FIELDS.includes(f.key));
  const fieldLabel = (fields.find((f) => f.key === field) || {}).label;
  const summary = [region || "전국", fieldLabel || "모든 분야", dorm === "need" ? "기숙사 있음" : null].filter(Boolean).join(" · ");

  return (
    <section className="wrap ve-hero" aria-labelledby="ve-title">
      <h1 id="ve-title" className="home-title">세 가지만 고르면<br />나에게 맞는 학교를 찾아 드려요</h1>
      <div className="ve-grid">
        <div className="ve-qs">
          <fieldset className="ve-q">
            <legend><span className="ve-n">1</span> 어디에 살고 있나요?</legend>
            <div className="ve-chips">
              <Chip on={!region} onClick={() => setRegion("")}>전국</Chip>
              {shownRegions.map((r) => <Chip key={r} on={region === r} onClick={() => setRegion(r)}>{r}</Chip>)}
              {!allRegions && region && !TOP_REGIONS.includes(region) && <Chip on onClick={() => {}}>{region}</Chip>}
              <button type="button" className="g-text-btn" onClick={() => setAllRegions((v) => !v)} aria-expanded={allRegions}>
                {allRegions ? "접기" : `다른 지역 +${regions.length - TOP_REGIONS.length}`}
              </button>
            </div>
          </fieldset>
          <fieldset className="ve-q">
            <legend><span className="ve-n">2</span> 어떤 분야에 관심이 있나요?</legend>
            <div className="ve-chips">
              <Chip on={!field} onClick={() => setField("")}>아직 모르겠어요</Chip>
              {shownFields.map((f) => (
                <Chip key={f.key} on={field === f.key} onClick={() => setField(f.key)}>
                  <span className="msi" aria-hidden="true">{FIELD_ICON[f.key]}</span>{f.label}
                </Chip>
              ))}
              <button type="button" className="g-text-btn" onClick={() => setAllFields((v) => !v)} aria-expanded={allFields}>
                {allFields ? "접기" : `더 보기 +${fields.length - TOP_FIELDS.length}`}
              </button>
            </div>
          </fieldset>
          <fieldset className="ve-q">
            <legend><span className="ve-n">3</span> 기숙사가 필요한가요?</legend>
            <div className="ve-chips">
              <Chip on={dorm === "any"} onClick={() => setDorm("any")}>상관 없어요</Chip>
              <Chip on={dorm === "need"} onClick={() => setDorm("need")}>필요해요</Chip>
            </div>
          </fieldset>
        </div>

        <aside className="ve-result" aria-live="polite">
          <span className="ve-result-label">조건에 맞는 학교</span>
          <span className="ve-result-num">{list == null ? "…" : matched.length.toLocaleString()}<small>곳</small></span>
          <span className="ve-result-sum">{summary}</span>
          {list != null && matched.length > 0 && (
            <ul className="ve-result-list">
              {matched.slice(0, 4).map((s) => (
                <li key={s.id}><Link to={`/schools/${s.id}?from=udj`}>{s.name}<small>{s.region}</small></Link></li>
              ))}
            </ul>
          )}
          {list != null && matched.length === 0 && (
            <p className="ve-result-empty">조건을 하나 풀어 보세요. 지역을 '전국'으로 바꾸면 더 많이 나와요.</p>
          )}
          <Link to={`/search${qs({ region, dept_field: field })}`} className="btn btn-signal ve-result-btn">
            학교 모두 보기 <span aria-hidden="true">→</span>
          </Link>
          {dorm === "need" && <small className="ve-result-note">검색 화면에서는 학교 카드의 '기숙사'로 확인할 수 있어요.</small>}
        </aside>
      </div>
    </section>
  );
}

/* ---------------- F. 입시 달력형 ---------------- */
// 보통 이 무렵 — 지역·학교마다 다르다(정확한 날짜는 시·도 교육청·학교 공고). months 는 해당 달(1~12).
const STAGES = [
  { key: "info", label: "학교 설명회·입학 상담", months: [9, 10], to: "/events" },
  { key: "meister", label: "마이스터고 원서 접수", months: [10], to: "/search?category=%EB%A7%88%EC%9D%B4%EC%8A%A4%ED%84%B0%EA%B3%A0" },
  { key: "special", label: "특성화고 특별전형", months: [10, 11], to: "/search?category=%ED%8A%B9%EC%84%B1%ED%99%94%EA%B3%A0" },
  { key: "general", label: "특성화고 일반전형", months: [11, 12], to: "/search?category=%ED%8A%B9%EC%84%B1%ED%99%94%EA%B3%A0" },
  { key: "result", label: "합격 발표", months: [12], to: "/notices" },
  { key: "extra", label: "추가 모집", months: [1, 2], to: "/search" },
];
const TODO = {
  9: ["관심 학교 설명회 날짜 확인하기", "진로 테스트로 계열 정하기"],
  10: ["마이스터고 원서 접수 기간 확인하기", "설명회·입학 상담 다녀오기"],
  11: ["특별전형·일반전형 원서 준비하기", "학교 2~3곳 나란히 비교하기"],
  12: ["일반전형 원서 마감일 다시 확인하기", "합격 발표 날짜 확인하기", "추가 모집 학교 미리 살펴보기"],
  1: ["추가 모집 학교 확인하기"], 2: ["추가 모집 학교 확인하기", "입학 전 학교 공지 확인하기"],
};

export function HeroF({ meta }) {
  const now = new Date();
  const month = now.getMonth() + 1;
  const [region, setRegion] = useState("");
  const [events, setEvents] = useState(null);
  useEffect(() => {
    api.allEvents({ scope: "upcoming", region }).then((d) => setEvents(Array.isArray(d) ? d : [])).catch(() => setEvents([]));
  }, [region]);
  const todo = TODO[month] || ["관심 학교 둘러보기", "진로 테스트 해 보기"];
  const admissionYear = month >= 3 ? now.getFullYear() + 1 : now.getFullYear();

  return (
    <section className="wrap vf-hero" aria-labelledby="vf-title">
      <div className="vf-head">
        <h1 id="vf-title" className="home-title">{admissionYear}학년도 직업계고 입학,<br />지금 할 일을 알려 드려요</h1>
        <div className="vd-region">
          <label htmlFor="vf-region">지역</label>
          <select id="vf-region" className="select" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">전국</option>
            {(meta.regions || []).map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>
      </div>

      <ol className="vf-steps" aria-label="입시 단계(보통 이 무렵)">
        {STAGES.map((s) => {
          const on = s.months.includes(month);
          return (
            <li key={s.key} className={on ? "on" : ""}>
              <Link to={s.to}>
                <span className="vf-when">{s.months.length > 1 ? `${s.months[0]}~${s.months[s.months.length - 1]}월` : `${s.months[0]}월`}{on && <b> · 지금</b>}</span>
                <span className="vf-what">{s.label}</span>
              </Link>
            </li>
          );
        })}
      </ol>
      <p className="vf-note">단계·시기는 보통 이 무렵이에요. 지역·학교마다 달라서 정확한 날짜는 시·도 교육청과 학교 공고를 꼭 확인하세요.</p>

      <div className="vf-cards">
        <div className="vf-card">
          <h2>{month}월에 할 일</h2>
          <ul className="vf-todo">
            {todo.map((t) => <li key={t}><span className="msi" aria-hidden="true">check_circle</span>{t}</li>)}
          </ul>
          <Link to={`/search${qs({ region })}`} className="btn btn-signal">{region || "전국"} 학교 찾기</Link>
        </div>
        <div className="vf-card">
          <h2>다가오는 설명회·행사</h2>
          {events == null ? <p className="vf-empty">불러오는 중…</p>
            : events.length === 0 ? (
              <div className="vf-empty">
                <p>{region || "전국"}에 아직 올라온 학교 일정이 없어요.</p>
                <Link to="/special" className="home-more">온라인 직업계고 설명회 보기 <span aria-hidden="true">→</span></Link>
              </div>
            ) : (
              <ul className="home-events vf-events">
                {events.slice(0, 3).map((e) => (
                  <li key={e.id}><Link to={`/schools/${e.school_id}?event=${e.id}`}>
                    <span className="home-ev-body"><span className="home-ev-title">{e.title}</span>
                      <span className="home-ev-meta">{e.school_name} · {e.start_date}</span></span>
                  </Link></li>
                ))}
              </ul>
            )}
        </div>
      </div>
    </section>
  );
}

/* ---------------- G. 기본 + E 병합 ---------------- */
// 왼쪽: 기본 시안의 제목·소개·학교 이름 검색·신뢰 줄 + E 의 질문 3개(셀렉트 대신 버튼).
// 오른쪽: 아무것도 안 고르면 '이번 달 많이 찾아본 학교', 하나라도 고르면 '조건에 맞는 학교 N곳'으로 바뀐다.
export function HeroG({ meta, top5 = [], guide = null }) {
  const navigate = useNavigate();
  const [region, setRegion] = useState("");
  const [field, setField] = useState("");
  const [dorm, setDorm] = useState("any");
  const [allRegions, setAllRegions] = useState(false);
  const [allFields, setAllFields] = useState(false);
  const [name, setName] = useState("");
  const [list, setList] = useState(null);
  const picked = Boolean(region || field || dorm === "need");

  useEffect(() => {
    if (!picked) return undefined;
    let alive = true;
    setList(null);
    api.schoolsForMap({ region, dept_field: field })
      .then((d) => { if (alive) setList(Array.isArray(d) ? d : []); })
      .catch(() => { if (alive) setList([]); });
    return () => { alive = false; };
  }, [region, field, picked]);

  const matched = useMemo(() => byViews((list || []).filter((s) => dorm !== "need" || s.dormitory === true)), [list, dorm]);
  const regions = meta.regions || [];
  const fields = meta.dept_fields || [];
  const shownRegions = allRegions ? regions : regions.filter((r) => TOP_REGIONS.includes(r));
  const shownFields = allFields ? fields : fields.filter((f) => TOP_FIELDS.includes(f.key));
  const fieldLabel = (fields.find((f) => f.key === field) || {}).label;
  const summary = [region || "전국", fieldLabel || "모든 분야", dorm === "need" ? "기숙사 있음" : null].filter(Boolean).join(" · ");
  const total = picked ? (list == null ? null : matched.length) : meta.school_count;
  const reset = () => { setRegion(""); setField(""); setDorm("any"); };
  const submitName = (e) => {
    e.preventDefault();
    navigate(`/search${qs({ name: name.trim() })}`);
  };

  return (
    <section className="wrap vg-hero" aria-labelledby="vg-title">
      <div className="vg-main">
        <h1 id="vg-title" className="home-title">우리 동네 직업계고,<br />지역·학과로 바로 찾아요</h1>

        <div className="ve-qs vg-qs">
          <fieldset className="ve-q">
            <legend><span className="ve-n">1</span> 어디에 살고 있나요?</legend>
            <div className="ve-chips">
              <Chip on={!region} onClick={() => setRegion("")}>전국</Chip>
              {shownRegions.map((r) => <Chip key={r} on={region === r} onClick={() => setRegion(r)}>{r}</Chip>)}
              {!allRegions && region && !TOP_REGIONS.includes(region) && <Chip on onClick={() => {}}>{region}</Chip>}
              <button type="button" className="g-text-btn" onClick={() => setAllRegions((x) => !x)} aria-expanded={allRegions}>
                {allRegions ? "접기" : `다른 지역 +${regions.length - TOP_REGIONS.length}`}
              </button>
            </div>
          </fieldset>
          <fieldset className="ve-q">
            <legend><span className="ve-n">2</span> 어떤 분야에 관심이 있나요?</legend>
            <div className="ve-chips">
              <Chip on={!field} onClick={() => setField("")}>아직 모르겠어요</Chip>
              {shownFields.map((f) => (
                <Chip key={f.key} on={field === f.key} onClick={() => setField(f.key)}>
                  <span className="msi" aria-hidden="true">{FIELD_ICON[f.key]}</span>{f.label}
                </Chip>
              ))}
              {!allFields && field && !TOP_FIELDS.includes(field) && (
                <Chip on onClick={() => {}}><span className="msi" aria-hidden="true">{FIELD_ICON[field]}</span>{fieldLabel}</Chip>
              )}
              <button type="button" className="g-text-btn" onClick={() => setAllFields((x) => !x)} aria-expanded={allFields}>
                {allFields ? "접기" : `더 보기 +${fields.length - TOP_FIELDS.length}`}
              </button>
            </div>
          </fieldset>
          <fieldset className="ve-q">
            <legend><span className="ve-n">3</span> 기숙사가 필요한가요?</legend>
            <div className="ve-chips">
              <Chip on={dorm === "any"} onClick={() => setDorm("any")}>상관 없어요</Chip>
              <Chip on={dorm === "need"} onClick={() => setDorm("need")}>필요해요</Chip>
            </div>
          </fieldset>
        </div>
      </div>

      <div className="vg-extra">
        <form className="home-name vg-name" onSubmit={submitName} role="search">
          <label htmlFor="vg-name" className="home-name-label">학교 이름을 알고 있다면</label>
          <div className="home-name-row">
            <input id="vg-name" className="input" placeholder="예: 서울디자인고" value={name}
              onChange={(e) => setName(e.target.value)} enterKeyHint="search" />
            <button type="submit" className="btn btn-ghost">검색</button>
          </div>
        </form>

        {meta.school_count > 0 && (
          <p className="home-trust">
            <span className="msi" aria-hidden="true">verified</span>
            <span>전국 <b>{meta.school_count.toLocaleString()}</b>개교 · <b>{new Set(regions).size}</b>개 시·도 수록 — 나이스 교육정보 개방 포털 기준</span>
          </p>
        )}
        {guide}
      </div>

      <aside className={`vg-side${picked ? " is-picked" : ""}`} aria-live="polite">
        <div className="vg-count">
          <span className="ve-result-label">{picked ? "조건에 맞는 학교" : "지금 찾을 수 있는 학교"}</span>
          <span className="vg-num">{total == null ? "…" : total.toLocaleString()}<small>곳</small></span>
          <span className="ve-result-sum">{summary}</span>
        </div>

        {!picked && top5.length > 0 && (
          <div className="home-top5 vg-list">
            <h2>이번 달 많이 찾아본 학교</h2>
            <ol>
              {top5.map((s, i) => (
                <li key={s.id}>
                  <Link to={`/schools/${s.id}?from=udj`}>
                    <span className="home-rank" aria-hidden="true">{i + 1}</span>
                    <span className="home-top5-name">{s.name}</span>
                    <span className="home-top5-meta">{s.region} · {s.category}</span>
                  </Link>
                </li>
              ))}
            </ol>
          </div>
        )}

        {picked && list != null && matched.length > 0 && (
          <ul className="ve-result-list">
            {matched.slice(0, 5).map((s) => (
              <li key={s.id}><Link to={`/schools/${s.id}?from=udj`}>{s.name}<small>{s.region}</small></Link></li>
            ))}
          </ul>
        )}
        {picked && list != null && matched.length === 0 && (
          <p className="ve-result-empty">조건을 하나 풀어 보세요. 지역을 '전국'으로 바꾸면 더 많이 나와요.</p>
        )}

        <Link to={`/search${qs({ region, dept_field: field })}`} className="btn btn-signal ve-result-btn">
          {picked && total ? `${total.toLocaleString()}곳 모두 보기` : "전체 학교 보기"} <span aria-hidden="true">→</span>
        </Link>
        {picked && (
          <button type="button" className="g-text-btn vg-reset" onClick={reset}>조건 지우기</button>
        )}
        {dorm === "need" && <small className="ve-result-note">검색 화면에서는 학교 카드의 '기숙사'로 확인할 수 있어요.</small>}
      </aside>
    </section>
  );
}
