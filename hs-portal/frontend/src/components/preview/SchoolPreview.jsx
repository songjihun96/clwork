import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import Icon from "../../Icon";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { pv } from "../../previewApi";
import { PlanBadge } from "../SchoolCard";
import { heroArt } from "../../heroArt";
import { IS_DEV_SITE } from "../../devsite";
import "../../preview.css";
import PublicInfo, { Preparing, PREP } from "./PublicInfo";
import PublicNews from "./PublicNews";
import PublicQA from "./PublicQA";
import PublicStories from "./PublicStories";
import PublicVideos from "./PublicVideos";
import PublicSessions from "./PublicSessions";
import PublicTest, { testableDepts } from "./PublicTest";
import PublicLibrary from "./PublicLibrary";
import PublicNotices from "./PublicNotices";
import SeniorArea from "./SeniorArea";

// 휴대폰에서 메뉴를 3칸 버튼 판으로 보일 때 쓰는 짧은 이름(옆으로 넘기지 않아도 다 보이게).
const SHORT = { qa: "문의하기", video: "학교 영상", session: "설명회", test: "학과 테스트", notice: "공지사항" };

/** 학교 미리보기(2026-11-30, 12-01 최종판) = 우동직 학교 상세 페이지(/schools/:id).
 *  우동직 학교 검색 → 학교 클릭으로 들어온다. 카톡 공유는 ?from=share 로 따로 센다(같은 사람 하루 1번).
 *  학교 플랜(무료·베이직·프리미엄)에 없는 탭·칸은 잠김 표시 없이 숨긴다(b.f, 명세서 1-1장).
 *  비어 있는 탭·칸도 "비어 있음"을 보여 주지 않고 숨긴다. */
