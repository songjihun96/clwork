import React from "react";

// 앞에서 보지만 '역광'이라 얼굴이 어둠에 묻힌 사람. 얼굴 생김새는 그리지 않는다.
// 면접관과 판사는 같은 몸·같은 머리 가르마·같은 무테안경(빛만 반짝) — 옷만 다르다.
export type FrontKind = "suit" | "robe" | "clerk";

export const ManFront: React.FC<{
  kind: FrontKind;
  rim?: string; // 테두리 빛 색
  glint?: number; // 안경 반짝임 0~1
  glintColor?: string;
  nod?: number; // 고개 끄덕임(아래로 px)
  tilt?: number;
  width?: number;
}> = ({ kind, rim = "#ffffff", glint = 0.6, glintColor = "#ffffff", nod = 0, tilt = 0, width = 800 }) => {
  const id = `mf-${kind}`;
  const round = kind === "clerk";
  return (
    <svg viewBox="0 0 800 900" width={width} height={(width * 900) / 800} style={{ overflow: "visible" }}>
      <defs>
        <filter id={`${id}-blur`} x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="5" />
        </filter>
      </defs>
      {/* 몸 */}
      {kind === "robe" ? (
        <g>
          <path d="M0 900 C 10 640, 120 520, 300 500 L 500 500 C 680 520, 790 640, 800 900 Z" fill="#050505" />
          {/* 법복 앞섶의 자주색 띠 */}
          <path d="M330 520 L 372 900 M 470 520 L 428 900" stroke="#4a1424" strokeWidth="26" />
          <path d="M318 508 L 400 600 L 482 508" fill="none" stroke="#d8dde2" strokeOpacity="0.35" strokeWidth="10" />
        </g>
      ) : kind === "suit" ? (
        <g>
          <path d="M40 900 C 50 660, 150 545, 300 520 L 500 520 C 650 545, 750 660, 760 900 Z" fill="#14171b" />
          <path d="M330 522 L 400 640 L 470 522" fill="#d8dde2" opacity="0.55" />
          <path d="M392 560 L 408 560 L 416 760 L 400 790 L 384 760 Z" fill="#1d2a44" />
          <path d="M300 522 L 380 700 L 330 900 M 500 522 L 420 700 L 470 900" stroke="#0a0c0f" strokeWidth="8" fill="none" />
        </g>
      ) : (
        <g>
          <path d="M60 900 C 70 670, 160 560, 300 535 L 500 535 C 640 560, 730 670, 740 900 Z" fill="#e8ecef" opacity="0.18" />
          <path d="M120 900 C 130 690, 200 590, 320 560 L 480 560 C 600 590, 670 690, 680 900 Z" fill="#0f1522" />
          <path d="M340 545 L 400 620 L 460 545" fill="#d8dde2" opacity="0.5" />
        </g>
      )}
      <path
        d="M40 900 C 50 660, 150 545, 300 520 L 500 520 C 650 545, 750 660, 760 900"
        fill="none"
        stroke={rim}
        strokeOpacity="0.35"
        strokeWidth="6"
        filter={`url(#${id}-blur)`}
      />
      <g transform={`translate(0 ${nod}) rotate(${tilt} 400 470)`}>
        {/* 목 */}
        <rect x="345" y="400" width="110" height="130" rx="34" fill="#0b0807" />
        {/* 머리 */}
        <ellipse cx="400" cy="300" rx="132" ry="160" fill="#0b0807" />
        {/* 귀 */}
        <ellipse cx="268" cy="320" rx="18" ry="36" fill="#0b0807" />
        <ellipse cx="532" cy="320" rx="18" ry="36" fill="#0b0807" />
        {/* 머리카락: 옆 가르마(면접관·판사) / 단정한 가르마(서기) */}
        {round ? (
          <path d="M268 280 C 262 160, 330 128, 400 128 C 470 128, 540 160, 532 280 C 500 200, 420 190, 380 186 C 330 190, 290 220, 268 280 Z" fill="#050404" />
        ) : (
          <path d="M268 286 C 256 170, 320 126, 410 128 C 490 132, 545 180, 532 290 C 520 220, 470 186, 420 180 L 350 176 C 310 190, 280 230, 268 286 Z" fill="#141210" />
        )}
        {/* 반백 머리 결에 닿는 빛 */}
        <path
          d={round ? "M268 280 C 262 160, 330 128, 400 128 C 470 128, 540 160, 532 280" : "M268 286 C 256 170, 320 126, 410 128 C 490 132, 545 180, 532 290"}
          fill="none"
          stroke={rim}
          strokeOpacity={round ? 0.35 : 0.55}
          strokeWidth="7"
          filter={`url(#${id}-blur)`}
        />
        {/* 안경 — 테만 빛을 받는다 */}
        <g opacity={0.25 + 0.75 * glint}>
          {round ? (
            <>
              <circle cx="350" cy="312" r="42" fill="none" stroke={glintColor} strokeWidth="5" strokeOpacity="0.7" />
              <circle cx="450" cy="312" r="42" fill="none" stroke={glintColor} strokeWidth="5" strokeOpacity="0.7" />
              <path d="M392 308 L 408 308" stroke={glintColor} strokeWidth="5" strokeOpacity="0.7" />
            </>
          ) : (
            <>
              <rect x="300" y="290" width="88" height="50" rx="16" fill="none" stroke={glintColor} strokeWidth="3" strokeOpacity="0.55" />
              <rect x="412" y="290" width="88" height="50" rx="16" fill="none" stroke={glintColor} strokeWidth="3" strokeOpacity="0.55" />
              <path d="M388 306 Q 400 298 412 306" stroke={glintColor} strokeWidth="3" strokeOpacity="0.55" fill="none" />
            </>
          )}
          {/* 반짝 */}
          <path d={round ? "M322 290 L 340 280" : "M318 300 L 346 294"} stroke={glintColor} strokeWidth="6" strokeLinecap="round" opacity={glint} />
          <path d={round ? "M422 290 L 440 280" : "M430 300 L 458 294"} stroke={glintColor} strokeWidth="6" strokeLinecap="round" opacity={glint} />
        </g>
      </g>
    </svg>
  );
};

// 위에서 내려다본 도윤(04E·05A)
export const StudentTop: React.FC<{ width?: number; look?: number }> = ({ width = 300, look = 0 }) => (
  <svg viewBox="0 0 300 260" width={width} height={(width * 260) / 300} style={{ overflow: "visible" }}>
    {/* 어깨·재킷 */}
    <ellipse cx="150" cy="170" rx="140" ry="70" fill="#121a2c" />
    {/* 팔 */}
    <rect x="20" y="120" width="56" height="130" rx="26" fill="#0f1626" transform="rotate(-12 48 120)" />
    <rect x="224" y="120" width="56" height="130" rx="26" fill="#0f1626" transform="rotate(12 252 120)" />
    {/* 머리(위에서) */}
    <ellipse cx="150" cy={140 - look * 10} rx="62" ry="70" fill="#0a0908" />
    <path d={`M100 ${120 - look * 10} C 120 ${92 - look * 10}, 180 ${92 - look * 10}, 200 ${120 - look * 10}`} stroke="#3a3330" strokeWidth="5" fill="none" />
  </svg>
);
