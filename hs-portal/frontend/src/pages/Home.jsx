import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useSeo } from "../seo";
import { categoryIcon } from "../categoryIcon";
import HomeGuide from "../guide/HomeGuide";
import "./home.css";
import "./home-variants.css";
import { HeroD, HeroE, HeroF, HeroG } from "./HomeVariants";
import { IS_DEV_SITE } from "../devsite";

const PLAN_BADGE = {
  premium: { label: "프리미엄", color: "var(--plan-premium)" },
};
const PERIODS = [["today", "오늘"], ["month", "이번 달"], ["year", "올해"]];
const KIND_LABEL = { briefing: "학교 설명회", admission: "참가 행사" };

/* 홈 개선안(2026-12, 개발 서버): 첫 화면에서 "무엇을 하는 곳인지·어떻게 찾는지·나는 어디로" 가
 * 스크롤 없이 보이게. 같은 랭킹을 세 번 보이던 사진 슬라이드·통계 칸은 정리하고,
 * 지역·계열 검색을 첫 검색 방법으로 올렸다. 쓰는 API·주소는 예전과 같다. */
export default function Home() {
  useSeo({ title: "", description: "전국 직업계고를 지역·계열로 검색하고, 학교 설명회와 참가 행사, 진로 적성 검사까지 한 곳에서.", path: "/" });
  const navigate = useNavigate();
  const { user } = useAuth();
  // 플랜 마크는 내부용(관리자·학교계정)에게만 보인다. 학생·비로그인에게는 '광고'처럼 보일 수 있어 숨긴다.
  const showPlanMark = user?.role === "admin" || user?.role === "school";
  const [meta, setMeta] = useState({ school_count: 0, regions: [], categories: [] });
  const [period, setPeriod] = useState("month");
  const [ranking, setRanking] = useState([]);
  const [rankingLoading, setRankingLoading] = useState(true);
  const [top5, setTop5] = useState([]);
  const [categories, setCategories] = useState([]);
  const [articles, setArticles] = useState([]);
  const [events, setEvents] = useState([]);
  const [notices, setNotices] = useState([]);
  const [region, setRegion] = useState("");
  const [category, setCategory] = useState("");
  const [name, setName] = useState("");

  useEffect(() => {
    api.meta().then(setMeta).catch(() => {});
    api.homeCategories().then(setCategories).catch(() => {});
    api.articles(8).then(setArticles).catch(() => {});
    api.allEvents({ scope: "upcoming" }).then((d) => setEvents(Array.isArray(d) ? d : [])).catch(() => setEvents([]));
    api.notices({}).then((d) => setNotices((d?.items || []).slice(0, 3))).catch(() => setNotices([]));
    // 히어로 옆 순위는 '이번 달' 고정(아래 목록의 기간 탭과 따로 움직인다)
    api.homeRanking("month", 5).then((d) => setTop5(d.items || [])).catch(() => setTop5([]));
  }, []);

  useEffect(() => {
    setRankingLoading(true);
    api.homeRanking(period, 10)
      .then((d) => setRanking(d.items || []))
      .catch(() => setRanking([]))
      .finally(() => setRankingLoading(false));
  }, [period]);

  const goSearch = (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    navigate(`/search${qs ? `?${qs}` : ""}`);
  };

  const submitFind = (e) => {
    e.preventDefault();
    goSearch({ ...(region ? { region } : {}), ...(category ? { category } : {}) });
  };
  const submitName = (e) => {
    e.preventDefault();
    goSearch(name.trim() ? { name: name.trim() } : {});
  };

  const regionCount = meta.regions?.length || 0;
  // 기본 홈은 G 시안(2026-12-05 운영 반영). 개발 서버에서만 ?v=base|d|e|f 로 다른 시안을 비교한다.
  const [sp] = useSearchParams();
  const v = (IS_DEV_SITE || import.meta.env.DEV ? sp.get("v") : "") || "g";
  const VARIANTS = [["g", "G 기본+E 합침(운영 홈)"], ["base", "예전 기본"], ["d", "D 관심 분야 타일"], ["e", "E 질문 길잡이"], ["f", "F 입시 달력"]];

  return (
    <div className="home">
      {(IS_DEV_SITE || import.meta.env.DEV) && (
        <nav className="wrap v-switch" aria-label="홈 시안 고르기">
          <span>시안 비교</span>
          {VARIANTS.map(([k, label]) => (
            <Link key={k} to={k === "g" ? "/" : `/?v=${k}`} className={v === k ? "on" : ""} aria-current={v === k ? "page" : undefined}>{label}</Link>
          ))}
        </nav>
      )}
      {v === "d" && <HeroD meta={meta} />}
      {v === "e" && <HeroE meta={meta} />}
      {v === "f" && <HeroF meta={meta} />}
      {/* G 는 길잡이(누구신가요)를 왼쪽 칸 이름 검색 아래에 둔다(2026-12-05: 맨 위는 애매하다는 사용자 의견) */}
      {v === "g" && <HeroG meta={meta} top5={top5} guide={<HomeGuide bare />} />}
      {v === "base" && <>
      {/* 1. 히어로 — 지역·계열로 찾기가 첫 검색, 학교 이름은 그 아래 보조 */}
      <section className="wrap home-hero">
        <div className="home-hero-main">
          <h1 className="home-title">우리 동네 직업계고,<br />지역·학과로 바로 찾아요</h1>
          <p className="home-lead">
            특성화고·마이스터고의 학과, 졸업 후 진로, 설명회 일정을 한곳에서 확인하세요.
          </p>

          <form className="home-find" onSubmit={submitFind} aria-label="지역·계열로 학교 찾기">
            <div className="home-find-field">
              <label htmlFor="hf-region">지역</label>
              <select id="hf-region" className="select" value={region} onChange={(e) => setRegion(e.target.value)}>
                <option value="">전국</option>
                {(meta.regions || []).map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </div>
            <div className="home-find-field">
              <label htmlFor="hf-cat">계열</label>
              <select id="hf-cat" className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">모든 계열</option>
                {(meta.categories || []).map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <button type="submit" className="btn btn-signal home-find-btn">
              <span className="msi" aria-hidden="true">search</span> 학교 찾기
            </button>
          </form>

          {/* 서버는 학교 이름(별칭 포함)으로만 찾는다 */}
          <form className="home-name" onSubmit={submitName} role="search">
            <label htmlFor="hf-name" className="home-name-label">학교 이름을 알고 있다면</label>
            <div className="home-name-row">
              <input id="hf-name" className="input" placeholder="예: 서울디자인고" value={name}
                onChange={(e) => setName(e.target.value)} enterKeyHint="search" />
              <button type="submit" className="btn btn-ghost">검색</button>
            </div>
          </form>

          {meta.school_count > 0 && (
            <p className="home-trust">
              <span className="msi" aria-hidden="true">verified</span>
              <span>전국 <b>{meta.school_count.toLocaleString()}</b>개교 · <b>{regionCount}</b>개 시·도 수록 — 나이스 교육정보 개방 포털 기준</span>
            </p>
          )}
        </div>

        {/* PC 전용: 큰 사진 슬라이드 대신 자동으로 넘어가지 않는 순위 목록 */}
        {top5.length > 0 && (
          <aside className="home-top5" aria-labelledby="top5-title">
            <h2 id="top5-title">이번 달 많이 찾아본 학교</h2>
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
            <Link to="/search" className="home-more">전체 학교 보기 <span aria-hidden="true">→</span></Link>
          </aside>
        )}
      </section>

      </>}

      {/* 2. 누구신가요 — 길잡이(고른 값은 이 브라우저에만). E 시안은 질문 카드가 이 역할을 한다. */}
      {v !== "e" && v !== "g" && <HomeGuide />}

      <div className="wrap home-sections">
        {/* 3. 계열별로 찾기 */}
        {v !== "g" && categories.length > 0 && (
          <section aria-labelledby="sec-cat">
            <SectionHead id="sec-cat" title="계열별로 찾기" desc="관심 있는 계열을 누르면 그 계열 학교만 모아 보여 드려요" />
            <div className="home-chips">
              {categories.map((c) => (
                <button key={c.category} type="button" className="home-chip"
                  onClick={() => goSearch({ category: c.category })}>
                  <span className="msi" aria-hidden="true">{categoryIcon(c.category)}</span>
                  {c.category}
                  <span className="home-chip-count">{c.count}</span>
                </button>
              ))}
            </div>
          </section>
        )}

        {/* 4. 다가오는 일정 — 일정이 없으면 섹션을 숨긴다 */}
        {events.length > 0 && (
          <section aria-labelledby="sec-ev">
            <SectionHead id="sec-ev" title="다가오는 학교 일정" desc="학교 설명회·참가 행사"
              right={<Link to="/events" className="home-more">일정 모두 보기 <span aria-hidden="true">→</span></Link>} />
            <ul className="home-events">
              {events.slice(0, 3).map((e) => {
                const d = String(e.start_date || "");
                return (
                  <li key={e.id}>
                    <Link to={`/schools/${e.school_id}?event=${e.id}`}>
                      <span className="home-ev-date" aria-hidden="true">
                        <b>{d.slice(8, 10)}</b><small>{Number(d.slice(5, 7)) || ""}월</small>
                      </span>
                      <span className="home-ev-body">
                        <span className="badge badge-cat">{KIND_LABEL[e.kind] || "일정"}</span>
                        <span className="home-ev-title">{e.title}</span>
                        <span className="home-ev-meta">{e.school_name} · {e.region} · {d}{e.start_time ? ` ${e.start_time}` : ""}</span>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {/* 5. 많이 찾아본 학교 — 카드 */}
        <section aria-labelledby="sec-rank">
          <SectionHead
            id="sec-rank"
            title="많이 찾아본 학교"
            desc="방문자가 많이 살펴본 특성화고·마이스터고"
            right={
              <div className="home-period" role="group" aria-label="기간">
                {PERIODS.map(([k, label]) => (
                  <button key={k} type="button" onClick={() => setPeriod(k)} aria-pressed={period === k}
                    className={`tab ${period === k ? "active" : ""}`}>{label}</button>
                ))}
              </div>
            }
          />
          {rankingLoading ? (
            <div className="empty"><p>불러오는 중…</p></div>
          ) : ranking.length === 0 ? (
            <div className="empty"><p>아직 집계된 조회 기록이 없어요. 학교를 둘러보면 순위가 쌓입니다.</p></div>
          ) : (
            <div className="home-cards">
              {ranking.slice(0, 8).map((s) => (
                <Link key={s.id} to={`/schools/${s.id}?from=udj`} className="home-card">
                  <div className="card-photo" style={s.hero_image ? { backgroundImage: `url(${s.hero_image})` } : undefined}>
                    {!s.hero_image && <span className="msi" aria-hidden="true">{categoryIcon(s.category)}</span>}
                    <span className="card-photo-badge">{s.category}</span>
                  </div>
                  <div className="home-card-body">
                    <span className="home-card-region">
                      <span className="msi" aria-hidden="true">location_on</span>{s.region}
                    </span>
                    <span className="home-card-name">
                      {s.name}
                      {showPlanMark && PLAN_BADGE[s.plan] && (
                        <span className="badge" style={{ background: PLAN_BADGE[s.plan].color, color: "#fff", marginLeft: 6 }}>
                          {PLAN_BADGE[s.plan].label}
                        </span>
                      )}
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* 6. 진로 테스트 */}
        <section className="home-quiz" aria-labelledby="sec-quiz">
          <div>
            <h2 id="sec-quiz">어떤 학과가 나에게 맞을까?</h2>
            <p>몇 가지 질문에 답하면 나에게 맞는 계열과 통학할 수 있는 학교를 찾아 드려요.</p>
          </div>
          <Link to="/quiz" className="btn btn-signal home-quiz-btn">진로 테스트 시작하기 <span aria-hidden="true">→</span></Link>
        </section>

        {/* 7. 학교 소식(특성화고신문) */}
        {articles.length > 0 && (
          <section aria-labelledby="sec-news">
            <SectionHead id="sec-news" title="학교 소식" desc="특성화고신문에 올라온 직업계고 소식" />
            <div className="home-news">
              {articles.map((a) => (
                <a key={a.id} href={a.url} target="_blank" rel="noreferrer" className="home-news-item">
                  {a.thumbnail ? (
                    <img src={a.thumbnail} alt="" loading="lazy" decoding="async" width="320" height="180" />
                  ) : (
                    <div className="home-news-ph"><span className="msi" aria-hidden="true">newspaper</span></div>
                  )}
                  <div className="home-news-body">
                    <span className="home-news-title">{a.title}</span>
                    <span className="label">특성화고신문 제공<span className="g-sr">(새 창)</span></span>
                  </div>
                </a>
              ))}
            </div>
          </section>
        )}

        {/* 8. 공지사항 */}
        {notices.length > 0 && (
          <section aria-labelledby="sec-notice">
            <SectionHead id="sec-notice" title="공지사항"
              right={<Link to="/notices" className="home-more">공지 모두 보기 <span aria-hidden="true">→</span></Link>} />
            <ul className="home-notices">
              {notices.map((n) => (
                <li key={n.id}>
                  <Link to={`/notices/${n.id}`}>
                    {n.is_important && <span className="badge badge-important">중요</span>}
                    <span className="home-notice-title">{n.title}</span>
                    <span className="home-notice-date">{String(n.published_at || "").slice(0, 10).replaceAll("-", ".")}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}

function SectionHead({ id, title, desc, right }) {
  return (
    <div className="home-sechead">
      <div>
        <h2 id={id}>{title}</h2>
        {desc && <p>{desc}</p>}
      </div>
      {right}
    </div>
  );
}
