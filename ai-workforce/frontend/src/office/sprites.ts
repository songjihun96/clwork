/* 직접 그리는 픽셀아트(외부 에셋 없음). 좌표 단위는 '아트 픽셀', 화면에는 S 배로 그린다. */
export const S = 2;          // 아트 픽셀 1 = 캔버스 2px
export const T = 16;         // 타일 = 16 아트 픽셀

type Ctx = CanvasRenderingContext2D;
const OUT = "#161227";

export function px(c: Ctx, x: number, y: number, w: number, h: number, color: string) {
  c.fillStyle = color;
  c.fillRect(Math.round(x * S), Math.round(y * S), Math.round(w * S), Math.round(h * S));
}

function shade(hex: string, amt: number) {
  const n = parseInt(hex.replace("#", "").padEnd(6, "0").slice(0, 6), 16);
  const f = (v: number) => Math.max(0, Math.min(255, Math.round(v + amt)));
  return `rgb(${f(n >> 16)},${f((n >> 8) & 255)},${f(n & 255)})`;
}

// ---------------------------------------------------------------- 바닥·벽·구역
export function floorTiles(c: Ctx, w: number, h: number) {
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      px(c, x * T, y * T, T, T, (x + y) % 2 ? "#262b47" : "#292f4d");
      px(c, x * T, y * T, T, 1, "#2f3556");
    }
  // 위쪽 벽과 창문
  px(c, 0, 0, w * T, 10, "#33395f");
  px(c, 0, 10, w * T, 2, "#1f2440");
  for (let x = 2; x < w * T - 20; x += 46) {
    px(c, x, 2, 26, 7, "#1d3b66");
    px(c, x + 1, 3, 24, 5, "#3e78b8");
    px(c, x + 3, 3, 3, 5, "#79b5ea");
    px(c, x + 12, 2, 1, 7, "#1d3b66");
  }
}

export function zone(c: Ctx, z: any, color: string, kind: string) {
  const x = z.x * T, y = z.y * T, w = z.w * T, h = z.h * T;
  const base = kind === "meeting" ? "#3a3360" : kind === "lounge" ? "#2c3a4a" : color;
  c.globalAlpha = kind === "dept" ? 0.13 : 0.55;
  px(c, x, y, w, h, base);
  c.globalAlpha = 1;
  // 파티션(낮은 벽)
  px(c, x, y - 3, w, 3, "#4b5180");
  px(c, x, y - 3, w, 1, "#6a70a3");
  px(c, x - 2, y - 3, 2, h + 3, "#3d4270");
  px(c, x + w, y - 3, 2, h + 3, "#3d4270");
  if (kind === "dept") {
    c.globalAlpha = 0.5;
    px(c, x, y + h - 1, w, 1, color);
    c.globalAlpha = 1;
  }
  if (kind === "meeting") {
    // 유리벽 느낌
    c.globalAlpha = 0.18;
    px(c, x, y, w, 2, "#9fd0ff");
    c.globalAlpha = 1;
  }
}

// ---------------------------------------------------------------- 가구
export function furniture(c: Ctx, f: any, frame: number) {
  const x = f.x * T, y = f.y * T;
  switch (f.type) {
    case "plant":
      px(c, x + 4, y + 10, 8, 6, "#a0522d"); px(c, x + 4, y + 10, 8, 1, "#c46a3c");
      px(c, x + 6, y + 2, 4, 8, "#2f8f4e"); px(c, x + 2, y + 4, 4, 5, "#3fae5f");
      px(c, x + 10, y + 3, 4, 6, "#3fae5f"); px(c, x + 7, y, 2, 4, "#56c576");
      break;
    case "sofa":
      px(c, x, y + 4, 40, 10, "#2f4b78"); px(c, x, y, 40, 6, "#3a5c91"); px(c, x - 2, y + 2, 4, 12, "#26406a");
      px(c, x + 38, y + 2, 4, 12, "#26406a"); px(c, x + 6, y + 18, 28, 6, "#7a4a2a"); px(c, x + 6, y + 18, 28, 1, "#9a6a3a");
      break;
    case "shelf":
      px(c, x, y, 36, 14, "#5a3a22");
      for (let i = 0; i < 9; i++) px(c, x + 2 + i * 4, y + 2, 3, 10, ["#e05a5a", "#5ab0e0", "#e0c05a", "#7ae05a", "#c05ae0"][i % 5]);
      break;
    case "vending":
      px(c, x, y, 14, 22, "#3b4b8a"); px(c, x + 2, y + 2, 10, 12, "#9fd0ff");
      for (let i = 0; i < 3; i++) px(c, x + 3 + i * 3, y + 4, 2, 8, ["#e05a5a", "#7ae05a", "#e0c05a"][i]);
      break;
    case "water":
      px(c, x + 3, y, 8, 8, "#8fd3ff"); px(c, x + 2, y + 8, 10, 10, "#dfe6f5");
      break;
    case "table":
      px(c, x - 8, y + 4, 56, 18, "#6b4428"); px(c, x - 8, y + 4, 56, 2, "#8a5a36");
      px(c, x + 14, y + 8, 10, 8, "#3fae5f");
      break;
    case "board":
      px(c, x, y, 34, 14, "#dfe6f5"); px(c, x, y, 34, 1, "#9aa3c0");
      px(c, x + 4, y + 4, 14, 1, "#4b8bfb"); px(c, x + 4, y + 7, 20, 1, "#e86ab4"); px(c, x + 4, y + 10, 10, 1, "#56c596");
      break;
  }
  void frame;
}

