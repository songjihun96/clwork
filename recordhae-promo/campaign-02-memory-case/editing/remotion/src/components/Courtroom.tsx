import React from "react";
import { random, useCurrentFrame } from "remotion";
import { C, FONT, H, W } from "../theme";

// 법정 뒷벽 — 호두나무 판넬, 위쪽 몰딩, 따뜻한 안개
export const CourtWall: React.FC<{ dim?: number }> = ({ dim = 1 }) => {
  const panels = 7;
  return (
    <div style={{ position: "absolute", inset: 0, background: C.walnutDark, filter: `brightness(${dim})` }}>
      <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
        <defs>
          <linearGradient id="wood" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#2a170e" />
            <stop offset="0.5" stopColor="#3d2416" />
            <stop offset="1" stopColor="#26150c" />
          </linearGradient>
          <linearGradient id="fadeTop" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#000" stopOpacity="0.95" />
            <stop offset="0.45" stopColor="#000" stopOpacity="0.15" />
            <stop offset="1" stopColor="#000" stopOpacity="0.7" />
          </linearGradient>
        </defs>
        {Array.from({ length: panels }).map((_, i) => {
          const pw = W / panels;
          return (
            <g key={i}>
              <rect x={i * pw} y={0} width={pw} height={H} fill="url(#wood)" />
              <rect x={i * pw + 18} y={260} width={pw - 36} height={760} rx="4" fill="none" stroke="#5a3824" strokeOpacity="0.55" strokeWidth="3" />
              <rect x={i * pw + 30} y={272} width={pw - 60} height={736} rx="3" fill="#000" opacity="0.12" />
              <rect x={i * pw} y={0} width="3" height={H} fill="#140a05" />
            </g>
          );
        })}
        {/* 몰딩 */}
        <rect x="0" y="200" width={W} height="26" fill="#4d2f1d" />
        <rect x="0" y="226" width={W} height="6" fill="#1a0e07" />
        <rect x="0" y="1060" width={W} height="20" fill="#4d2f1d" />
        <rect x="0" y="0" width={W} height={H} fill="url(#fadeTop)" />
      </svg>
      {/* 높은 창에서 들어오는 차가운 빛줄기 */}
      <div
        style={{
          position: "absolute",
          left: -200,
          top: -100,
          width: 700,
          height: 1500,
          background: "linear-gradient(160deg, rgba(159,182,200,0.16), rgba(159,182,200,0) 70%)",
          transform: "skewX(-18deg)",
          filter: "blur(20px)",
        }}
      />
    </div>
  );
};

// 위에서 떨어지는 스포트라이트 + 빛 속 먼지
export const Spotlight: React.FC<{ on: number; cx?: number; topY?: number; bottomY?: number; spread?: number }> = ({
  on,
  cx = W / 2,
  topY = -50,
  bottomY = 1250,
  spread = 420,
}) => {
  const frame = useCurrentFrame();
  if (on <= 0) return null;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: on, pointerEvents: "none" }}>
      <svg width={W} height={H} style={{ position: "absolute", inset: 0, mixBlendMode: "screen" }}>
        <defs>
          <linearGradient id="cone" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={C.amber} stopOpacity="0.5" />
            <stop offset="1" stopColor={C.amber} stopOpacity="0.12" />
          </linearGradient>
          <filter id="coneBlur">
            <feGaussianBlur stdDeviation="18" />
          </filter>
          <radialGradient id="pool" cx="0.5" cy="0.5" r="0.5">
            <stop offset="0" stopColor={C.amber} stopOpacity="0.55" />
            <stop offset="1" stopColor={C.amber} stopOpacity="0" />
          </radialGradient>
        </defs>
        <polygon
          points={`${cx - 60},${topY} ${cx + 60},${topY} ${cx + spread},${bottomY} ${cx - spread},${bottomY}`}
          fill="url(#cone)"
          filter="url(#coneBlur)"
        />
        <ellipse cx={cx} cy={bottomY} rx={spread * 1.05} ry={70} fill="url(#pool)" />
        {Array.from({ length: 40 }).map((_, i) => {
          const y0 = random(`dy${i}`) * (bottomY - topY) + topY;
          const y = topY + ((y0 - topY + frame * (0.6 + random(`ds${i}`) * 0.8)) % (bottomY - topY));
          const half = 60 + ((spread - 60) * (y - topY)) / (bottomY - topY);
          const x = cx + (random(`dx${i}`) * 2 - 1) * half * 0.85 + Math.sin(frame / 20 + i) * 6;
          return <circle key={i} cx={x} cy={y} r={1 + random(`dr${i}`) * 2.2} fill="#ffe7c2" opacity={0.25 + random(`do${i}`) * 0.5} />;
        })}
      </svg>
    </div>
  );
};

