import React from "react";

// 사람은 '뒤에서 본 실루엣'으로만 그린다(얼굴 없음). 테두리에만 앰버 림라이트.
type Props = { x: number; y: number; scale?: number; lean?: number; tilt?: number; rim?: string };

// 도윤 — 짧은 머리, 교복 재킷 어깨, 셔츠 깃
export const StudentBack: React.FC<Props> = ({ x, y, scale = 1, lean = 0, tilt = 0, rim = "#ffb35c" }) => (
  <svg
    viewBox="0 0 700 760"
    width={700 * scale}
    height={760 * scale}
    style={{ position: "absolute", left: x, top: y, overflow: "visible" }}
  >
    <defs>
      <filter id="stRim" x="-10%" y="-10%" width="120%" height="120%">
        <feGaussianBlur stdDeviation="3" />
      </filter>
    </defs>
    <g transform={`translate(0 ${-lean * 18}) `}>
      {/* 어깨·재킷 */}
      <path d="M20 760 C 30 560, 110 470, 250 440 L 450 440 C 590 470, 670 560, 680 760 Z" fill="#0d1420" />
      <path d="M20 760 C 30 560, 110 470, 250 440 L 450 440 C 590 470, 670 560, 680 760" fill="none" stroke={rim} strokeOpacity="0.55" strokeWidth="5" filter="url(#stRim)" />
      {/* 셔츠 깃 */}
      <path d="M268 444 L 350 470 L 432 444 L 420 420 L 280 420 Z" fill="#d9dde2" opacity="0.5" />
      {/* 목 */}
      <rect x="296" y="360" width="108" height="90" rx="30" fill="#120c09" />
      {/* 머리 — 앞으로 숙일수록 위로 */}
      <g transform={`rotate(${tilt} 350 380) translate(0 ${lean * 10})`}>
        <ellipse cx="350" cy="250" rx="140" ry="158" fill="#0a0908" />
        {/* 짧은 머리카락 결 */}
        <path d="M212 230 C 220 110, 300 80, 360 84 C 440 88, 500 140, 492 236" fill="none" stroke={rim} strokeOpacity="0.45" strokeWidth="6" filter="url(#stRim)" />
        <ellipse cx="212" cy="270" rx="16" ry="34" fill="#1a110c" />
        <ellipse cx="488" cy="270" rx="16" ry="34" fill="#1a110c" />
      </g>
    </g>
  </svg>
);

// 검사 — 턱선 단발, 정장 어깨
export const ProsecutorBack: React.FC<Props> = ({ x, y, scale = 1, lean = 0, tilt = 0, rim = "#ffb35c" }) => (
  <svg
    viewBox="0 0 700 760"
    width={700 * scale}
    height={760 * scale}
    style={{ position: "absolute", left: x, top: y, overflow: "visible" }}
  >
    <defs>
      <filter id="prRim" x="-10%" y="-10%" width="120%" height="120%">
        <feGaussianBlur stdDeviation="3" />
      </filter>
    </defs>
    <g transform={`translate(0 ${-lean * 18})`}>
      <path d="M40 760 C 50 580, 130 490, 260 462 L 440 462 C 570 490, 650 580, 660 760 Z" fill="#0b0b0d" />
      <path d="M40 760 C 50 580, 130 490, 260 462 L 440 462 C 570 490, 650 580, 660 760" fill="none" stroke={rim} strokeOpacity="0.5" strokeWidth="5" filter="url(#prRim)" />
      <rect x="306" y="380" width="88" height="90" rx="28" fill="#120c09" />
      <g transform={`rotate(${tilt} 350 400)`}>
        {/* 단발: 아래가 안쪽으로 말림 */}
        <path d="M206 250 C 200 120, 290 80, 350 80 C 410 80, 500 120, 494 250 C 492 330, 480 380, 452 404 C 420 420, 280 420, 248 404 C 220 380, 208 330, 206 250 Z" fill="#070606" />
        <path d="M206 250 C 200 120, 290 80, 350 80 C 410 80, 500 120, 494 250 C 492 330, 480 380, 452 404" fill="none" stroke={rim} strokeOpacity="0.5" strokeWidth="6" filter="url(#prRim)" />
      </g>
    </g>
  </svg>
);
