import { continueRender, delayRender, staticFile } from "remotion";

// 법정: 호두나무·앰버 / 면접실: 차가운 흰색 / 브랜드 주황
export const C = {
  walnutDark: "#1a0f0a",
  walnut: "#3b2417",
  walnutLight: "#6b4329",
  amber: "#ffb35c",
  amberSoft: "rgba(255,179,92,0.18)",
  cold: "#9fb6c8",
  brand: "#f26522",
  ink: "#0b0b0b",
};

export const W = 1080;
export const H = 1920;

const handle = delayRender("font");
const face = new FontFace("Pretendard", `url(${staticFile("fonts/PretendardVariable.woff2")}) format("woff2")`, {
  weight: "100 900",
});
face
  .load()
  .then((f) => {
    document.fonts.add(f);
    continueRender(handle);
  })
  .catch(() => continueRender(handle));

export const FONT = "Pretendard, 'Malgun Gothic', sans-serif";
