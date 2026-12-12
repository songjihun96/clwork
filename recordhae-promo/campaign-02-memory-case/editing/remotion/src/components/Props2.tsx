import React from "react";
import { Img, staticFile } from "remotion";
import { C, FONT } from "../theme";

// 증인 2 — 강당 무선 마이크(탁상 스탠드). tilt: 스탠드 목 기울기(도), led: 0~1
export const Mic: React.FC<{ led?: number; tilt?: number; width?: number }> = ({ led = 1, tilt = 0, width = 360 }) => (
  <svg viewBox="0 0 360 620" width={width} height={(width * 620) / 360} style={{ overflow: "visible" }}>
    <defs>
      <radialGradient id="micGrille" cx="0.4" cy="0.35" r="0.7">
        <stop offset="0" stopColor="#f2f4f6" />
        <stop offset="0.6" stopColor="#9aa2a9" />
        <stop offset="1" stopColor="#50575d" />
      </radialGradient>
      <pattern id="micMesh" width="9" height="9" patternUnits="userSpaceOnUse">
        <path d="M0 0 L9 9 M9 0 L0 9" stroke="#3b4146" strokeWidth="1.3" />
      </pattern>
      <linearGradient id="micBody" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stopColor="#0b0b0c" />
        <stop offset="0.45" stopColor="#3a3c40" />
        <stop offset="1" stopColor="#0b0b0c" />
      </linearGradient>
      <filter id="micGlow" x="-100%" y="-100%" width="300%" height="300%">
        <feGaussianBlur stdDeviation="8" />
      </filter>
    </defs>
    <ellipse cx="180" cy="606" rx="150" ry="14" fill="#000" opacity="0.55" filter="url(#micGlow)" />
    {/* 삼각 받침 */}
    <path d="M180 500 L 60 600 M180 500 L 300 600 M180 500 L 180 606" stroke="#1d1e20" strokeWidth="12" strokeLinecap="round" />
    <g transform={`rotate(${tilt} 180 500)`}>
      <rect x="172" y="330" width="16" height="175" fill="#2a2b2e" />
      <rect x="160" y="320" width="40" height="26" rx="6" fill="#1a1b1d" />
      {/* 마이크 본체(위로 비스듬히) */}
      <g transform="rotate(-8 180 300)">
        <path d="M150 140 L 210 140 L 198 330 L 162 330 Z" fill="url(#micBody)" />
        <rect x="150" y="132" width="60" height="16" rx="3" fill="#6d7378" />
        <circle cx="180" cy="90" r="64" fill="url(#micGrille)" />
        <circle cx="180" cy="90" r="64" fill="url(#micMesh)" opacity="0.6" />
        <path d="M130 62 A 64 64 0 0 1 200 30" stroke="#fff" strokeOpacity="0.7" strokeWidth="5" fill="none" />
        {/* 파란 LED */}
        <rect x="172" y="170" width="16" height="7" rx="3" fill={led > 0.05 ? "#4fb6ff" : "#0d2433"} />
        {led > 0.05 && <circle cx="180" cy="173" r="16" fill="#4fb6ff" opacity={0.55 * led} filter="url(#micGlow)" />}
      </g>
    </g>
  </svg>
);

