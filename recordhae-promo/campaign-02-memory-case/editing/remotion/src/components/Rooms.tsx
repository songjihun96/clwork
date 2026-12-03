import React from "react";
import { AbsoluteFill } from "remotion";
import { C, H, W } from "../theme";
import { ManFront } from "./Figures";
import { StudentBack } from "./Silhouettes";

// 면접실 — 차갑고 밝은 흰 방. 면접관 뒤 큰 창(역광). warm: S07에서 조금 따뜻하게(0~1)
export const InterviewRoom: React.FC<{ warm?: number; children?: React.ReactNode }> = ({ warm = 0, children }) => (
  <AbsoluteFill style={{ background: "#dfe6ea" }}>
    <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
      <defs>
        <linearGradient id="irWall" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#d4dde2" />
          <stop offset="1" stopColor="#eef2f4" />
        </linearGradient>
        <radialGradient id="irWin" cx="0.5" cy="0.45" r="0.6">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#e6f1f8" />
        </radialGradient>
        <linearGradient id="irTable" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#e6d3b5" />
          <stop offset="1" stopColor="#c9ab83" />
        </linearGradient>
        <filter id="irBloom">
          <feGaussianBlur stdDeviation="24" />
        </filter>
      </defs>
      <rect width={W} height={H} fill="url(#irWall)" />
      {/* 창 + 블라인드 */}
      <rect x="150" y="260" width="780" height="900" fill="url(#irWin)" />
      {Array.from({ length: 16 }).map((_, i) => (
        <rect key={i} x="150" y={260 + i * 30} width="780" height="12" fill="#cfd8de" opacity="0.85" />
      ))}
      <rect x="150" y="260" width="780" height="900" fill="#ffffff" opacity="0.55" filter="url(#irBloom)" />
      <rect x="140" y="250" width="800" height="920" fill="none" stroke="#b9c4cb" strokeWidth="14" />
      {/* 벽시계(작게) */}
      <circle cx="990" cy="190" r="56" fill="#2b3036" />
      <circle cx="990" cy="190" r="48" fill="#f7f8f9" />
      <line x1="990" y1="190" x2="1012" y2="172" stroke="#1c1f22" strokeWidth="6" strokeLinecap="round" />
      <line x1="990" y1="190" x2="968" y2="160" stroke="#1c1f22" strokeWidth="4" strokeLinecap="round" />
      <circle cx="990" cy="190" r="4" fill="#d63a2f" />
      {/* 테이블 */}
      <polygon points={`-40,1380 ${W + 40},1380 ${W + 160},${H} -160,${H}`} fill="url(#irTable)" />
      <rect x="-40" y="1372" width={W + 80} height="14" fill="#f3e6d1" />
      {/* 물컵 */}
      <rect x="120" y="1250" width="70" height="130" rx="8" fill="#ffffff" opacity="0.5" stroke="#cdd6dc" strokeWidth="3" />
    </svg>
    {children}
    <AbsoluteFill style={{ background: `rgba(255,170,90,${0.09 * warm})`, mixBlendMode: "multiply" }} />
    <AbsoluteFill style={{ background: `rgba(255,190,120,${0.08 * warm})` }} />
  </AbsoluteFill>
);

// 면접관(창 앞, 역광) — 판사와 같은 몸
export const Interviewer: React.FC<{ x?: number; y?: number; width?: number; nod?: number; glintColor?: string; glint?: number }> = ({
  x = 140,
  y = 560,
  width = 800,
  nod = 0,
  glintColor = "#ffffff",
  glint = 0.7,
}) => (
  <div style={{ position: "absolute", left: x, top: y }}>
    <ManFront kind="suit" width={width} rim="#ffffff" nod={nod} glintColor={glintColor} glint={glint} />
  </div>
);

// 면접실 OTS: 도윤 뒤에서 면접관을 본다
export const InterviewOTS: React.FC<{ warm?: number; lean?: number; nod?: number; phone?: number; glintColor?: string }> = ({
  warm = 0,
  lean = 0,
  nod = 0,
  phone = 0,
  glintColor,
}) => (
  <InterviewRoom warm={warm}>
    <Interviewer x={290} y={640} width={500} nod={nod} glintColor={glintColor} />
    {/* 면접관 쪽 서류 */}
    <div style={{ position: "absolute", left: 380, top: 1330, width: 300, height: 60, background: "#fbfbf8", transform: "perspective(600px) rotateX(60deg)", boxShadow: "0 4px 10px rgba(0,0,0,.2)" }} />
    {/* 도윤 휴대폰(뒷면) */}
    {phone > 0 && (
      <div
        style={{
          position: "absolute",
          left: 690,
          top: 1260 - phone * 170,
          width: 120,
          height: 230,
          borderRadius: 22,
          background: "linear-gradient(160deg,#2a2d31,#0b0c0d)",
          boxShadow: `0 0 ${40 * phone}px rgba(242,101,34,${0.5 * phone})`,
          transform: "rotate(-8deg)",
        }}
      />
    )}
    <StudentBack x={-20} y={1150} scale={1.6} lean={lean} rim="#ffffff" />
  </InterviewRoom>
);

