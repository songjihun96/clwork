import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { FONT, H, W } from "../theme";

// 필름 그레인 + 비네트 — 모든 장면 위에
export const FilmLook: React.FC<{ vignette?: number }> = ({ vignette = 0.75 }) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <AbsoluteFill
        style={{ background: `radial-gradient(ellipse 75% 60% at 50% 45%, rgba(0,0,0,0) 40%, rgba(0,0,0,${vignette}) 100%)` }}
      />
      <svg width={W} height={H} style={{ position: "absolute", inset: 0, opacity: 0.13, mixBlendMode: "overlay" }}>
        <filter id="grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed={frame % 24} stitchTiles="stitch" />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width={W} height={H} filter="url(#grain)" />
      </svg>
    </AbsoluteFill>
  );
};

// 한국어 자막 — 화면 높이 약 72% 지점(쇼츠 아래 버튼 영역 위)
export const Subtitle: React.FC<{ text: string; from: number; dur: number }> = ({ text, from, dur }) => {
  const frame = useCurrentFrame();
  const f = frame - from;
  if (f < 0 || f > dur) return null;
  const op = interpolate(f, [0, 3, dur - 3, dur], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div
      style={{
        position: "absolute",
        left: 90,
        right: 90,
        top: 1415,
        textAlign: "center",
        fontFamily: FONT,
        fontWeight: 700,
        fontSize: 52,
        lineHeight: 1.45,
        color: "#fff",
        letterSpacing: -0.5,
        textShadow: "0 2px 4px rgba(0,0,0,.9), 0 0 20px rgba(0,0,0,.7)",
        opacity: op,
        wordBreak: "keep-all",
      }}
    >
      <span style={{ background: "rgba(0,0,0,.42)", padding: "4px 18px", borderRadius: 12, boxDecorationBreak: "clone", WebkitBoxDecorationBreak: "clone" }}>
        {text}
      </span>
    </div>
  );
};

// 카메라: 장면 전체를 확대·이동(푸시인·흔들림)
export const Camera: React.FC<{ scale: number; x?: number; y?: number; ox?: number; oy?: number; children: React.ReactNode }> = ({
  scale,
  x = 0,
  y = 0,
  ox = 50,
  oy = 50,
  children,
}) => (
  <AbsoluteFill style={{ transform: `translate(${x}px, ${y}px) scale(${scale})`, transformOrigin: `${ox}% ${oy}%` }}>
    {children}
  </AbsoluteFill>
);