// 증인 3 — 실습실 안전모. strap: 턱끈 흔들림(도), turn: 돌아보기(-1~1, 옆으로 납작해짐)
export const Helmet: React.FC<{ strap?: number; droop?: number; turn?: number; width?: number }> = ({
  strap = 0,
  droop = 0,
  turn = 0,
  width = 520,
}) => (
  <svg viewBox="0 0 520 400" width={width} height={(width * 400) / 520} style={{ overflow: "visible" }}>
    <defs>
      <radialGradient id="hDome" cx="0.38" cy="0.3" r="0.8">
        <stop offset="0" stopColor="#ffffff" />
        <stop offset="0.55" stopColor="#e3e6e8" />
        <stop offset="1" stopColor="#9da4aa" />
      </radialGradient>
      <filter id="hSoft" x="-20%" y="-20%" width="140%" height="140%">
        <feGaussianBlur stdDeviation="7" />
      </filter>
    </defs>
    <ellipse cx="260" cy="372" rx="230" ry="18" fill="#000" opacity="0.55" filter="url(#hSoft)" />
    {/* 턱끈 — 안전모 아래로 늘어진 고리 */}
    <path
      d={`M150 300 C 160 ${360 + droop * 30}, 360 ${360 + droop * 30}, 370 300`}
      stroke="#151515"
      strokeWidth="11"
      fill="none"
      transform={`rotate(${strap} 260 300)`}
    />
    <g transform={`translate(260 0) scale(${1 - Math.abs(turn) * 0.18} 1) translate(-260 0) translate(${turn * 24} 0)`}>
      {/* 챙 */}
      <path d="M40 300 C 60 270, 460 270, 480 300 C 470 322, 50 322, 40 300 Z" fill="#d5d9dc" />
      <path d="M40 300 C 60 270, 460 270, 480 300" stroke="#fff" strokeOpacity="0.8" strokeWidth="4" fill="none" />
      {/* 돔 */}
      <path d="M90 292 C 80 120, 180 50, 260 50 C 340 50, 440 120, 430 292 Z" fill="url(#hDome)" />
      {/* 가운데 능선 */}
      <path d={`M${260 + turn * 60} 52 C ${262 + turn * 60} 140, ${262 + turn * 60} 220, ${260 + turn * 60} 292`} stroke="#c4c9cd" strokeWidth="18" fill="none" />
      {/* 긁힘 */}
      <path d="M170 250 L 200 244 M300 230 L 318 238 M210 270 L 226 266" stroke="#8a9095" strokeWidth="2.5" strokeLinecap="round" />
      {/* 옆면 빈 스티커 */}
      <rect x={330 + turn * 20} y="170" width="58" height="42" rx="6" fill="#f6f7f8" stroke="#c9cdd0" transform="rotate(14 360 190)" />
    </g>
  </svg>
);

// 은색 노크식 볼펜. press: 0~1 (딸깍 눌림)
export const Pen: React.FC<{ press?: number; width?: number }> = ({ press = 0, width = 900 }) => (
  <svg viewBox="0 0 900 120" width={width} height={(width * 120) / 900} style={{ overflow: "visible" }}>
    <defs>
      <linearGradient id="penBody" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#f5f7f9" />
        <stop offset="0.4" stopColor="#b9c0c6" />
        <stop offset="1" stopColor="#5c646b" />
      </linearGradient>
    </defs>
    <ellipse cx="450" cy="100" rx="420" ry="10" fill="#000" opacity="0.18" />
    <rect x={820 - press * 22} y="44" width="70" height="28" rx="8" fill="url(#penBody)" />
    <path d="M60 58 L 130 36 L 820 36 L 820 84 L 130 84 Z" fill="url(#penBody)" />
    <path d="M20 60 L 60 52 L 60 68 Z" fill="#3a3f44" />
    <rect x="640" y="28" width="150" height="14" rx="5" fill="#9aa2a9" />
    <rect x="130" y="42" width="690" height="6" fill="#fff" opacity="0.5" />
  </svg>
);

// 벽시계(숫자 없음). sec: 초침 각도용 초
export const Clock: React.FC<{ sec: number; size?: number }> = ({ sec, size = 700 }) => (
  <svg viewBox="0 0 700 700" width={size} height={size}>
    <circle cx="350" cy="350" r="330" fill="#2b3036" />
    <circle cx="350" cy="350" r="300" fill="#f7f8f9" />
    {Array.from({ length: 60 }).map((_, i) => {
      const a = (i / 60) * Math.PI * 2;
      const big = i % 5 === 0;
      const r1 = big ? 250 : 272;
      return (
        <line key={i} x1={350 + Math.sin(a) * r1} y1={350 - Math.cos(a) * r1} x2={350 + Math.sin(a) * 288} y2={350 - Math.cos(a) * 288}
          stroke="#1c1f22" strokeWidth={big ? 12 : 4} />
      );
    })}
    <line x1="350" y1="350" x2={350 + Math.sin(2.1) * 160} y2={350 - Math.cos(2.1) * 160} stroke="#1c1f22" strokeWidth="18" strokeLinecap="round" />
    <line x1="350" y1="350" x2={350 + Math.sin(5.6) * 230} y2={350 - Math.cos(5.6) * 230} stroke="#1c1f22" strokeWidth="12" strokeLinecap="round" />
    <g transform={`rotate(${sec * 6} 350 350)`}>
      <line x1="350" y1="400" x2="350" y2="80" stroke="#d63a2f" strokeWidth="5" />
    </g>
    <circle cx="350" cy="350" r="16" fill="#d63a2f" />
    <ellipse cx="270" cy="200" rx="160" ry="70" fill="#fff" opacity="0.25" transform="rotate(-30 270 200)" />
  </svg>
);