// ---------------------------------------------------------------- 책상·모니터
const SCREEN: Record<string, string> = {
  idle: "#2a4a7a", waiting: "#3a4a6a", analyzing: "#5aa0ff", working: "#66d9ff", collaborating: "#66d9ff",
  testing: "#5ee08a", reviewing: "#c79bff", meeting: "#2a4a7a", stale: "#555a70", error: "#ff6a6a",
};

export function deskBack(c: Ctx, x: number, y: number) {
  // 의자 등받이(캐릭터 뒤)
  px(c, x + 2, y + 2, 12, 12, OUT);
  px(c, x + 3, y + 3, 10, 10, "#3a3f63");
}

export function deskFront(c: Ctx, x: number, y: number, color: string, status: string, frame: number) {
  // 상판
  px(c, x - 6, y + 15, 30, 1, OUT);
  px(c, x - 6, y + 16, 30, 4, "#c9a37a");
  px(c, x - 6, y + 16, 30, 1, "#e0bf95");
  // 앞판(부서 색)
  px(c, x - 6, y + 20, 30, 8, shade(color, -40));
  px(c, x - 6, y + 20, 30, 1, shade(color, -10));
  px(c, x - 4, y + 22, 8, 4, shade(color, -70));
  // 모니터(오른쪽)
  const sc = SCREEN[status] ?? SCREEN.idle;
  px(c, x + 13, y + 6, 11, 9, OUT);
  px(c, x + 14, y + 7, 9, 7, sc);
  if (status === "working" || status === "collaborating") {
    for (let i = 0; i < 3; i++) px(c, x + 15, y + 8 + i * 2, ((frame + i * 2) % 6) + 2, 1, "#e8f7ff");
  } else if (status === "testing") {
    px(c, x + 14, y + 7 + (frame % 7), 9, 1, "#d4ffe3");
  } else if (status === "error") {
    if (frame % 2) px(c, x + 17, y + 8, 3, 5, "#fff");
  }
  px(c, x + 17, y + 15, 3, 1, OUT);
  // 키보드
  px(c, x + 1, y + 16, 10, 2, "#3a3f63");
}

