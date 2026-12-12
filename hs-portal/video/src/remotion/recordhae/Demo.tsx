// 기록해 학교·교사용 영상의 기능 시연 장면 틀. UDJ 학교용 영상(school/Demo.tsx)과 같은 배치를 쓰되,
// 기록해 화면 캡처(rh_*)·주소(diary.ggm.kr)·로고를 쓴다.
import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { C, FONT } from "../theme";
import { prog, Rect, sceneFade, SceneT } from "../lib";
import { BrowserFrame, Layer, Mapper } from "../components/BrowserFrame";
import { BrandMark, Subtitles } from "../components/UI";
import { Icon } from "../components/Icons";
import metaJson from "./meta.json";

export const SITE = "diary.ggm.kr";
type Shot = { h: number; url: string; scrollY?: number };
const META = metaJson as unknown as { shots: Record<string, Shot>; rects: Record<string, Rect> };
const PROD_H: Record<string, number> = { prod_landing: 3705, prod_landing_top: 900 };

/** 캡처 때 기록한 요소 위치(문서 좌표). shot 을 주면 그 화면의 스크롤만큼 뺀다(화면 일부만 찍은 경우). */
export const R = (k: string, shot?: string): Rect => {
  const r = META.rects[k] ?? { x: 0, y: 0, w: 0, h: 0 };
  const dy = shot ? META.shots[shot]?.scrollY ?? 0 : 0;
  return { ...r, y: r.y - dy };
};
export const H = (shot: string) => META.shots[shot]?.h ?? 900;
const masksOf = (prefix: string, shot: string) =>
  Object.keys(META.rects).filter((k) => k.startsWith(prefix + ".")).map((k) => R(k, shot));

/** 영상에서 가리는 금액(테스트 환경 기본값이라 실제 운영 금액과 다를 수 있다) */
const PriceMask: React.FC<{ m: Mapper; r: Rect }> = ({ m, r }) => {
  const q = m.rect({ x: r.x - 2, y: r.y - 3, w: r.w + 4, h: r.h + 6 });
  return (
    <div style={{ position: "absolute", left: q.x, top: q.y, width: q.w, height: q.h, borderRadius: 6 * m.scale,
      background: "#e9e2df", display: "grid", placeItems: "center", overflow: "hidden" }}>
      <span style={{ fontFamily: FONT, fontWeight: 700, color: C.muted, fontSize: Math.min(q.h * 0.62, 11 * m.scale), whiteSpace: "nowrap" }}>금액 가림</span>
    </div>
  );
};

export type DemoLayer = Omit<Layer, "name" | "h" | "url"> & { shot: string; prod?: boolean; url?: string; mask?: string };

export function toLayer(l: DemoLayer): Layer & { prod?: boolean } {
  if (l.prod) return { ...l, name: "rhp_" + l.shot, h: PROD_H[l.shot] ?? 900, url: l.url ?? `${SITE}/`, prod: true };
  const m = META.shots[l.shot];
  if (!m) throw new Error("unknown shot " + l.shot);
  const masks = l.mask ? masksOf(l.mask, l.shot) : [];
  const overlay = masks.length
    ? (mp: Mapper, f: number) => (<>{masks.map((r, i) => <PriceMask key={i} m={mp} r={r} />)}{l.overlay?.(mp, f)}</>)
    : l.overlay;
  return { ...l, overlay, name: "rh_" + l.shot, h: m.h, url: l.url ?? `${SITE}${m.url === "/" ? "" : m.url}` };
}

export const FR = { x: 600, y: 92, w: 1250 };
export type Step = { label: string; at: number };
export type Spec = {
  chapter: string; icon: string; title: string; desc: string;
  steps?: Step[]; use?: string; who?: string; ai?: [number, number];
  layers: DemoLayer[];
};

/** 기록해 로고: "기록해" + ㅇㅈ 마크(사이트 헤더와 같은 모양) */
export const RhLockup: React.FC<{ size?: number; color?: string }> = ({ size = 30, color = C.ink }) => (
  <div style={{ display: "flex", alignItems: "center", gap: size * 0.32, fontFamily: FONT, color }}>
    <span style={{ fontSize: size * 0.86, fontWeight: 850, letterSpacing: -0.5 }}>기록해</span>
    <BrandMark size={size} />
  </div>
);