// 자기소개서 서류(글자 대신 흐린 줄)
export const Paper: React.FC<{ width?: number; lines?: number; written?: number }> = ({ width = 700, lines = 14, written }) => (
  <div style={{ width, height: width * 1.38, background: "#fbfbf8", boxShadow: "0 20px 50px rgba(0,0,0,.35)", position: "relative", padding: width * 0.08 }}>
    <div style={{ display: "flex", gap: width * 0.05 }}>
      <div style={{ width: width * 0.2, height: width * 0.25, background: "#e3e6e9" }} />
      <div style={{ flex: 1 }}>
        {[0.7, 0.5, 0.6].map((w, i) => (
          <div key={i} style={{ height: width * 0.022, width: `${w * 100}%`, background: "#c9ced3", marginBottom: width * 0.03, borderRadius: 4 }} />
        ))}
      </div>
    </div>
    <div style={{ marginTop: width * 0.06 }}>
      {Array.from({ length: lines }).map((_, i) => {
        const full = 0.55 + ((i * 37) % 40) / 100;
        const w = written === undefined ? full : Math.max(0, Math.min(full, written * lines * 0.9 - i));
        return <div key={i} style={{ height: width * 0.016, width: `${w * 100}%`, background: written === undefined ? "#d5d9dd" : "#2d4a7a", opacity: written === undefined ? 1 : 0.75, marginBottom: width * 0.034, borderRadius: 3, filter: "blur(0.6px)" }} />;
      })}
    </div>
  </div>
);

// 실제 기록해 앱 화면을 담는 휴대폰 틀(CSS로 그림 — 제조사 기기 이미지 안 씀)
// 원본 스크린샷(1320×2868)에서 아래 탭 바(현재 앱과 다름)는 잘라 보이지 않게 한다.
export const PhoneScreen: React.FC<{ src: string; width?: number; scroll?: number; visibleRatio?: number }> = ({
  src,
  width = 700,
  scroll = 0,
  visibleRatio = 1.9,
}) => {
  const imgH = (width * 2868) / 1320;
  const h = width * visibleRatio;
  return (
    <div
      style={{
        width: width + 36,
        height: h + 36,
        borderRadius: 86,
        background: "linear-gradient(145deg,#2c2f33,#0d0e10)",
        padding: 18,
        boxShadow: "0 40px 90px rgba(0,0,0,.55), inset 0 0 0 3px #3c4046",
      }}
    >
      <div style={{ width, height: h, borderRadius: 70, overflow: "hidden", position: "relative", background: "#fff" }}>
        <Img src={staticFile(src)} style={{ width, height: imgH, position: "absolute", top: -scroll, left: 0 }} />
      </div>
    </div>
  );
};

// 휴대폰 화면 위 작은 이름표(실제 메뉴 이름 그대로)
export const Chip: React.FC<{ text: string; sub?: string }> = ({ text, sub }) => (
  <div style={{ display: "inline-flex", alignItems: "center", gap: 14, fontFamily: FONT }}>
    {sub && (
      <span style={{ fontSize: 34, fontWeight: 600, color: "rgba(255,255,255,.75)", letterSpacing: 1 }}>{sub}</span>
    )}
    <span style={{ fontSize: 40, fontWeight: 800, color: "#fff", background: C.brand, padding: "10px 26px", borderRadius: 999 }}>{text}</span>
  </div>
);