export default function SchoolPreview({ schoolId, onLoaded, dedicated = false }) {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const [school, setSchool] = useState(null);
  const [b, setB] = useState(null);
  const [error, setError] = useState("");
  // 학과·설명회를 다른 탭에서 열 때 넘기는 값(예: 학과 칩 → 학교 정보의 그 학과 펼치기)
  const [focus, setFocus] = useState({});
  const [showAllDepts, setShowAllDepts] = useState(false);

  const load = useCallback(() => {
    api.school(schoolId).then((d) => { setSchool(d); onLoaded && onLoaded(d); }).catch((e) => setError(e.message));
    pv.bundle(schoolId).then(setB).catch(() => setB(null));
  }, [schoolId, user?.id]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  // 조회수(우동직 기존)와 미리보기 유입은 화면을 열 때 한 번만.
  useEffect(() => {
    if (IS_DEV_SITE) return;
    api.countSchoolView(schoolId).catch(() => {});
    const from = params.get("from");
    // 앱 안에서 넘어왔으면(검색·일정·즐겨찾기) 우동직 유입, 주소로 바로 들어왔으면 직접.
    // 전용 주소(/s/슬러그, 명세서 1-3장)로 들어오면 link 로 따로 센다.
    const source = dedicated ? "link" : from || (location.key !== "default" ? "udj" : "direct");
    pv.hit(schoolId, "visit", source).catch(() => {});
  }, [schoolId]);   // eslint-disable-line react-hooks/exhaustive-deps

  const tab = params.get("tab") || "info";
  const go = (t, f = {}) => {
    setFocus(f);
    const next = new URLSearchParams(params);
    if (t === "info") next.delete("tab"); else next.set("tab", t);
    next.delete("event");
    // 탭을 바꿔도 '뒤로' 기록을 쌓지 않는다 — 뒤로를 한 번 누르면 검색·즐겨찾기로 바로 돌아가게.
    setParams(next, { replace: true });
    window.scrollTo({ top: Math.min(window.scrollY, document.getElementById("pv-tabs")?.offsetTop - 70 || 0), behavior: "smooth" });
  };

  const tabs = useMemo(() => {
    if (!school || !b) return { list: [] };
    const upcoming = b.sessions.filter((s) => s.state !== "past");
    // 영상 칸은 베이직부터. 무료 학교는 우동직 학교 정보에 넣은 유튜브 영상을 그대로 보인다(원래 무료).
    const videos = b.f.content ? b.videos : (school.youtube_videos || []);
    const list = [
      ["info", "학교 정보", true],
      ["news", "학교 소식", b.press_count > 0],
      ["qa", "학교·학과에 문의하기", true],
      // 2026-12-03 사용자 "준비 중으로 보이기": 플랜에 켜진 칸은 학교가 아직 입력하지 않았어도 탭을 보이고,
      // 누르면 '준비 중' 안내를 띄운다(전에는 빈 칸을 숨겼다 — 대표 점검 3-4).
      ["story", "선배 이야기", b.f.story],
      ["video", "우리학교 영상", b.f.content || videos.length > 0],
      ["session", "학교설명회", b.f.session],
      // 2026-12-05 사용자 "학과찾기 빠졌어": 학과가 둘 이상이면 탭은 늘 보이고, 테스트 계열이 덜 채워졌으면 '준비 중'.
      ["test", "학과 찾기 테스트", b.f.content],
      ["lib", "자료실", b.f.content],
      // 2026-12-03 사용자 "자료실 탭 오른쪽에 학교공지사항 탭"
      ["notice", "학교 공지사항", b.f.content],
    ].filter((x) => x[2]);
    const empty = { story: b.stories.length === 0, video: videos.length === 0,
                    session: b.sessions.length === 0, lib: b.library.length === 0,
                    notice: (b.notices || []).length === 0,
                    test: testableDepts(b.depts).length < 2 };
    // 재학생·졸업생 탭은 공용 아이디가 있고 공개된 선배 이야기가 1편 이상일 때만(대표 점검 3-3).
    // 아이디만 있고 글이 없으면 탭 대신 아래에 작은 로그인 입구만 둔다. 아이디가 없으면 입구도 없다.
    if (b.f.story && b.senior_account && b.stories.length > 0) list.push(["senior", "재학생·졸업생", true]);
    const seniorEntry = b.f.story && b.senior_account && b.stories.length === 0;
    return { list, upcoming, seniorEntry, empty };
  }, [school, b]);

  // 휴대폰에서 탭 줄이 옆으로 넘칠 때 고른 탭이 보이게(가로로만 움직인다).
  useEffect(() => {
    const bar = document.getElementById("pv-tabs");
    const el = bar?.querySelector(".tab.active");
    if (bar && el) bar.scrollLeft = el.offsetLeft - bar.clientWidth / 2 + el.clientWidth / 2;
  }, [tab, b]);

  if (error) return <div className="notice notice-error">{error}</div>;
  if (!school || !b) return <div className="empty"><p>불러오는 중…</p></div>;

  const isStudent = user?.role === "student";
  const toggleFav = async () => {
    if (school.is_favorite) await api.removeFavorite(school.id);
    else { await api.addFavorite(school.id); pv.act(school.id); }
    load();
  };
  const active = tabs.list.some(([k]) => k === tab) || (tab === "senior" && tabs.seniorEntry) ? tab : "info";
  const heroDepts = b.depts.map((d) => d.name);
  // 개선안: 학과가 많으면 머리 부분이 화면을 다 덮는다 → 6개까지 보이고 나머지는 펼치기
  const DEPT_SHOW = 6;
  const shownDepts = showAllDepts ? heroDepts : heroDepts.slice(0, DEPT_SHOW);

  const heroInner = (
    <>
      <div style={{ display: "flex", gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
        <span className="hero-chip"><span className="msi" style={{ fontSize: 14 }}>location_on</span>{school.region}</span>
        <span className="hero-chip on-accent">{school.category}</span>
        <PlanBadge plan={school.plan} visible={user?.role === "admin" || user?.role === "school"} />
      </div>
      <h2>{school.name}</h2>
      <p>{school.address}</p>
      {heroDepts.length > 0 && (
        <div className="pv-hero-depts" aria-label="개설 학과">
          {shownDepts.map((d) => (
            <button key={d} onClick={() => go("info", { dept: d })} title={`${d} 자세히 보기`}>{d} ›</button>
          ))}
          {heroDepts.length > DEPT_SHOW && (
            <button type="button" className="pv-dept-more" aria-expanded={showAllDepts}
              onClick={() => setShowAllDepts((v) => !v)}>
              {showAllDepts ? "접기" : `+${heroDepts.length - DEPT_SHOW}개 학과`}
            </button>
          )}
        </div>
      )}
      {/* 설명회 신청·문의 버튼은 두지 않는다(12/1 대표 결정 — 탭으로 들어간다). */}
      <div className="hero-actions">
        {school.website && (
          <a className="btn btn-sm hero-action" href={school.website} target="_blank" rel="noreferrer">
            학교 홈페이지 <span className="msi" style={{ fontSize: 15 }}>open_in_new</span>
          </a>
        )}
        {isStudent && (
          <button className="btn btn-sm hero-action" onClick={toggleFav}>
            <Icon name="star" size={16} filled={!!school.is_favorite} className="icon-before" />
            {school.is_favorite ? "즐겨찾기 해제" : "즐겨찾기"}
          </button>
        )}
      </div>
    </>
  );

  const common = { school, b, go, focus, reload: load };

  return (
    <>
      {school.hero_image ? (
        <div className="detail-hero-photo" style={{ backgroundImage: `url(${school.hero_image})` }}>
          <div className="detail-hero-photo-body"><div style={{ color: "#fff", minWidth: 0 }}>{heroInner}</div></div>
        </div>
      ) : (() => {
        // 사진이 없으면 계열별 기본 그림(대표 점검 3-7)
        const art = heroArt(b.depts, school.category);
        return (
          <div className="detail-hero-art" style={{ background: `linear-gradient(135deg, ${art.from} 0%, ${art.to} 100%)` }}>
            <div className="art" aria-hidden="true">
              {art.icons.map((ic, i) => <span key={i} className={`msi a${i + 1}`}>{ic}</span>)}
            </div>
            <div className="detail-hero-photo-body"><div style={{ color: "#fff", minWidth: 0 }}>{heroInner}</div></div>
          </div>
        );
      })()}

      <div className="tabs pv-tabs" id="pv-tabs" role="tablist" aria-label="학교 미리보기">
        {tabs.list.map(([k, name], i) => (
          <span key={k} style={{ display: "contents" }}>
            {k === "senior" && <span className="pv-sep" aria-hidden="true" />}
            <button role="tab" aria-selected={active === k} className={`tab ${active === k ? "active" : ""}`}
              onClick={() => go(k)}>
              <span className="pv-tab-long">{name}</span>
              <span className="pv-tab-short" aria-hidden="true">{SHORT[k] || name}</span>
            </button>
          </span>
        ))}
      </div>

      <div className="pv-body">
        {tabs.empty?.[active] ? <Preparing {...PREP[active]} go={go} /> : <>
        {active === "info" && <PublicInfo {...common} />}
        {active === "news" && <PublicNews {...common} />}
        {active === "qa" && <PublicQA {...common} />}
        {active === "story" && <PublicStories {...common} />}
        {active === "video" && <PublicVideos {...common} />}
        {active === "session" && <PublicSessions {...common} />}
        {active === "test" && <PublicTest {...common} />}
        {active === "lib" && <PublicLibrary {...common} />}
        {active === "notice" && <PublicNotices {...common} />}
        {active === "senior" && <SeniorArea {...common} />}
        </>}
      </div>
      {tabs.seniorEntry && active !== "senior" && (
        <p className="pv-senior-entry">
          {school.name} 재학생·졸업생이신가요? <button className="linklike" onClick={() => go("senior")}>학교 공용 아이디로 선배 이야기 쓰기 ›</button>
        </p>
      )}
    </>
  );
}

/** 로그인 화면으로 보냈다가 이 탭으로 돌아오는 주소. */
export function loginHref(tab, extra = "") {
  const here = `${window.location.pathname}?tab=${tab}${extra}`;
  return `/login?next=${encodeURIComponent(here)}`;
}