// ---------------------------------------------------------------- 캐릭터(상반신, 앉은 모습)
export function character(c: Ctx, x: number, y: number, ap: any, status: string, frame: number, seed: number) {
  const hair = ap?.hair ?? "#2b1d14", skin = ap?.skin ?? "#f3c9a5", shirt = ap?.shirt ?? "#4b8bfb";
  const style = ap?.hairStyle ?? 0;
  const bob = status === "idle" || status === "waiting" ? ((frame + seed) % 16 < 8 ? 0 : 1) : 0;
  y += bob;
  const grey = status === "stale";
  if (grey) c.globalAlpha = 0.55;
  // 외곽선
  px(c, x + 1, y - 1, 12, 10, OUT);
  px(c, x + 0, y + 9, 14, 7, OUT);
  // 머리카락
  px(c, x + 2, y, 10, 3, hair);
  if (style === 1) { px(c, x + 1, y + 2, 2, 8, hair); px(c, x + 11, y + 2, 2, 8, hair); }
  else if (style === 2) { px(c, x + 1, y + 1, 2, 3, hair); px(c, x + 11, y + 1, 2, 3, hair); px(c, x + 4, y - 1, 2, 1, hair); px(c, x + 8, y - 1, 2, 1, hair); }
  else if (style === 3) { px(c, x + 1, y + 1, 2, 5, hair); px(c, x + 11, y + 1, 2, 5, hair); px(c, x + 5, y - 2, 4, 2, hair); }
  else { px(c, x + 1, y + 1, 2, 4, hair); px(c, x + 11, y + 1, 2, 4, hair); }
  // 얼굴
  px(c, x + 3, y + 3, 8, 6, skin);
  px(c, x + 3, y + 2, 8, 1, hair);
  const blink = (frame + seed * 3) % 40 === 0;
  px(c, x + 5, y + 5, 1, blink ? 1 : 2, "#1b1b2b");
  px(c, x + 8, y + 5, 1, blink ? 1 : 2, "#1b1b2b");
  px(c, x + 6, y + 8, 2, 1, "#c46a5a");
  if (ap?.glasses) { px(c, x + 4, y + 4, 3, 1, "#1b1b2b"); px(c, x + 7, y + 4, 3, 1, "#1b1b2b"); px(c, x + 4, y + 6, 3, 1, "#1b1b2b"); px(c, x + 7, y + 6, 3, 1, "#1b1b2b"); }
  // 몸
  px(c, x + 6, y + 9, 2, 1, skin);
  px(c, x + 1, y + 10, 12, 6, shirt);
  px(c, x + 5, y + 10, 4, 1, shade(shirt, 50));
  px(c, x + 1, y + 10, 1, 6, shade(shirt, -40));
  // 팔·손(타이핑이면 번갈아)
  const typing = status === "working" || status === "collaborating";
  const l = typing && frame % 2 ? 1 : 0, r = typing && frame % 2 === 0 ? 1 : 0;
  px(c, x + 0, y + 13 + l, 2, 2, skin);
  px(c, x + 12, y + 13 + r, 2, 2, skin);
  if (status === "reviewing") { px(c, x + 3, y + 12, 8, 5, "#f4f4f4"); px(c, x + 4, y + 13, 6, 1, "#9aa3c0"); px(c, x + 4, y + 15, 4, 1, "#9aa3c0"); }
  c.globalAlpha = 1;
}

// ---------------------------------------------------------------- 상태 아이콘(머리 위)
export function statusIcon(c: Ctx, x: number, y: number, status: string, frame: number, flash?: string) {
  if (status === "analyzing") {
    const n = (frame >> 1) % 4;
    for (let i = 0; i < n; i++) px(c, x + 3 + i * 3, y - 5, 2, 2, "#dfe6f5");
  }
  if (status === "waiting") { px(c, x + 5, y - 8, 5, 1, "#f2c14e"); px(c, x + 6, y - 7, 3, 2, "#f2c14e"); px(c, x + 5, y - 5, 5, 1, "#f2c14e"); }
  if (status === "stale") { px(c, x + 6, y - 9, 3, 1, "#ffd166"); px(c, x + 8, y - 8, 1, 2, "#ffd166"); px(c, x + 7, y - 6, 1, 1, "#ffd166"); px(c, x + 7, y - 4, 1, 1, "#ffd166"); }
  if (flash === "agent_error" || flash === "qa_failed") {
    px(c, x + 11, y - 7, 6, 7, "#ff5a5a"); px(c, x + 13, y - 6, 2, 3, "#fff"); px(c, x + 13, y - 2, 2, 1, "#fff");
  }
  if (flash === "agent_completed") {
    const k = frame % 4;
    px(c, x - 2 + k, y - 3, 1, 1, "#ffe066"); px(c, x + 14 - k, y - 1, 1, 1, "#ffe066"); px(c, x + 6, y - 7 - (k % 2), 2, 2, "#ffe066");
    px(c, x + 11, y - 7, 6, 6, "#3fbf6f"); px(c, x + 12, y - 4, 1, 1, "#fff"); px(c, x + 13, y - 3, 1, 1, "#fff"); px(c, x + 14, y - 4, 1, 1, "#fff"); px(c, x + 15, y - 5, 1, 1, "#fff");
  }
}