// 증인석 — 앞판 + 윗면 + 작은 탁상 마이크 + 명패
export const WitnessStand: React.FC<{ topY?: number; plate?: [string, string]; lit?: number }> = ({
  topY = 1150,
  plate,
  lit = 1,
}) => (
  <div style={{ position: "absolute", inset: 0 }}>
    <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
      <defs>
        <linearGradient id="standFront" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#5a3721" />
          <stop offset="1" stopColor="#1c0f08" />
        </linearGradient>
        <linearGradient id="standTop" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#8a5a36" />
          <stop offset="1" stopColor="#5d3a22" />
        </linearGradient>
        <radialGradient id="topLight" cx="0.5" cy="0.2" r="0.7">
          <stop offset="0" stopColor={C.amber} stopOpacity={0.55 * lit} />
          <stop offset="1" stopColor={C.amber} stopOpacity="0" />
        </radialGradient>
      </defs>
      {/* 윗면 */}
      <polygon points={`90,${topY} 990,${topY} 1050,${topY + 60} 30,${topY + 60}`} fill="url(#standTop)" />
      <polygon points={`90,${topY} 990,${topY} 1050,${topY + 60} 30,${topY + 60}`} fill="url(#topLight)" />
      <rect x="30" y={topY + 60} width="1020" height="14" fill="#2b190e" />
      {/* 앞판 */}
      <rect x="40" y={topY + 74} width="1000" height={H - topY} fill="url(#standFront)" />
      {[0, 1, 2].map((i) => (
        <rect key={i} x={80 + i * 320} y={topY + 120} width="280" height="560" rx="6" fill="none" stroke="#6e4529" strokeOpacity="0.5" strokeWidth="3" />
      ))}
      {/* 탁상 마이크(목 굽은) */}
      <g opacity={0.35 + 0.65 * lit}>
        <ellipse cx="860" cy={topY + 36} rx="46" ry="10" fill="#111" />
        <path d={`M860 ${topY + 34} C 860 ${topY - 90}, 800 ${topY - 120}, 760 ${topY - 110}`} stroke="#2a2a2a" strokeWidth="9" fill="none" />
        <rect x="726" y={topY - 126} width="42" height="26" rx="10" fill="#1a1a1a" transform={`rotate(-14 747 ${topY - 113})`} />
      </g>
    </svg>
    {plate && (
      <div
        style={{
          position: "absolute",
          left: W / 2 - 230,
          top: topY + 76,
          width: 460,
          padding: "10px 0 12px",
          background: "linear-gradient(#c9a35e,#8e6a2e)",
          borderRadius: 6,
          boxShadow: "0 6px 18px rgba(0,0,0,.6), inset 0 1px 0 rgba(255,255,255,.4)",
          textAlign: "center",
          fontFamily: FONT,
          color: "#2a1a08",
          filter: `brightness(${0.45 + 0.55 * lit})`,
        }}
      >
        <div style={{ fontSize: 26, fontWeight: 700, letterSpacing: 6, opacity: 0.8 }}>{plate[0]}</div>
        <div style={{ fontSize: 40, fontWeight: 800, letterSpacing: 1, marginTop: 2 }}>{plate[1]}</div>
      </div>
    )}
  </div>
);
