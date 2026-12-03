import React from "react";

// 증인 1 — 학생이 만든 라인트레이서 로봇(정면).
// 얼굴을 붙이지 않는다. 초음파 센서 원통 두 개가 원래 '눈'처럼 보이는 것만 쓴다.
// look: -1(아래를 봄) ~ 1(위를 봄) — 센서 모듈이 기울면 원통 안쪽이 위·아래로 보이는 정도
// wheel: 바퀴 회전(도) — 앞뒤로 굴러갈 때
export const Robot: React.FC<{ look?: number; wheel?: number; ledOn?: boolean; width?: number }> = ({
  look = 0,
  wheel = 0,
  ledOn = true,
  width = 600,
}) => {
  const ly = -look * 11; // 센서 원통 안쪽이 보이는 위치
  const tread = (wheel % 30) / 30;
  return (
    <svg viewBox="0 0 600 340" width={width} height={(width * 340) / 600} style={{ overflow: "visible" }}>
      <defs>
        <linearGradient id="acr" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#dff4ff" stopOpacity="0.55" />
          <stop offset="1" stopColor="#9fc6d8" stopOpacity="0.25" />
        </linearGradient>
        <linearGradient id="yel" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#c99a0e" />
          <stop offset="0.5" stopColor="#ffd23a" />
          <stop offset="1" stopColor="#b88a08" />
        </linearGradient>
        <linearGradient id="tire" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#0d0d0d" />
          <stop offset="0.45" stopColor="#3a3a3a" />
          <stop offset="1" stopColor="#0d0d0d" />
        </linearGradient>
        <radialGradient id="can" cx="0.5" cy="0.45" r="0.6">
          <stop offset="0" stopColor="#f4f6f8" />
          <stop offset="0.7" stopColor="#aeb6bd" />
          <stop offset="1" stopColor="#6d757c" />
        </radialGradient>
        <pattern id="mesh" width="6" height="6" patternUnits="userSpaceOnUse">
          <rect width="6" height="6" fill="#1b1d1f" />
          <circle cx="3" cy="3" r="1.4" fill="#4a4f54" />
        </pattern>
        <linearGradient id="pcbBlue" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2f6fd6" />
          <stop offset="1" stopColor="#1d4797" />
        </linearGradient>
        <filter id="soft" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="6" />
        </filter>
      </defs>

      {/* 바닥 그림자 */}
      <ellipse cx="300" cy="322" rx="290" ry="16" fill="#000" opacity="0.55" filter="url(#soft)" />

      {/* 점퍼선(뒤쪽) */}
      <g fill="none" strokeWidth="5" strokeLinecap="round">
        <path d="M230 92 C 200 20, 120 30, 150 104" stroke="#e8463a" />
        <path d="M262 92 C 250 0, 340 -6, 330 92" stroke="#f2c230" />
        <path d="M300 92 C 330 20, 430 26, 420 104" stroke="#2fa7e0" />
        <path d="M352 96 C 400 50, 470 70, 455 110" stroke="#5bc04a" />
      </g>

      {/* 윗판 위 아두이노 보드 */}
      <rect x="196" y="78" width="210" height="26" rx="3" fill="#1f7a4a" />
      <rect x="206" y="72" width="190" height="8" fill="#222" />
      {Array.from({ length: 18 }).map((_, i) => (
        <rect key={i} x={210 + i * 10.4} y={70} width="3" height="5" fill="#d9b44a" />
      ))}

      {/* 윗판 */}
      <rect x="70" y="102" width="460" height="16" rx="5" fill="url(#acr)" stroke="#eaf8ff" strokeOpacity="0.7" strokeWidth="2" />
      {/* 글자 없는 마스킹테이프 */}
      <rect x="240" y="104" width="120" height="12" rx="1" fill="#f3ecd8" opacity="0.92" transform="rotate(-1.5 300 110)" />

      {/* 황동 지지대 */}
      {[100, 500].map((x) => (
        <rect key={x} x={x - 5} y="118" width="10" height="92" fill="#b98f3c" />
      ))}

      {/* 바퀴 + 노란 모터 */}
      {[0, 1].map((side) => {
        const x = side === 0 ? 8 : 512;
        return (
          <g key={side}>
            <rect x={side === 0 ? 70 : 440} y="200" width="90" height="56" rx="6" fill="url(#yel)" />
            <rect x={x} y="140" width="80" height="176" rx="22" fill="url(#tire)" />
            {Array.from({ length: 7 }).map((_, i) => {
              const y = 150 + ((i + tread) / 7) * 156;
              return <rect key={i} x={x + 6} y={y} width="68" height="5" rx="2" fill="#000" opacity="0.55" />;
            })}
            <rect x={x + 26} y="214" width="28" height="28" rx="5" fill="#ffd23a" />
          </g>
        );
      })}

      {/* 아랫판 */}
      <rect x="60" y="206" width="480" height="18" rx="5" fill="url(#acr)" stroke="#eaf8ff" strokeOpacity="0.7" strokeWidth="2" />
      {/* 앞 볼 캐스터 */}
      <rect x="284" y="224" width="32" height="54" rx="6" fill="#8b9096" />
      <circle cx="300" cy="286" r="18" fill="#cfd4d8" />

      {/* 초음파 센서 모듈 — 위를 보면 조금 올라가고 아래를 보면 내려간다 */}
      <g transform={`translate(0 ${-look * 6})`}>
        <rect x="176" y="132" width="248" height="84" rx="6" fill="url(#pcbBlue)" />
        <rect x="280" y="138" width="40" height="12" rx="2" fill="#0e2a5c" />
        {[236, 364].map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy="176" r="48" fill="url(#can)" />
            <circle cx={cx} cy={176 + ly * 0.3} r="40" fill="#7f878e" />
            <circle cx={cx} cy={176 + ly} r="34" fill="url(#mesh)" />
            {/* 금속 테 하이라이트 */}
            <path d={`M ${cx - 38} ${160} A 42 42 0 0 1 ${cx + 20} ${136}`} stroke="#fff" strokeOpacity="0.8" strokeWidth="4" fill="none" />
          </g>
        ))}
        {/* 아주 작은 전원 LED */}
        <circle cx="300" cy="200" r="4" fill={ledOn ? "#ff3b30" : "#4a1210"} />
        {ledOn && <circle cx="300" cy="200" r="10" fill="#ff3b30" opacity="0.35" filter="url(#soft)" />}
      </g>
    </svg>
  );
};
