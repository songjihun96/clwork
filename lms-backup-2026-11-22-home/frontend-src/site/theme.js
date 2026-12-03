// 사이트 전체 테마: 색·배경·글꼴·모서리·여백 → CSS 변수. 공개 페이지와 편집기가 같이 쓴다.

export const BACKGROUNDS = {
  light: { label: "밝게", bg: "#ffffff", surface: "#f5f6fa", text: "#121826", muted: "#667085", border: "#e6e8ef" },
  cream: { label: "크림", bg: "#fbf7f0", surface: "#f2eadb", text: "#2b2118", muted: "#7a6a58", border: "#e6dac6" },
  dark: { label: "어둡게", bg: "#0e1014", surface: "#171a21", text: "#f2f4f7", muted: "#98a2b3", border: "#262b36" },
  ink: { label: "남색", bg: "#0b1326", surface: "#121d38", text: "#eef2ff", muted: "#9aa8cc", border: "#22305a" },
};

// 구글 폰트(한글). 고른 글꼴만 그때 불러온다.
export const FONTS = {
  noto: { label: "본고딕(깔끔)", family: "'Noto Sans KR'", g: "Noto+Sans+KR:wght@400;500;700;900" },
  ibm: { label: "IBM 플렉스(단단)", family: "'IBM Plex Sans KR'", g: "IBM+Plex+Sans+KR:wght@400;500;700" },
  gowun: { label: "고운돋움(부드러움)", family: "'Gowun Dodum'", g: "Gowun+Dodum" },
  myeongjo: { label: "나눔명조(고전)", family: "'Nanum Myeongjo'", g: "Nanum+Myeongjo:wght@400;700;800" },
  serif: { label: "본명조(우아)", family: "'Noto Serif KR'", g: "Noto+Serif+KR:wght@400;600;800" },
};
export const HEADING_FONTS = {
  same: { label: "본문과 같게" },
  black: { label: "검은고딕(강렬)", family: "'Black Han Sans'", g: "Black+Han+Sans" },
  dohyeon: { label: "도현(굵고 친근)", family: "'Do Hyeon'", g: "Do+Hyeon" },
  jua: { label: "주아(동글)", family: "'Jua'", g: "Jua" },
  myeongjo: { label: "나눔명조", family: "'Nanum Myeongjo'", g: "Nanum+Myeongjo:wght@400;700;800" },
  serif: { label: "본명조", family: "'Noto Serif KR'", g: "Noto+Serif+KR:wght@400;600;800" },
};
const RADIUS = { sharp: ["3px", "3px"], soft: ["14px", "10px"], round: ["26px", "999px"] };
const SPACE = { compact: 0.72, normal: 1, airy: 1.35 };

export const DEFAULT_THEME = { primary: "#2457d6", accent: "#ff7a59", background: "light", font: "noto",
  heading_font: "same", radius: "soft", button: "solid", density: "normal" };

// 빠르게 고르는 묶음(디자이너가 맞춰 둔 조합)
export const PRESETS = [
  { key: "modern", label: "모던 블루", theme: { primary: "#2457d6", accent: "#22c55e", background: "light", font: "noto", heading_font: "same", radius: "soft", button: "solid", density: "normal" } },
  { key: "coral", label: "따뜻한 코랄", theme: { primary: "#e8553e", accent: "#f2b134", background: "cream", font: "gowun", heading_font: "dohyeon", radius: "round", button: "pill", density: "airy" } },
  { key: "gold", label: "프리미엄 골드", theme: { primary: "#c8a24a", accent: "#e9d8a6", background: "dark", font: "ibm", heading_font: "serif", radius: "sharp", button: "outline", density: "airy" } },
  { key: "forest", label: "포레스트", theme: { primary: "#0f766e", accent: "#f59e0b", background: "light", font: "ibm", heading_font: "black", radius: "soft", button: "solid", density: "normal" } },
  { key: "night", label: "네온 나이트", theme: { primary: "#7c5cff", accent: "#22d3ee", background: "ink", font: "noto", heading_font: "black", radius: "round", button: "pill", density: "normal" } },
  { key: "mono", label: "모노 에디토리얼", theme: { primary: "#111111", accent: "#d4380d", background: "light", font: "myeongjo", heading_font: "serif", radius: "sharp", button: "outline", density: "airy" } },
];

const loaded = new Set();
function loadFont(g) {
  if (!g || loaded.has(g) || typeof document === "undefined") return;
  loaded.add(g);
  const l = document.createElement("link");
  l.rel = "stylesheet";
  l.href = `https://fonts.googleapis.com/css2?family=${g}&display=swap`;
  document.head.appendChild(l);
}

export function themeVars(raw) {
  const t = { ...DEFAULT_THEME, ...(raw || {}) };
  const bg = BACKGROUNDS[t.background] || BACKGROUNDS.light;
  const f = FONTS[t.font] || FONTS.noto;
  const hf = (t.heading_font !== "same" && HEADING_FONTS[t.heading_font]) || null;
  loadFont(f.g);
  if (hf) loadFont(hf.g);
  const [r, br] = RADIUS[t.radius] || RADIUS.soft;
  const fallback = ", 'Apple SD Gothic Neo', 'Malgun Gothic', system-ui, sans-serif";
  return {
    "--sb-primary": t.primary, "--sb-accent": t.accent,
    "--sb-bg": bg.bg, "--sb-surface": bg.surface, "--sb-text": bg.text, "--sb-muted": bg.muted, "--sb-border": bg.border,
    "--sb-radius": r, "--sb-btn-radius": t.button === "pill" ? "999px" : br,
    "--sb-font": f.family + fallback, "--sb-font-head": (hf ? hf.family : f.family) + fallback,
    "--sb-space": SPACE[t.density] || 1,
  };
}

export function themeClass(raw) {
  const t = { ...DEFAULT_THEME, ...(raw || {}) };
  const dark = t.background === "dark" || t.background === "ink";
  return `sb-theme ${dark ? "sb-dark" : ""} btn-${t.button}`;
}
