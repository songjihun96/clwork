// 시작 도우미: 몇 가지 답(분야·이름·한 줄 소개·대상·강점·색·넣을 것)으로 완성된 첫 화면을 만든다.
// 서버를 거치지 않고 화면에서 만든다(만든 뒤 저장할 때 서버가 다시 검사한다).
import { STYLE_DEFAULT } from "./blocks";
import { PRESETS } from "./theme";

let n = 0;
const b = (type, props) => ({ type, props: { id: `${type}-${Date.now().toString(36)}-${++n}`, ...props } });
const s = (o) => ({ ...STYLE_DEFAULT, ...o });
// 받침에 맞춰 을/를·이/가 고르기(한글이 아니면 둘 다 보이게)
const josa = (w, a, b) => {
  const c = (w || "").trim().slice(-1).charCodeAt(0);
  if (!(c >= 0xac00 && c <= 0xd7a3)) return `${a}(${b})`;
  return (c - 0xac00) % 28 ? a : b;
};
const inMonth = () => { const d = new Date(Date.now() + 30 * 864e5); const p = (x) => String(x).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} 18:00`; };

// 분야마다 처음 채울 문구·색·모양
export const FIELDS = [
  { key: "it", label: "코딩·IT", preset: "modern", hero: "center", eyebrow: "실전 과정", title: "코딩, 이번엔 ==끝까지== 해냅니다",
    feats: [["🧭", "길을 잃지 않는 순서", "무엇을 왜 배우는지 매주 목표가 분명해요."], ["🧑‍💻", "직접 만들며 배우기", "따라 치는 게 아니라 내 손으로 완성해요."], ["💬", "막히면 바로 질문", "질문 게시판에서 빠르게 답해 드려요."]],
    steps: [["기초", "꼭 필요한 개념만 빠르게"], ["실습", "작은 프로젝트로 손에 익히기"], ["완성", "내 이름으로 된 결과물 만들기"]],
    faq: [["완전 처음인데 따라갈 수 있나요?", "네. 설치부터 하나씩 함께 시작합니다."]] },
  { key: "lang", label: "어학", preset: "coral", hero: "split", eyebrow: "하루 20분", title: "말이 ==트이는== 수업",
    feats: [["🎧", "듣고 따라 하기", "외우지 않고 귀와 입으로 익혀요."], ["🗣️", "실제 상황 표현", "여행·회사에서 바로 쓰는 말."], ["📅", "매일 조금씩", "하루 20분이면 충분해요."]],
    steps: [["듣기", "원어민 발음으로 익히기"], ["따라 말하기", "소리 내어 반복"], ["실전", "상황별로 말해 보기"]],
    faq: [["수준이 낮아도 괜찮나요?", "기초 과정부터 단계별로 있어요."]] },
  { key: "cert", label: "자격증·시험", preset: "gold", hero: "minimal", eyebrow: "합격 전략", title: "합격은 ==방법==의 차이입니다",
    feats: [["📊", "출제 경향 분석", "자주 나오는 것부터 공부해요."], ["📝", "기출 풀이", "최근 기출을 해설과 함께."], ["⏱️", "실전 모의고사", "시험장처럼 시간 재고 풀기."]],
    steps: [["진단", "내 실력부터 확인"], ["이론", "빈출 개념 압축"], ["문제", "기출 반복 풀이"], ["마무리", "실전 모의고사"]],
    faq: [["언제부터 준비하면 되나요?", "시험 3개월 전부터 시작하는 것을 권해요."]] },
  { key: "design", label: "디자인·영상", preset: "night", hero: "split", eyebrow: "포트폴리오 완성", title: "보는 눈에서 ==만드는 손==으로",
    feats: [["🎨", "감각을 키우는 과제", "매주 작업물로 실력이 쌓여요."], ["🧰", "실무 도구", "현업에서 쓰는 툴 그대로."], ["🖼️", "포트폴리오", "수료하면 작품이 남아요."]],
    steps: [["기본기", "도구와 원리 익히기"], ["따라 만들기", "예제로 손에 익히기"], ["내 작품", "포트폴리오 완성"]],
    faq: [["장비가 필요한가요?", "노트북 한 대면 충분해요."]] },
  { key: "hobby", label: "취미·예술", preset: "coral", hero: "split", eyebrow: "온라인 클래스", title: "오늘부터 ==나만의 취미==",
    feats: [["🌱", "처음이어도 쉽게", "기초부터 천천히 알려 드려요."], ["🎁", "완성하는 즐거움", "수업마다 작품 하나씩."], ["⏰", "원할 때 언제든", "내 속도로 들어요."]],
    steps: [["준비물", "필요한 것만 간단히"], ["따라 하기", "영상 보며 함께"], ["완성", "나만의 작품 완성"]],
    faq: [["준비물은 어디서 사나요?", "수업 소개에 구매처를 안내해 드려요."]] },
  { key: "biz", label: "비즈니스·마케팅", preset: "forest", hero: "center", eyebrow: "실무 과정", title: "바로 ==성과==로 이어지는 실무",
    feats: [["📈", "숫자로 확인", "배운 것을 지표로 확인해요."], ["🧩", "실제 사례", "현업 사례로 배워요."], ["🛠️", "바로 쓰는 템플릿", "수업 자료를 그대로 활용."]],
    steps: [["이해", "핵심 개념 정리"], ["적용", "내 일에 맞춰 보기"], ["성과", "결과 확인과 개선"]],
    faq: [["회사 업무와 함께 들을 수 있나요?", "네. 짧은 영상으로 나눠 있어요."]] },
  { key: "etc", label: "기타", preset: "mono", hero: "center", eyebrow: "온라인 강의", title: "배우고 싶던 것을 ==오늘== 시작하세요",
    feats: [["✨", "쉽고 분명하게", "핵심만 골라 알려 드려요."], ["💬", "질문하기 쉬운", "모르는 건 언제든 물어보세요."], ["🎯", "끝까지 함께", "완주할 수 있게 도와드려요."]],
    steps: [["시작", "강의 고르기"], ["수강", "영상으로 배우기"], ["완성", "내 것으로 만들기"]],
    faq: [["수강 기간은 얼마나 되나요?", "강의마다 안내된 기간 동안 들을 수 있어요."]] },
];

export const PARTS = [["courses", "강의 목록"], ["price", "가격표"], ["reviews", "수강 후기"], ["faq", "자주 묻는 질문"], ["countdown", "모집 마감 시간"], ["contact", "문의"]];

export function emptyAnswers() {
  return { field: "it", name: "", headline: "", audience: "", strengths: ["", "", ""], preset: "", parts: ["courses", "reviews", "faq", "contact"], phone: "", email: "" };
}

export function buildPage(a) {
  const F = FIELDS.find((x) => x.key === a.field) || FIELDS[FIELDS.length - 1];
  const preset = PRESETS.find((p) => p.key === (a.preset || F.preset)) || PRESETS[0];
  const name = (a.name || "").trim();
  const title = (a.headline || "").trim() || F.title;
  const audience = (a.audience || "").trim();
  const has = (k) => (a.parts || []).includes(k);
  const strengths = (a.strengths || []).map((x) => (x || "").trim()).filter(Boolean);
  const feats = strengths.length
    ? strengths.map((t, i) => ({ icon: F.feats[i % F.feats.length][0], title: t, body: "" }))
    : F.feats.map(([icon, t, body]) => ({ icon, title: t, body }));
  const dark = preset.theme.background === "dark" || preset.theme.background === "ink";
  const content = [
    b("Hero", { variant: F.hero, eyebrow: name || F.eyebrow, title, subtitle: audience ? `${audience}${josa(audience, "을", "를")} 위한 강의입니다.` : "한 줄 소개를 적어 보세요.",
      buttonText: has("courses") ? "강의 보기" : "시작하기", buttonLink: has("courses") ? "#courses" : "/signup",
      button2Text: has("price") ? "수강료 보기" : "", button2Link: has("price") ? "#price" : "",
      height: "tall", style: s({ bg: F.hero === "minimal" || F.hero === "split" ? "none" : "gradient", pad: "xl", width: "wide", align: F.hero === "split" ? "left" : "center" }) }),
    b("Features", { eyebrow: "WHY", title: name ? `${name}만의 ==다른 점==` : "이런 점이 ==달라요==", cols: String(Math.min(Math.max(feats.length, 2), 3)), look: "icons", items: feats, style: s({ width: "wide" }) }),
    b("Steps", { eyebrow: "HOW", title: "수업은 이렇게 진행돼요", look: F.steps.length > 3 ? "row" : "timeline", items: F.steps.map(([t, body]) => ({ title: t, body })), style: s({ width: "normal", bg: "surface" }) }),
  ];
  if (has("courses")) content.push(b("CourseList", { eyebrow: "COURSES", title: "지금 열린 강의", courseIds: "", limit: 6, look: "cards", style: s({ width: "wide", anchor: "courses" }) }));
  content.push(b("Profile", { layout: "side", role: "INSTRUCTOR", name: name || "강사 이름", bio: audience ? `${audience}${josa(audience, "이", "가")} 끝까지 해낼 수 있게 돕습니다.` : "강사 소개를 적어 보세요.", career: "", style: s({}) }));
  if (has("reviews")) content.push(b("Testimonials", { eyebrow: "REVIEWS", title: "먼저 들은 사람들", look: "grid", items: [
    { quote: "수강생 후기를 적어 보세요.", name: "수강생", role: "", rating: "5" }, { quote: "두 번째 후기를 적어 보세요.", name: "수강생", role: "", rating: "5" }], style: s({ width: "wide", bg: "surface" }) }));
  if (has("price")) content.push(b("PriceTable", { eyebrow: "PRICING", title: "수강료", items: [
    { name: "기본", price: "00,000원", period: "/ 1개월", features: "전 강의 수강\n질문 게시판", buttonText: "신청", buttonLink: "/store", highlight: "no" },
    { name: "추천", price: "00,000원", period: "/ 3개월", features: "전 강의 수강\n질문 게시판\n과제 피드백", buttonText: "신청", buttonLink: "/store", highlight: "yes" }],
  style: s({ width: "wide", align: "center", anchor: "price" }) }));
  if (has("countdown")) content.push(b("Countdown", { title: "이번 모집 ==마감==까지", target: inMonth(), body: "", endedText: "이번 모집이 끝났습니다", buttonText: "지금 신청", buttonLink: "/store", style: s({ bg: "dark", align: "center", pad: "l" }) }));
  if (has("faq")) content.push(b("FAQ", { eyebrow: "FAQ", title: "자주 묻는 질문", items: [...F.faq.map(([q, ans]) => ({ q, a: ans })), { q: "환불은 어떻게 되나요?", a: "구매 화면의 환불 기준을 따릅니다." }], style: s({ width: "narrow" }) }));
  content.push(b("CTA", { look: "band", title: "지금 ==시작==해 보세요", body: "", buttonText: has("courses") ? "강의 보기" : "가입하기", buttonLink: has("courses") ? "#courses" : "/signup", style: s({ bg: dark ? "accent" : "primary", align: "center", width: "wide", pad: "l" }) }));
  if (has("contact")) content.push(b("Contact", { title: "문의", body: "궁금한 점은 편하게 물어보세요.", phone: (a.phone || "").trim(), email: (a.email || "").trim(), style: s({ width: "narrow", bg: "surface" }) }));
  return { data: { root: { props: { title: "홈" } }, content }, theme: preset.theme };
}

// AI 가 쓴 글(서버 /api/admin/site/ai-draft) → 블록. 배치·주소는 여기서 정한다(AI 는 글만).
// 후기는 지어내지 않게 빈 자리만 둔다.
export function buildFromAI(d) {
  const preset = PRESETS.find((p) => p.key === d.preset) || PRESETS[0];
  const dark = preset.theme.background === "dark" || preset.theme.background === "ink";
  const sec = d.sections || [];
  const hero = d.hero || {};
  const content = [b("Hero", { variant: dark ? "minimal" : "center", eyebrow: hero.eyebrow || "", title: hero.title || "강의를 소개해 주세요",
    subtitle: hero.subtitle || "", buttonText: hero.button_text || "강의 보기", buttonLink: sec.includes("courses") ? "#courses" : "/catalog",
    button2Text: sec.includes("price") ? "수강료 보기" : "", button2Link: sec.includes("price") ? "#price" : "",
    height: "tall", style: s({ bg: dark ? "none" : "gradient", pad: "xl", width: "wide", align: "center" }) })];
  const make = {
    features: () => b("Features", { eyebrow: "WHY", title: d.features?.title || "", cols: String(Math.min(Math.max((d.features?.items || []).length, 2), 3)), look: "icons",
      items: (d.features?.items || []).slice(0, 6).map((x) => ({ icon: x.icon || "✨", title: x.title || "", body: x.body || "" })), style: s({ width: "wide" }) }),
    steps: () => b("Steps", { eyebrow: "HOW", title: d.steps?.title || "", look: (d.steps?.items || []).length > 3 ? "row" : "timeline",
      items: (d.steps?.items || []).slice(0, 6).map((x) => ({ title: x.title || "", body: x.body || "" })), style: s({ width: "normal", bg: "surface" }) }),
    courses: () => b("CourseList", { eyebrow: "COURSES", title: "지금 열린 강의", courseIds: "", limit: 6, look: "cards", style: s({ width: "wide", anchor: "courses" }) }),
    profile: () => b("Profile", { layout: "side", role: d.profile?.role || "INSTRUCTOR", name: "강사 이름", bio: d.profile?.bio || "", career: d.profile?.career || "", style: s({}) }),
    price: () => b("PriceTable", { eyebrow: "PRICING", title: "수강료", items: (d.price?.items || []).slice(0, 3).map((x, i, all) => ({ name: x.name || "", price: x.price || "00,000원",
      period: x.period || "", features: x.features || "", buttonText: "신청", buttonLink: "/store", highlight: all.length > 1 && i === all.length - 1 ? "yes" : "no" })),
    style: s({ width: "wide", align: "center", anchor: "price" }) }),
    faq: () => b("FAQ", { eyebrow: "FAQ", title: "자주 묻는 질문", items: (d.faq?.items || []).slice(0, 8).map((x) => ({ q: x.q || "", a: x.a || "" })), style: s({ width: "narrow" }) }),
    cta: () => b("CTA", { look: "band", title: d.cta?.title || "", body: d.cta?.body || "", buttonText: d.cta?.button_text || "시작하기", buttonLink: sec.includes("courses") ? "#courses" : "/signup",
      style: s({ bg: dark ? "accent" : "primary", align: "center", width: "wide", pad: "l" }) }),
    contact: () => b("Contact", { title: "문의", body: "궁금한 점은 편하게 물어보세요.", phone: "", email: "", style: s({ width: "narrow", bg: "surface" }) }),
  };
  for (const k of sec) if (make[k]) content.push(make[k]());
  // 후기 자리는 비워 둔다(실제 후기로 채우세요)
  const at = content.findIndex((x) => x.type === "PriceTable" || x.type === "FAQ");
  const reviews = b("Testimonials", { eyebrow: "REVIEWS", title: "수강생 이야기", look: "grid", items: [{ quote: "실제 수강생 후기를 여기에 넣어 주세요.", name: "수강생", role: "", rating: "0" }], style: s({ width: "wide", bg: "surface" }) });
  content.splice(at > 0 ? at : content.length, 0, reviews);
  return { data: { root: { props: { title: (d.page_title || "홈").slice(0, 40) } }, content }, theme: preset.theme };
}
