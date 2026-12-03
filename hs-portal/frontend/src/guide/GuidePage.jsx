// 이용 안내(/guide) — 누구나(비로그인 포함) 본다(첫 이용자 UX 2026-12).
// 이렇게 이용해요(누구에게나 세 갈래) · 메뉴별로 하는 일 · 자주 묻는 질문 · 홈 길잡이 다시 보기.
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useSeo } from "../seo";
import { FaqList, Flow, GuideSection, MenuGuide } from "./Guide";
import { FAQ, HOME_PATHS, MENU_GUIDE } from "./content";
import { ORDER, resetHomeGuide, useBoardOn } from "./HomeGuide";

// 메뉴 설명 줄 ↔ 관리자가 내려 둘 수 있는 상단 메뉴 키(App.jsx navOn 과 같다)
const NAV_KEY = { "/search": "search", "/events": "events", "/special": "special", "/interviews": "interviews", "/quiz": "quiz", "/notices": "notices" };

export default function GuidePage() {
  useSeo({ title: "이용 안내", description: "우리동네 직업계고에서 학교를 찾고 비교하고, 설명회 신청·문의까지 하는 방법을 안내합니다.", path: "/guide" });
  const { user } = useAuth();
  const navigate = useNavigate();
  const boardOn = useBoardOn(user);

  // 헤더에 없는 메뉴는 설명에서도 뺀다(관리자가 내려 둔 메뉴, 공개 전 숏츠).
  const [nav, setNav] = useState({});
  const [shortsOn, setShortsOn] = useState(false);
  useEffect(() => {
    api.navVisibility().then(setNav).catch(() => setNav({}));
    api.videosVisibility().then((r) => setShortsOn(!!r.public)).catch(() => setShortsOn(false));
  }, []);
  const isAdmin = user?.role === "admin";
  const rows = MENU_GUIDE.filter((r) => {
    if (r.to === "/shorts") return shortsOn || isAdmin;
    const k = NAV_KEY[r.to];
    return !k || nav[k] !== false || isAdmin;
  });

  const replay = () => {
    resetHomeGuide(user?.id);
    navigate("/");
    window.scrollTo(0, 0);
  };

  return (
    <div className="wrap" style={{ padding: "34px 0 60px" }}>
      <div className="g-page">
        <span className="label">이용 안내</span>
        <h1 style={{ fontSize: 26, margin: "8px 0 6px" }}>우리동네 직업계고, 이렇게 써요</h1>
        <p style={{ color: "var(--steel)", fontSize: 14.5, margin: "0 0 20px", lineHeight: 1.7 }}>
          전국 직업계고(특성화고·마이스터고)를 찾아보고, 비교하고, 학교설명회 신청과 문의까지 하는 곳이에요.
          학교 찾기·비교·학교 일정은 로그인 없이도 볼 수 있어요.
        </p>

        <GuideSection title="이렇게 이용해요">
          {ORDER.map((k) => {
            const p = HOME_PATHS[k];
            const steps = [...p.steps, ...(k === "high" && boardOn ? [p.board] : [])]
              .filter((s) => !(user && s.to === "/login"));
            return (
              <div key={k} style={{ marginBottom: 14 }}>
                <h3 style={{ fontSize: 15.5, margin: "0 0 8px" }}>{p.label}</h3>
                <Flow items={steps} label={`${p.label} 이용 순서`} />
                {p.note && <p style={{ margin: 0, fontSize: 13.5, color: "var(--steel)", lineHeight: 1.65 }}>{p.note}</p>}
              </div>
            );
          })}
        </GuideSection>

        <GuideSection title="메뉴별로 하는 일"><MenuGuide rows={rows} /></GuideSection>
        <GuideSection title="자주 묻는 질문"><FaqList items={FAQ} /></GuideSection>

        <GuideSection title="길잡이 다시 보기">
          <p>홈 화면의 '처음 오셨나요?' 길잡이를 다시 펼쳐요. 고른 값은 이 기기에만 저장돼 있어요.</p>
          <div className="g-actions-row">
            <button type="button" className="g-btn g-primary" onClick={replay}>길잡이 다시 보기</button>
          </div>
        </GuideSection>
      </div>
    </div>
  );
}
