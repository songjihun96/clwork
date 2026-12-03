// 처음 만들 때 고르는 디자이너 템플릿(첫 화면). 사진은 비워 두고 색·배치·문구 뼈대만 담았다.
import { PRESETS } from "./theme";
import { STYLE_DEFAULT } from "./blocks";

let n = 0;
const b = (type, props) => ({ type, props: { id: `${type}-${Date.now().toString(36)}-${++n}`, ...props } });
const s = (o) => ({ ...STYLE_DEFAULT, ...o });
const theme = (key) => PRESETS.find((p) => p.key === key).theme;
// 마감 시간 세기 블록이 처음부터 움직이게 한 달 뒤 18시로
const inMonth = () => { const d = new Date(Date.now() + 30 * 864e5); const p = (x) => String(x).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} 18:00`; };

export const TEMPLATES = [
  {
    key: "launch", name: "런칭형 — 코딩·IT", desc: "큰 그라데이션 배너, 숫자 강조, 커리큘럼 단계, 가격표, 마감 시간",
    theme: theme("modern"),
    data: () => ({ root: { props: { title: "홈" } }, content: [
      b("Hero", { variant: "center", eyebrow: "6주 완성 실전 과정", title: "코딩, 이번엔 ==끝까지== 해냅니다", subtitle: "현업 개발자가 처음부터 배포까지 함께 갑니다.\n매주 과제와 1:1 코드 리뷰.",
        buttonText: "커리큘럼 보기", buttonLink: "#curriculum", button2Text: "무료 강의 듣기", button2Link: "/catalog", height: "screen", style: s({ bg: "gradient", pad: "xl", width: "wide", align: "center" }) }),
      b("Stats", { look: "big", items: [{ value: "3,400명", label: "누적 수강생" }, { value: "4.9점", label: "평균 만족도" }, { value: "87%", label: "완강률" }], style: s({ width: "wide", align: "center", pad: "m" }) }),
      b("Features", { eyebrow: "WHY", title: "혼자 할 때 막히던 것들, ==다르게== 풉니다", cols: "3", look: "icons", items: [
        { icon: "🧭", title: "길을 잃지 않는 순서", body: "무엇을 왜 배우는지 매주 목표가 분명해요." },
        { icon: "🧑‍💻", title: "1:1 코드 리뷰", body: "제출한 과제마다 현업 기준으로 피드백." },
        { icon: "🚀", title: "내 서비스 배포", body: "수료할 때 내 이름으로 된 웹서비스가 남아요." }], style: s({ width: "wide" }) }),
      b("Steps", { eyebrow: "CURRICULUM", title: "6주 커리큘럼", look: "timeline", items: [
        { title: "1–2주 · 기초 다지기", body: "변수부터 함수, 자료구조까지" }, { title: "3–4주 · 웹 만들기", body: "화면과 서버를 직접 연결" },
        { title: "5주 · 데이터", body: "로그인과 데이터베이스" }, { title: "6주 · 배포", body: "도메인 연결과 발표" }], style: s({ width: "normal", anchor: "curriculum", bg: "surface" }) }),
      b("CourseList", { eyebrow: "COURSES", title: "지금 열린 강의", courseIds: "", limit: 6, look: "cards", style: s({ width: "wide" }) }),
      b("Testimonials", { eyebrow: "REVIEWS", title: "먼저 들은 사람들", look: "grid", items: [
        { quote: "처음으로 끝까지 완주했어요. 매주 리뷰가 큰 힘이 됐습니다.", name: "김OO", role: "3기 · 직장인", rating: "5" },
        { quote: "막히는 순간마다 질문하면 바로 답이 와서 좋았어요.", name: "이OO", role: "4기 · 대학생", rating: "5" },
        { quote: "수료 프로젝트로 이직 포트폴리오를 만들었습니다.", name: "박OO", role: "2기 · 이직 준비", rating: "5" }], style: s({ width: "wide", bg: "surface" }) }),
      b("PriceTable", { eyebrow: "PRICING", title: "수강료", items: [
        { name: "영상만", price: "149,000원", period: "/ 평생", features: "전 강의 영상\n질문 게시판", buttonText: "신청", buttonLink: "/store", highlight: "no" },
        { name: "리뷰 포함", price: "390,000원", period: "/ 6주", features: "전 강의 영상\n매주 1:1 코드 리뷰\n수료 프로젝트 지도", buttonText: "신청", buttonLink: "/store", highlight: "yes" }],
      style: s({ width: "wide", align: "center", anchor: "price" }) }),
      b("Countdown", { title: "다음 기수 ==모집 마감==까지", target: inMonth(), body: "기수마다 30명만 받습니다.", endedText: "이번 기수 모집이 끝났습니다", buttonText: "지금 신청", buttonLink: "/store", style: s({ bg: "dark", align: "center", pad: "l" }) }),
      b("FAQ", { eyebrow: "FAQ", title: "자주 묻는 질문", items: [{ q: "완전 처음인데 따라갈 수 있나요?", a: "네. 1주차는 설치부터 시작합니다." }, { q: "환불 규정은 어떻게 되나요?", a: "수강 시작 전 전액, 이후 남은 기간만큼 환불합니다." }], style: s({ width: "narrow" }) }),
    ] }),
  },
  {
    key: "warm", name: "클래스형 — 어학·취미", desc: "따뜻한 크림 배경, 둥근 모서리, 강사 소개와 후기 중심",
    theme: theme("coral"),
    data: () => ({ root: { props: { title: "홈" } }, content: [
      b("Hero", { variant: "split", eyebrow: "하루 20분", title: "말이 ==트이는== 영어 클래스", subtitle: "외우지 않고, 듣고 따라 하며 익히는 생활 영어.",
        buttonText: "첫 수업 무료로 듣기", buttonLink: "/catalog", height: "tall", style: s({ bg: "none", pad: "xl", width: "wide", align: "left" }) }),
      b("Logos", { title: "이런 곳에 소개됐어요", gray: "yes", items: [{ src: "", alt: "OO일보" }, { src: "", alt: "OO매거진" }, { src: "", alt: "OO라디오" }], style: s({ width: "wide", align: "center", pad: "s" }) }),
      b("Columns", { layout: "1-1", gap: "l", valign: "center",
        col1: [b("Text", { eyebrow: "OUR CLASS", title: "듣고, 따라 하고, 말해요", body: "## 이런 분께 맞아요\n- 문법은 아는데 말이 안 나오는 분\n- 여행 가서 자신 있게 말하고 싶은 분\n- 하루 20분만 낼 수 있는 분", style: s({ width: "normal", pad: "none" }) })],
        col2: [b("Box", { look: "tint", content: [b("Stats", { look: "cards", items: [{ value: "20분", label: "하루 수업" }, { value: "12주", label: "과정" }], style: s({ pad: "none", align: "center" }) })], style: s({ pad: "none" }) })],
        col3: [], col4: [], style: s({ width: "wide", anim: "up" }) }),
      b("Profile", { layout: "side", role: "YOUR TEACHER", name: "강사 이름", bio: "10년 동안 **3,000명**과 말문을 열었습니다.\n수업은 늘 쉽고 즐겁게.", career: "OO대학교 영어교육과\n전 OO어학원 대표 강사\n유튜브 '하루 영어' 운영", style: s({ bg: "surface" }) }),
      b("Testimonials", { eyebrow: "REVIEWS", title: "", look: "spotlight", items: [{ quote: "석 달 만에 해외 출장에서 처음으로 통역 없이 회의했어요.", name: "최OO", role: "직장인", rating: "5" }], style: s({ width: "narrow", align: "center" }) }),
      b("CourseList", { eyebrow: "CLASSES", title: "수업 고르기", courseIds: "", limit: 6, look: "cards", style: s({ width: "wide" }) }),
      b("CTA", { look: "card", title: "첫 수업은 ==무료==예요", body: "부담 없이 들어 보고 결정하세요.", buttonText: "무료로 시작", buttonLink: "/signup", style: s({ align: "center", pad: "l" }) }),
      b("Contact", { title: "궁금한 점은 편하게", body: "평일 10시–18시 답변드려요.", phone: "", email: "", kakao: "", style: s({ width: "narrow", bg: "surface" }) }),
    ] }),
  },
  {
    key: "premium", name: "프리미엄형 — 자격증·전문", desc: "어두운 배경과 골드, 명조 제목, 합격 실적과 단계",
    theme: theme("gold"),
    data: () => ({ root: { props: { title: "홈" } }, content: [
      b("Hero", { variant: "minimal", eyebrow: "PROFESSIONAL CERTIFICATE", title: "합격은 ==방법==의 차이입니다", subtitle: "출제 경향을 데이터로 분석한 단기 합격 전략.",
        buttonText: "합격 커리큘럼", buttonLink: "#steps", button2Text: "상담 신청", button2Link: "#contact", height: "screen", style: s({ bg: "none", pad: "xl", width: "normal", align: "center" }) }),
      b("Stats", { look: "cards", items: [{ value: "78%", label: "최근 3회 평균 합격률" }, { value: "1,850명", label: "누적 합격생" }, { value: "12년", label: "강의 경력" }], style: s({ width: "wide", align: "center" }) }),
      b("Steps", { eyebrow: "SYSTEM", title: "4단계 합격 시스템", look: "row", items: [
        { title: "진단", body: "실력 진단 모의고사" }, { title: "이론", body: "빈출 개념 압축 강의" }, { title: "문제", body: "기출 10개년 풀이" }, { title: "마무리", body: "실전 모의고사와 해설" }],
      style: s({ width: "wide", anchor: "steps" }) }),
      b("CTA", { look: "band", title: "이번 시험, 혼자 준비하지 마세요", body: "무료 진단 모의고사로 내 위치부터 확인하세요.", buttonText: "무료 진단 받기", buttonLink: "/catalog", style: s({ bg: "primary", align: "center", width: "wide", pad: "l" }) }),
      b("CourseList", { eyebrow: "COURSES", title: "과정 안내", courseIds: "", limit: 6, look: "list", style: s({ width: "normal" }) }),
      b("Profile", { layout: "center", role: "LEAD INSTRUCTOR", name: "강사 이름", bio: "", career: "OO 자격 보유\nOO 출판 수험서 저자", style: s({ align: "center" }) }),
      b("FAQ", { eyebrow: "FAQ", title: "수강 전 확인하세요", items: [{ q: "불합격하면 어떻게 되나요?", a: "다음 회차까지 수강 기간을 무료로 연장합니다." }], style: s({ width: "narrow" }) }),
      b("Contact", { title: "1:1 상담", body: "", phone: "", email: "", style: s({ width: "narrow", bg: "surface", anchor: "contact" }) }),
    ] }),
  },
  {
    key: "blank", name: "빈 페이지", desc: "블록 하나 없이 직접 처음부터", theme: null,
    hidden: true,  // 2026-11-22 잠시 숨김(보완 뒤 공개)
    data: () => ({ root: { props: { title: "홈" } }, content: [] }),
  },
];