// 판사석(높은 나무 단) — 아래쪽 가득
export const JudgeBench: React.FC<{ top: number }> = ({ top }) => (
  <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
    <defs>
      <linearGradient id="jbFront" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#5d3a22" />
        <stop offset="1" stopColor="#1a0e07" />
      </linearGradient>
    </defs>
    <rect x="-20" y={top} width={W + 40} height="36" fill="#7a4c2c" />
    <rect x="-20" y={top + 36} width={W + 40} height={H} fill="url(#jbFront)" />
    {[0, 1, 2, 3].map((i) => (
      <rect key={i} x={30 + i * 262} y={top + 90} width="232" height="600" rx="6" fill="none" stroke="#7a4c2c" strokeOpacity="0.5" strokeWidth="4" />
    ))}
  </svg>
);

// 판사(법복) — 판사석 뒤, 머리 뒤 스포트로 역광
export const Judge: React.FC<{ x?: number; y?: number; width?: number; nod?: number; glint?: number; glintColor?: string; tilt?: number }> = ({
  x = 140,
  y = 520,
  width = 800,
  nod = 0,
  glint = 0.7,
  glintColor = "#ffd9a8",
  tilt = 0,
}) => (
  <div style={{ position: "absolute", left: x, top: y }}>
    <ManFront kind="robe" width={width} rim={C.amber} nod={nod} glint={glint} glintColor={glintColor} tilt={tilt} />
  </div>
);

// 법정 전체(정면, 위에서) — 판사석·증인석·검사석·피고인석·방청석
export const CourtWide: React.FC<{ light?: number; children?: React.ReactNode }> = ({ light = 1, children }) => (
  <AbsoluteFill>
    {children}
    <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
      <defs>
        <radialGradient id="cwHalo" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor={C.amber} stopOpacity={0.7 * light} />
          <stop offset="1" stopColor={C.amber} stopOpacity="0" />
        </radialGradient>
        <linearGradient id="cwWood" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#6b4329" />
          <stop offset="1" stopColor="#2a170d" />
        </linearGradient>
      </defs>
      {/* 판사 뒤 후광 */}
      <ellipse cx="540" cy="560" rx="300" ry="260" fill="url(#cwHalo)" />
      {/* 판사(작게) */}
      <ellipse cx="540" cy="560" rx="58" ry="70" fill="#070505" />
      <path d="M430 700 C 440 640, 490 620, 540 620 C 590 620, 640 640, 650 700 Z" fill="#050404" />
      {/* 판사석 */}
      <rect x="200" y="680" width="680" height="300" fill="url(#cwWood)" />
      <rect x="190" y="668" width="700" height="22" fill="#8a5a36" />
      {/* 증인석(가운데 아래) */}
      <rect x="440" y="1080" width="200" height="120" fill="url(#cwWood)" />
      <rect x="430" y="1072" width="220" height="12" fill="#8a5a36" />
      {/* 검사석(왼쪽) · 피고인석(오른쪽) */}
      <polygon points="40,1220 380,1180 380,1320 40,1380" fill="url(#cwWood)" />
      <polygon points="1040,1220 700,1180 700,1320 1040,1380" fill="url(#cwWood)" />
      {/* 검사(작게) · 도윤(작게) — 뒷모습 */}
      <ellipse cx="200" cy="1140" rx="34" ry="40" fill="#060505" />
      <path d="M140 1220 C 150 1180, 175 1172, 200 1172 C 225 1172, 250 1180, 260 1220 Z" fill="#060505" />
      <ellipse cx="880" cy="1140" rx="32" ry="38" fill="#060505" />
      <path d="M820 1220 C 830 1180, 855 1172, 880 1172 C 905 1172, 930 1180, 940 1220 Z" fill="#0d1420" />
      {/* 서기 책상 + 녹색 스탠드 */}
      <rect x="960" y="1150" width="120" height="60" fill="#3d2416" />
      <ellipse cx="1010" cy="1140" rx="30" ry="12" fill="#1f5a3a" />
      {/* 방청석 머리들 */}
      {Array.from({ length: 4 }).map((_, row) =>
        Array.from({ length: 9 }).map((__, i) => {
          const y = 1560 + row * 110;
          const x = 60 + i * 120 + (row % 2) * 60;
          const r = 44 + row * 4;
          return (
            <g key={`${row}-${i}`}>
              <ellipse cx={x} cy={y} rx={r} ry={r * 1.15} fill="#050404" />
              <path d={`M${x - r * 1.9} ${y + r * 2.2} C ${x - r * 1.5} ${y + r * 0.9}, ${x + r * 1.5} ${y + r * 0.9}, ${x + r * 1.9} ${y + r * 2.2} Z`} fill="#050404" />
              <path d={`M${x - r * 0.9} ${y - r * 0.6} A ${r} ${r * 1.15} 0 0 1 ${x + r * 0.9} ${y - r * 0.6}`} stroke={C.amber} strokeOpacity={0.25 * light} strokeWidth="4" fill="none" />
            </g>
          );
        }),
      )}
    </svg>
  </AbsoluteFill>
);
