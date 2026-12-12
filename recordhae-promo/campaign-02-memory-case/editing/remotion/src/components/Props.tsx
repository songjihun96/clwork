import React from "react";
import { C } from "../theme";

// 의사봉 + 받침. angle: 들어 올린 각도(도, 0 = 받침에 닿음)
export const Gavel: React.FC<{ angle: number }> = ({ angle }) => (
  <svg viewBox="0 0 1080 1100" width={1080} height={1100} style={{ overflow: "visible" }}>
    <defs>
      <linearGradient id="gHead" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#a8693c" />
        <stop offset="0.35" stopColor="#d8955a" />
        <stop offset="1" stopColor="#4a2612" />
      </linearGradient>
      <linearGradient id="gHandle" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#c07d47" />
        <stop offset="1" stopColor="#5a2f16" />
      </linearGradient>
      <linearGradient id="block" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#8a5530" />
        <stop offset="1" stopColor="#2b150a" />
      </linearGradient>
      <radialGradient id="blockLight" cx="0.5" cy="0.3" r="0.6">
        <stop offset="0" stopColor={C.amber} stopOpacity="0.6" />
        <stop offset="1" stopColor={C.amber} stopOpacity="0" />
      </radialGradient>
    </defs>
    {/* 받침 */}
    <ellipse cx="540" cy="900" rx="330" ry="70" fill="#000" opacity="0.5" />
    <rect x="230" y="800" width="620" height="100" fill="url(#block)" />
    <ellipse cx="540" cy="900" rx="310" ry="52" fill="#2b150a" />
    <ellipse cx="540" cy="800" rx="310" ry="52" fill="#9a6238" />
    <ellipse cx="540" cy="800" rx="310" ry="52" fill="url(#blockLight)" />
    <ellipse cx="540" cy="800" rx="250" ry="38" fill="none" stroke="#5a341b" strokeWidth="3" opacity="0.6" />
    {/* 의사봉: 손잡이 끝(오른쪽 위)을 축으로 회전 */}
    <g transform={`rotate(${angle} 1000 640)`}>
      <rect x="520" y="618" width="500" height="44" rx="22" fill="url(#gHandle)" />
      <rect x="370" y="560" width="300" height="160" rx="40" fill="url(#gHead)" />
      <rect x="390" y="560" width="22" height="160" fill="#3a1d0c" opacity="0.6" />
      <rect x="628" y="560" width="22" height="160" fill="#3a1d0c" opacity="0.6" />
      <rect x="370" y="575" width="300" height="18" rx="9" fill="#fff" opacity="0.18" />
    </g>
  </svg>
);