const SidePanel: React.FC<{ spec: Spec }> = ({ spec }) => {
  const f = useCurrentFrame();
  const a = prog(f, 4, 22), b = prog(f, 12, 22);
  const steps = spec.steps ?? [];
  const cur = steps.reduce((acc, s, i) => (f >= s.at ? i : acc), -1);
  return (
    <div style={{ position: "absolute", left: 80, top: 140, width: 470, fontFamily: FONT }}>
      <div style={{ opacity: a, display: "flex", alignItems: "center", gap: 12, marginBottom: 16 }}>
        <div style={{ width: 50, height: 50, borderRadius: 15, background: C.accentSoft, display: "grid", placeItems: "center" }}>
          <Icon name={spec.icon} size={29} color={C.accent} />
        </div>
        <span style={{ fontSize: 19, fontWeight: 700, color: C.accent, letterSpacing: 0.5 }}>{spec.chapter}</span>
      </div>
      {spec.who && (
        <div style={{ opacity: a, display: "inline-block", fontSize: 17, fontWeight: 750, color: C.steel, background: C.surface,
          border: `1.5px solid ${C.line}`, borderRadius: 999, padding: "5px 14px", marginBottom: 12 }}>{spec.who}</div>
      )}
      <div style={{ opacity: a, transform: `translateY(${(1 - a) * 18}px)`, fontSize: 52, fontWeight: 850, color: C.ink,
        letterSpacing: -1.5, lineHeight: 1.15, wordBreak: "keep-all" }}>{spec.title}</div>
      <div style={{ opacity: b, fontSize: 23, fontWeight: 500, color: C.steel, marginTop: 14, lineHeight: 1.5, wordBreak: "keep-all" }}>
        {spec.desc}
      </div>
      {steps.length > 0 && (
        <div style={{ marginTop: 26, display: "grid", gap: 9 }}>
          <div style={{ fontSize: 16, fontWeight: 700, color: C.muted, letterSpacing: 1 }}>사용 방법</div>
          {steps.map((s, i) => {
            const on = i === cur, done = i < cur;
            const sa = prog(f, 20 + i * 4, 14);
            return (
              <div key={s.label} style={{ opacity: sa, display: "flex", alignItems: "center", gap: 12, padding: "9px 14px", borderRadius: 12,
                background: on ? C.surface : "transparent", border: `1.5px solid ${on ? C.accent : "transparent"}`,
                boxShadow: on ? "0 6px 18px rgba(181,39,1,0.10)" : "none" }}>
                <span style={{ width: 28, height: 28, borderRadius: 14, flexShrink: 0, display: "grid", placeItems: "center",
                  fontSize: 15, fontWeight: 800, color: on || done ? "#fff" : C.muted,
                  background: on ? C.accent : done ? "#d98a74" : "#efe6e3" }}>{i + 1}</span>
                <span style={{ fontSize: 20, fontWeight: on ? 750 : 550, color: on ? C.ink : done ? C.steel : C.muted,
                  wordBreak: "keep-all", lineHeight: 1.35 }}>{s.label}</span>
              </div>
            );
          })}
        </div>
      )}
      {spec.use && (
        <div style={{ opacity: prog(f, 40, 20), marginTop: 22, padding: "13px 18px", borderRadius: 14,
          background: "rgba(255,218,210,0.55)", borderLeft: `4px solid ${C.accent}` }}>
          <div style={{ fontSize: 15, fontWeight: 800, color: C.accent, marginBottom: 4, letterSpacing: 1 }}>알아 둘 점</div>
          <div style={{ fontSize: 18.5, color: C.ink, lineHeight: 1.5, wordBreak: "keep-all" }}>{spec.use}</div>
        </div>
      )}
    </div>
  );
};

const SourceBadge: React.FC<{ prod: boolean; ai: boolean }> = ({ prod, ai }) => (
  <div style={{ position: "absolute", right: 16, top: 14, zIndex: 6, display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 8 }}>
    <div style={{ display: "flex", alignItems: "center", gap: 8,
      background: prod ? "rgba(255,255,255,0.94)" : "rgba(25,28,29,0.86)", color: prod ? C.ink : "#fff",
      border: prod ? `1px solid ${C.line}` : "none", fontFamily: FONT, fontWeight: 700, fontSize: 16,
      padding: "7px 14px", borderRadius: 999, boxShadow: "0 4px 14px rgba(0,0,0,0.15)" }}>
      <span style={{ width: 8, height: 8, borderRadius: 4, background: prod ? "#2f7d5c" : "#ffb199" }} />
      {prod ? "실제 서비스 공개 화면" : "시연용 테스트 환경 · 가상 데이터"}
    </div>
    {ai && (
      <div style={{ display: "flex", alignItems: "center", gap: 8, background: C.accent, color: "#fff", fontFamily: FONT,
        fontWeight: 700, fontSize: 16, padding: "7px 14px", borderRadius: 999, boxShadow: "0 4px 14px rgba(0,0,0,0.15)" }}>
        AI 응답은 시연용 예시
      </div>
    )}
  </div>
);

export const DemoScene: React.FC<{ scene: SceneT; spec: Spec; chapterBar?: boolean }> = ({ scene, spec, chapterBar }) => {
  const f = useCurrentFrame();
  const layers = spec.layers.map(toLayer);
  const top = [...layers].reverse().find((l) => f >= l.start) ?? layers[0];
  const rise = prog(f, 0, 26);
  const ai = !!spec.ai && f >= spec.ai[0] && f < spec.ai[1];
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, scene.frames) }}>
      <div style={{ position: "absolute", left: 80, top: 44 }}><RhLockup size={30} /></div>
      <SidePanel spec={spec} />
      <div style={{ transform: `translateY(${(1 - rise) * 50}px)`, opacity: rise }}>
        <BrowserFrame x={FR.x} y={FR.y} w={FR.w} layers={layers} badge={<SourceBadge prod={!!top.prod} ai={ai} />} />
      </div>
      <Subtitles scene={scene} bottom={chapterBar ? 62 : 40} fontSize={32} maxWidth={1640} />
    </AbsoluteFill>
  );
};
