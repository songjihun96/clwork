// 세 서비스 홍보영상: 우리동네 직업계고(찾고) → 준비해(준비하고) → 기록해(기록하다)
// 화면: capture/capture_trio.mjs, 음성·타이밍: script/build_trio_audio.py
import React from "react";
import { AbsoluteFill, Audio, Img, interpolate, Sequence, staticFile, useCurrentFrame } from "remotion";
import { C, FONT } from "../theme";
import { ease, easeOut, ensureFont, kf, prog, Rect, sceneFade, SceneT, TimelineT } from "../lib";
import { BrowserFrame, CamKey, Layer, Mapper } from "../components/BrowserFrame";
import { Cursor, SampleBadge } from "../components/Overlays";
import { Background, BrandMark, lineAt, Subtitles } from "../components/UI";
import { Icon } from "../components/Icons";
import metaJson from "./meta.json";
import timelineJson from "./timeline.json";

ensureFont();

export const TRIO_TL = timelineJson as unknown as TimelineT;
const META = metaJson as unknown as { shots: Record<string, { h: number; url: string; scrollY: number }>; rects: Record<string, Rect> };
const R = META.rects;

/* ───────── 브랜드 ───────── */
const UDJ = { key: "udj", name: "우리동네 직업계고", accent: "#b52701", soft: "#ffdad2", site: "udjschool.ggm.kr" };
const RDY = { key: "rdy", name: "준비해", accent: "#1C2B4F", hi: "#F4B400", soft: "#FFF1C2", site: "readyhae.ggm.kr" };
const RH = { key: "rh", name: "기록해", accent: "#b52701", soft: "#ffdad2", site: "diary.ggm.kr" };
type Brand = typeof UDJ | typeof RDY | typeof RH;
const NAVY_INK = "#18223A";

const UdjLogo: React.FC<{ size?: number }> = ({ size = 30 }) => (
  <div style={{ display: "flex", alignItems: "center", gap: size * 0.4, fontFamily: FONT, color: C.ink }}>
    <BrandMark size={size} />
    <span style={{ fontSize: size * 0.78, fontWeight: 800, letterSpacing: -0.4 }}>우리동네 직업계고</span>
  </div>
);
const RdyLogo: React.FC<{ size?: number }> = ({ size = 30 }) => (
  <div style={{ display: "inline-flex", flexDirection: "column", alignItems: "stretch", fontFamily: FONT }}>
    <span style={{ fontSize: size * 1.05, fontWeight: 900, letterSpacing: -0.5, color: NAVY_INK, lineHeight: 1 }}>준비해</span>
    <span style={{ height: Math.max(4, size * 0.16), background: RDY.hi, marginTop: size * 0.12, borderRadius: 2 }} />
  </div>
);
const RhLogo: React.FC<{ size?: number }> = ({ size = 30 }) => (
  <div style={{ display: "flex", alignItems: "center", gap: size * 0.32, fontFamily: FONT, color: C.ink }}>
    <span style={{ fontSize: size * 0.95, fontWeight: 850, letterSpacing: -0.5 }}>기록해</span>
    <BrandMark size={size} />
  </div>
);
const Logo: React.FC<{ b: Brand; size?: number }> = ({ b, size }) =>
  b.key === "udj" ? <UdjLogo size={size} /> : b.key === "rdy" ? <RdyLogo size={size} /> : <RhLogo size={size} />;

/* ───────── 캡처 레이어 ───────── */
const fullUrl = (name: string) => {
  const u = META.shots[name]?.url ?? "/";
  if (u.includes(".ggm.kr")) return u;
  const host = name.startsWith("udj") ? UDJ.site : name.startsWith("rdy") ? RDY.site : RH.site;
  return host + (u === "/" ? "" : u);
};
const L = (name: string, start: number, cam: CamKey[], overlay?: Layer["overlay"], fade = 12): Layer => ({
  name: "t_" + name, h: META.shots[name]?.h ?? 900, url: fullUrl(name), start, cam, overlay, fade,
});
const rc = (r: Rect, d: Partial<Rect> = {}): Rect => ({ x: r.x + (d.x ?? 0), y: r.y + (d.y ?? 0), w: r.w + (d.w ?? 0), h: r.h + (d.h ?? 0) });
const center = (r: Rect, z = 1) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2, z });

/** 강조 상자(브랜드 색) */
function Hl({ m, frame, r, from, to, color, pad = 8, dim = 0.26, radius = 14 }: {
  m: Mapper; frame: number; r: Rect; from: number; to: number; color: string; pad?: number; dim?: number; radius?: number;
}) {
  const a = Math.min(prog(frame, from, 14), 1 - prog(frame, to - 10, 10, ease));
  if (a <= 0) return null;
  const q = m.rect({ x: r.x - pad, y: r.y - pad, w: r.w + pad * 2, h: r.h + pad * 2 });
  const grow = 1 + (1 - prog(frame, from, 18)) * 0.04;
  return (
    <div style={{ position: "absolute", left: q.x, top: q.y, width: q.w, height: q.h, borderRadius: radius,
      border: `3px solid ${color}`, opacity: a, transform: `scale(${grow})`,
      boxShadow: `0 0 0 9999px rgba(20, 22, 30, ${dim * a})`, pointerEvents: "none" }} />
  );
}

/* ───────── 공통 틀 ───────── */
const STEPS = [
  { b: UDJ as Brand, verb: "찾고", label: "학교 찾기" },
  { b: RDY as Brand, verb: "준비하고", label: "입학 준비" },
  { b: RH as Brand, verb: "기록하다", label: "기록 · 자기소개서" },
];

/** 위쪽 진행 표시: 지금 어느 단계인지 */
const Journey: React.FC<{ step: number; opacity?: number }> = ({ step, opacity = 1 }) => (
  <div style={{ position: "absolute", top: 54, left: 0, right: 0, display: "flex", justifyContent: "center", opacity }}>
    <div style={{ display: "flex", alignItems: "center", gap: 14, fontFamily: FONT, background: "rgba(255,255,255,0.86)",
      padding: "10px 16px", borderRadius: 999, boxShadow: "0 8px 24px rgba(30,20,10,0.08)", border: "1px solid rgba(0,0,0,0.05)" }}>
      {STEPS.map((s, i) => {
        const on = i === step, done = i < step;
        const col = s.b.key === "rdy" ? RDY.accent : s.b.accent;
        return (
          <React.Fragment key={i}>
            {i > 0 && <span style={{ width: 34, height: 2, background: done || on ? col : "#d8d2cf", borderRadius: 1 }} />}
            <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 16px 6px 8px", borderRadius: 999,
              background: on ? col : "transparent" }}>
              <span style={{ width: 30, height: 30, borderRadius: 15, display: "grid", placeItems: "center", fontSize: 16, fontWeight: 800,
                background: on ? (s.b.key === "rdy" ? RDY.hi : "#fff") : done ? col : "#ece6e3",
                color: on ? (s.b.key === "rdy" ? NAVY_INK : col) : done ? "#fff" : "#9a8f8b" }}>
                {done ? <Icon name="check" size={18} color="#fff" stroke={3} /> : i + 1}
              </span>
              <span style={{ fontSize: 21, fontWeight: 750, color: on ? "#fff" : done ? C.ink : "#9a8f8b" }}>{s.b.name}</span>
            </div>
          </React.Fragment>
        );
      })}
    </div>
  </div>
);

const FX = 650, FY = 150, FW = 1170;

const SidePanel: React.FC<{ b: Brand; step: number; title: React.ReactNode; desc: string; chips?: string[]; chipOn?: (i: number) => boolean }> = ({
  b, step, title, desc, chips = [], chipOn,
}) => {
  const f = useCurrentFrame();
  const a = prog(f, 4, 22), c = prog(f, 12, 22);
  const col = b.key === "rdy" ? RDY.accent : b.accent;
  const soft = b.soft;
  return (
    <div style={{ position: "absolute", left: 96, top: 230, width: 500, fontFamily: FONT }}>
      <div style={{ opacity: a, transform: `translateY(${(1 - a) * 16}px)`, display: "flex", alignItems: "center", gap: 14, marginBottom: 26 }}>
        <span style={{ fontSize: 19, fontWeight: 800, letterSpacing: 1.5, color: b.key === "rdy" ? NAVY_INK : col,
          background: soft, padding: "7px 14px", borderRadius: 999 }}>STEP {step + 1}</span>
        <Logo b={b} size={30} />
      </div>
      <div style={{ opacity: a, transform: `translateY(${(1 - a) * 20}px)`, fontSize: 58, fontWeight: 850, color: C.ink,
        letterSpacing: -1.6, lineHeight: 1.18, wordBreak: "keep-all" }}>{title}</div>
      <div style={{ opacity: c, transform: `translateY(${(1 - c) * 14}px)`, fontSize: 27, fontWeight: 500, color: "#4a4f5a",
        marginTop: 20, lineHeight: 1.55, wordBreak: "keep-all" }}>{desc}</div>
      {chips.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 28 }}>
          {chips.map((t, i) => {
            const ca = prog(f, 20 + i * 5, 16);
            const on = chipOn?.(i) ?? false;
            return (
              <span key={t} style={{ opacity: ca, transform: `translateY(${(1 - ca) * 10}px)`, fontSize: 21, fontWeight: 650,
                padding: "9px 16px", borderRadius: 999, background: on ? col : "#fff", color: on ? "#fff" : C.ink,
                border: `1.5px solid ${on ? col : "#ddd3cf"}` }}>{t}</span>
            );
          })}
        </div>
      )}
    </div>
  );
};

const rise = (frame: number): React.CSSProperties => {
  const p = prog(frame, 0, 26);
  return { position: "absolute", inset: 0, transform: `translateY(${(1 - p) * 60}px) scale(${0.97 + p * 0.03})`, transformOrigin: "50% 100%" };
};

const FeatureShell: React.FC<{ scene: SceneT; step: number; children: React.ReactNode }> = ({ scene, step, children }) => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, scene.frames) }}>
      <Journey step={step} />
      {children}
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** 캡처 일부를 잘라 보여 준다 */
const Crop: React.FC<{ img: string; x: number; y: number; w: number; W: number; H: number }> = ({ img, x, y, w, W, H }) => {
  const s = W / w;
  return (
    <div style={{ width: W, height: H, overflow: "hidden", position: "relative", background: "#f3f3f3" }}>
      <Img src={staticFile(`shots/t_${img}.png`)} style={{ position: "absolute", left: 0, top: 0, width: 1440,
        transformOrigin: "0 0", transform: `translate(${-x * s}px, ${-y * s}px) scale(${s})` }} />
    </div>
  );
};

/* ───────────────────────── 장면 ───────────────────────── */

/** 01. 소개: 질문 → 세 서비스 */
const Intro: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const b0 = lineAt(scene, 1, Math.round(D * 0.45));
  const q1 = prog(f, 6, 26), q2 = prog(f, 22, 26);
  const up = prog(f, b0 - 14, 32, ease);
  const out = 1 - prog(f, D - 14, 14, ease);
  const cards = [
    { b: UDJ as Brand, t: "학교 찾기", img: "udj_home", x: 0, y: 0, w: 1440 },
    { b: RDY as Brand, t: "입학 준비", img: "rdy_home", x: 110, y: 0, w: 1250 },
    { b: RH as Brand, t: "기록 · 자기소개서", img: "rh_journals", x: 60, y: 0, w: 1320 },
  ];
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 360 - up * 250, textAlign: "center",
        transform: `scale(${1 - up * 0.32})`, transformOrigin: "50% 0%" }}>
        <div style={{ opacity: q1, transform: `translateY(${(1 - q1) * 26}px)`, fontSize: 74, fontWeight: 800, color: C.ink, letterSpacing: -2 }}>
          직업계고에 가고 싶은데,
        </div>
        <div style={{ opacity: q2, transform: `translateY(${(1 - q2) * 26}px)`, fontSize: 74, fontWeight: 850, color: C.ink, letterSpacing: -2, marginTop: 14 }}>
          어디서부터 <span style={{ color: C.accent }}>시작</span>해야 할까요?
        </div>
      </div>
      <div style={{ position: "absolute", top: 380, left: 0, right: 0, display: "flex", justifyContent: "center", alignItems: "center", gap: 22 }}>
        {cards.map((c, i) => {
          const a = prog(f, b0 + 6 + i * 16, 24);
          return (
            <React.Fragment key={i}>
              {i > 0 && (
                <div style={{ opacity: prog(f, b0 + 2 + i * 16, 16) }}>
                  <svg width="46" height="46" viewBox="0 0 24 24"><path d="M5 12h13m-5-6 6 6-6 6" stroke="#b9aaa5" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </div>
              )}
              <div style={{ opacity: a, transform: `translateY(${(1 - a) * 40}px)`, width: 500, background: "#fff", borderRadius: 26,
                boxShadow: "0 24px 60px rgba(60,20,10,0.12)", overflow: "hidden", border: "1px solid #efe3df" }}>
                <div style={{ padding: "26px 28px 20px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <Logo b={c.b} size={30} />
                  <span style={{ fontSize: 19, fontWeight: 800, color: c.b.key === "rdy" ? NAVY_INK : c.b.accent,
                    background: c.b.soft, padding: "6px 12px", borderRadius: 999 }}>{i + 1}</span>
                </div>
                <div style={{ padding: "0 28px 18px", fontSize: 30, fontWeight: 800, color: C.ink }}>{c.t}</div>
                <Crop img={c.img} x={c.x} y={c.y} w={c.w} W={500} H={300} />
              </div>
            </React.Fragment>
          );
        })}
      </div>
      <Subtitles scene={scene} hide={[0]} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** STEP 1-a: 학교 검색 */
const UdjSearch: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.5));
  const sel = l1 - 30, go = l1 + 40, res = go + 12;
  const form = { x: 720, y: 360, z: 1.35 };
  const chipOn = (i: number) => (f >= sel && f < go + 6 ? (i === 0 ? f >= sel + 10 : i === 1 ? f >= sel + 34 : false) : false);
  return (
    <FeatureShell scene={scene} step={0}>
      <SidePanel b={UDJ} step={0} title={<>전국 직업계고를<br />한곳에서</>} desc="특성화고 · 마이스터고 정보를 조건에 맞게 찾아요."
        chips={["지역", "학과 계열", "학교 계열", "남녀공학"]} chipOn={chipOn} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} layers={[
          L("udj_home", 0, [{ f: 0, y: 450, z: 1 }, { f: sel, y: 470, z: 1.05 }]),
          L("udj_search_select", sel, [{ f: sel, ...form }, { f: D, ...form }], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={rc(R["udj.region"], { y: -24, h: 24 })} from={sel + 10} to={sel + 40} color={UDJ.accent} pad={6} />
              <Hl m={m} frame={fr} r={rc(R["udj.dept"], { y: -24, h: 24 })} from={sel + 34} to={go} color={UDJ.accent} pad={6} />
              <Cursor m={m} frame={fr} show={[sel, go + 14]} keys={[
                { f: sel, x: 600, y: 470 }, { f: sel + 30, x: R["udj.dept"].x + 90, y: R["udj.dept"].y + 19 },
                { f: go - 4, x: R["udj.submit"].x + 46, y: R["udj.submit"].y + 19, click: true },
              ]} />
            </>
          )),
          L("udj_search_result", res, [{ f: res, ...form }, { f: res + 40, y: 640, z: 1.0 }, { f: D, y: 1150, z: 1.0 }], (m, fr) => (
            <Hl m={m} frame={fr} r={rc(R["udj.result_label"], { x: -6, w: 14 })} from={res + 30} to={res + 110} color={UDJ.accent} pad={8} radius={10} dim={0.12} />
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** STEP 1-b: 학교 페이지 */
const UdjSchool: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const t = (p: number) => Math.round(D * p);
  const ph = f < t(0.3) ? 0 : f < t(0.55) ? 1 : f < t(0.75) ? 2 : 3;
  return (
    <FeatureShell scene={scene} step={0}>
      <SidePanel b={UDJ} step={0} title={<>학교 정보부터<br />문의까지</>} desc="개설 학과와 위치·연락처를 보고, 궁금한 건 학교에 바로 물어봐요."
        chips={["개설 학과", "위치 · 연락처", "학교에 문의"]} chipOn={(i) => i + 1 === ph} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} layers={[
          L("udj_school", 0, [
            { f: 0, y: 450, z: 1 }, { f: t(0.18), y: 450, z: 1 },
            { f: t(0.32), y: 700, z: 1.05 }, { f: t(0.5), y: 720, z: 1.05 },
            { f: t(0.6), x: 1100, y: 660, z: 1.3 }, { f: t(0.72), x: 1100, y: 660, z: 1.3 },
            { f: t(0.86), y: 1120, z: 1.05 }, { f: D, y: 1150, z: 1.05 },
          ], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={R["udj.depts"]} from={t(0.3)} to={t(0.55)} color={UDJ.accent} />
              <Hl m={m} frame={fr} r={R["udj.contact"]} from={t(0.58)} to={t(0.76)} color={UDJ.accent} />
              <Hl m={m} frame={fr} r={R["udj.inquiry"]} from={t(0.8)} to={D + 20} color={UDJ.accent} />
            </>
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** STEP 1-c: 진로 테스트 */
const UdjQuiz: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const r0 = Math.round(D * 0.22);
  return (
    <FeatureShell scene={scene} step={0}>
      <SidePanel b={UDJ} step={0} title={<>나와 어울리는<br />분야 찾기</>} desc="진로 테스트로 관심 분야를 알아보고, 맞는 학과와 학교를 추천받아요."
        chips={["진로 테스트", "추천 학과", "추천 학교"]} chipOn={(i) => (i === 0 ? f < r0 : i === 1 ? f >= r0 && f < D * 0.62 : f >= D * 0.62)} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} layers={[
          L("udj_quiz_question", 0, [{ f: 0, y: 450, z: 1.0 }, { f: r0, y: 430, z: 1.1 }]),
          L("udj_quiz_result", r0, [
            { f: r0, y: 520, z: 1.25 }, { f: Math.round(D * 0.45), y: 560, z: 1.25 },
            { f: Math.round(D * 0.62), y: 2280, z: 1.25 }, { f: Math.round(D * 0.78), y: 3400, z: 1.15 }, { f: D, y: 3450, z: 1.15 },
          ]),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** 합격! → 준비해 */
const Pass: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.5));
  const stamp = interpolate(f, [8, 22, 30], [2.2, 0.92, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const sa = prog(f, 8, 10);
  const up = prog(f, l1 - 10, 30, ease);
  const out = 1 - prog(f, D - 12, 12, ease);
  // 색종이(고정 난수)
  const bits = Array.from({ length: 46 }, (_, i) => {
    const r = (k: number) => { const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453; return x - Math.floor(x); };
    const ang = r(1) * Math.PI * 2, sp = 6 + r(2) * 12, t = Math.max(0, f - 16);
    return { x: 960 + Math.cos(ang) * sp * t, y: 470 + Math.sin(ang) * sp * t + 0.09 * t * t, rot: r(3) * 360 + t * 6,
      c: ["#b52701", "#F4B400", "#1C2B4F", "#ff8a65", "#2f7d5c"][i % 5], o: f < 16 ? 0 : 1 - prog(f, 40, 50) };
  });
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      {bits.map((b, i) => (
        <div key={i} style={{ position: "absolute", left: b.x, top: b.y, width: 14, height: 22, background: b.c, opacity: b.o,
          transform: `rotate(${b.rot}deg)`, borderRadius: 3 }} />
      ))}
      <div style={{ position: "absolute", left: 0, right: 0, top: 250 - up * 120, display: "flex", flexDirection: "column", alignItems: "center",
        transform: `scale(${1 - up * 0.25})` }}>
        <div style={{ opacity: sa, transform: `scale(${stamp}) rotate(-6deg)`, border: `10px solid ${C.accent}`, color: C.accent,
          fontSize: 150, fontWeight: 900, padding: "0 56px", borderRadius: 32, letterSpacing: 8, background: "rgba(255,255,255,0.7)", lineHeight: 1.3 }}>
          합격!
        </div>
        <div style={{ opacity: prog(f, 30, 20), marginTop: 40, fontSize: 36, fontWeight: 700, color: C.steel }}>
          가상정보산업고등학교 · 컴퓨터소프트웨어과
        </div>
      </div>
      <div style={{ position: "absolute", left: 0, right: 0, top: 700, display: "flex", justifyContent: "center", opacity: prog(f, l1 + 4, 20),
        transform: `translateY(${(1 - prog(f, l1 + 4, 24)) * 40}px)` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 26, background: RDY.accent, padding: "26px 44px", borderRadius: 26,
          boxShadow: "0 24px 60px rgba(28,43,79,0.3)" }}>
          <div style={{ background: "#fff", borderRadius: 16, padding: "14px 20px 10px" }}><RdyLogo size={44} /></div>
          <div style={{ color: "#fff", fontSize: 40, fontWeight: 800 }}>으로 입학 준비 시작</div>
        </div>
      </div>
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** STEP 2-a: 준비해 홈 */
const RdyHome: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const t = (p: number) => Math.round(D * p);
  const badge = <SampleBadge frame={f} from={20} />;
  return (
    <FeatureShell scene={scene} step={1}>
      <SidePanel b={RDY} step={1} title={<>합격한 순간부터<br />입학 준비</>} desc="내 학교·학과에 맞춘 입학 전 할 일을 한 화면에서 챙겨요."
        chips={["합격 축하", "진행 상황", "학과 미리 공부", "3년 목표"]} chipOn={(i) => (i === 0 ? f < t(0.3) : i === 1 ? f >= t(0.3) && f < t(0.55) : i === 2 ? f >= t(0.55) && f < t(0.8) : f >= t(0.8))} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} badge={badge} layers={[
          L("rdy_home", 0, [
            { f: 0, y: 450, z: 1 }, { f: t(0.12), ...center(R["rdy.banner"], 1.25) }, { f: t(0.28), ...center(R["rdy.banner"], 1.25) },
            { f: t(0.4), ...center(R["rdy.progress"], 1.2) }, { f: t(0.55), ...center(R["rdy.progress"], 1.2) },
            { f: t(0.66), x: 1070, y: 715, z: 1.3 }, { f: t(0.8), x: 1070, y: 715, z: 1.3 },
            { f: t(0.92), y: 800, z: 1.1 }, { f: D, y: 810, z: 1.1 },
          ], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={R["rdy.banner"]} from={t(0.1)} to={t(0.3)} color={RDY.hi} radius={20} />
              <Hl m={m} frame={fr} r={R["rdy.progress"]} from={t(0.36)} to={t(0.56)} color={RDY.hi} radius={18} />
              <Hl m={m} frame={fr} r={{ x: 852, y: 580, w: 442, h: 270 }} from={t(0.62)} to={t(0.8)} color={RDY.hi} radius={18} />
              <Hl m={m} frame={fr} r={R["rdy.goal"]} from={t(0.84)} to={D + 20} color={RDY.hi} radius={16} />
            </>
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** STEP 2-b: 차시 영상 · 입학전 공부 */
const RdyLearn: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.4));
  const s1 = l1 - 6, s2 = l1 + Math.round((D - l1) * 0.36), s3 = l1 + Math.round((D - l1) * 0.62);
  const badge = <SampleBadge frame={f} from={20} />;
  const tabs = { x: 416, y: 371, w: 860, h: 40 };
  return (
    <FeatureShell scene={scene} step={1}>
      <SidePanel b={RDY} step={1} title={<>입학 전에<br />미리 공부해요</>} desc="차시별 영상과 내 학과 기초 공부로 첫 학기를 자신 있게 시작해요."
        chips={["차시별 영상", "전공 영어단어", "기초수학", "전공용어", "자격증"]}
        chipOn={(i) => (i === 0 ? f < s1 : i === 1 ? f >= s1 && f < s2 : i === 2 ? f >= s1 + 30 && f < s2 : i === 3 ? f >= s2 && f < s3 : i === 4 ? f >= s3 : false)} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} badge={badge} layers={[
          L("rdy_lessons", 0, [{ f: 0, y: 450, z: 1 }, { f: 40, x: 840, y: 360, z: 1.3 }, { f: s1, x: 860, y: 370, z: 1.34 }], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={{ x: 394, y: 170, w: 259, h: 426 }} from={30} to={Math.round(s1 * 0.55)} color={RDY.hi} />
              <Hl m={m} frame={fr} r={{ x: 670, y: 169, w: 624, h: 350 }} from={Math.round(s1 * 0.55)} to={s1 + 4} color={RDY.hi} />
            </>
          )),
          L("rdy_study", s1, [{ f: s1, x: 860, y: 330, z: 1.25 }, { f: s2, x: 860, y: 420, z: 1.25 }], (m, fr) => (
            <Hl m={m} frame={fr} r={tabs} from={s1 + 16} to={s2} color={RDY.hi} pad={6} radius={10} dim={0.18} />
          )),
          L("rdy_study_terms", s2, [{ f: s2, x: 860, y: 420, z: 1.25 }, { f: s3, x: 860, y: 440, z: 1.25 }]),
          L("rdy_study_cert", s3, [{ f: s3, x: 860, y: 460, z: 1.25 }, { f: D, x: 860, y: 480, z: 1.3 }], (m, fr) => (
            <Hl m={m} frame={fr} r={{ x: 416, y: 470, w: 860, h: 180 }} from={s3 + 14} to={D + 20} color={RDY.hi} radius={16} dim={0.18} />
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** STEP 2-c: 3년 플랜 · 학교에 질문 */
const RdyPlan: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.5));
  const q = l1 - 8;
  const badge = <SampleBadge frame={f} from={20} />;
  return (
    <FeatureShell scene={scene} step={1}>
      <SidePanel b={RDY} step={1} title={<>3년 계획 세우고<br />학교에 질문하고</>} desc="3년 목표에서 학년·월 목표까지 세우고, 궁금한 건 선생님께 물어봐요."
        chips={["3년 목표", "학년별 목표", "월·주 계획", "학교에 질문"]}
        chipOn={(i) => (i === 0 ? f < 70 : i === 1 ? f >= 70 && f < q - 50 : i === 2 ? f >= q - 50 && f < q : f >= q)} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} badge={badge} layers={[
          L("rdy_plan", 0, [
            { f: 0, x: 845, y: 270, z: 1.3 }, { f: 60, x: 845, y: 280, z: 1.3 },
            { f: 110, x: 845, y: 640, z: 1.08 }, { f: q - 60, x: 845, y: 660, z: 1.08 }, { f: q, x: 845, y: 1200, z: 1.0 },
          ], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={{ x: 395, y: 170, w: 899, h: 190 }} from={10} to={80} color={RDY.hi} radius={18} />
              <Hl m={m} frame={fr} r={{ x: 395, y: 382, w: 899, h: 540 }} from={96} to={q - 50} color={RDY.hi} radius={18} />
            </>
          )),
          L("rdy_qna_typed", q, [{ f: q, x: 845, y: 360, z: 1.3 }, { f: D, x: 845, y: 370, z: 1.32 }], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={{ x: 395, y: 170, w: 899, h: 362 }} from={q + 10} to={D + 20} color={RDY.hi} radius={18} dim={0.16} />
              <Cursor m={m} frame={fr} show={[q + 30, D]} keys={[
                { f: q + 30, x: 900, y: 420 }, { f: q + 80, x: R["rdy.qna_submit"].x + 49, y: R["rdy.qna_submit"].y + 20 },
              ]} />
            </>
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** 입학 → 기록해 */
const Bridge: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const a = prog(f, 4, 22), b = prog(f, 18, 24);
  const out = 1 - prog(f, D - 12, 12, ease);
  const notes = ["수업일지", "학교생활일지", "하루 일기"];
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 230, display: "flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ opacity: a, fontSize: 30, fontWeight: 800, color: "#fff", background: C.ink, padding: "10px 26px", borderRadius: 999 }}>
          3월, 입학
        </div>
        <div style={{ opacity: b, transform: `scale(${0.85 + b * 0.15})`, marginTop: 40 }}><RhLogo size={104} /></div>
        <div style={{ opacity: prog(f, 34, 22), marginTop: 30, fontSize: 40, fontWeight: 700, color: C.steel }}>
          오늘의 수업이 내일의 <span style={{ color: C.accent }}>자기소개서</span>가 됩니다
        </div>
      </div>
      <div style={{ position: "absolute", left: 0, right: 0, top: 640, display: "flex", justifyContent: "center", gap: 26 }}>
        {notes.map((n, i) => {
          const p = prog(f, 44 + i * 10, 24);
          return (
            <div key={n} style={{ opacity: p, transform: `translateY(${(1 - p) * 50}px) rotate(${(i - 1) * 3}deg)`, width: 300, background: "#fff",
              borderRadius: 20, padding: "22px 26px", boxShadow: "0 18px 40px rgba(60,20,10,0.12)", border: "1px solid #efe3df" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 26, fontWeight: 800, color: C.ink }}>
                <Icon name={i === 0 ? "book" : i === 1 ? "pen" : "note"} size={28} color={C.accent} /> {n}
              </div>
              {[0.9, 0.7, 0.8].map((w, k) => <div key={k} style={{ height: 10, width: `${w * 100}%`, background: "#f1e7e3", borderRadius: 5, marginTop: 14 }} />)}
            </div>
          );
        })}
      </div>
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** STEP 3-a: 일지 */
const RhJournals: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.45));
  const d = l1 - 10;
  const badge = <SampleBadge frame={f} from={20} />;
  return (
    <FeatureShell scene={scene} step={2}>
      <SidePanel b={RH} step={2} title={<>배운 것과 겪은 일을<br />꾸준히 기록</>} desc="선생님 한마디와 직업기초능력 태그가 기록마다 함께 쌓여요."
        chips={["수업일지", "학교생활일지", "선생님 한마디", "직업기초능력"]}
        chipOn={(i) => (i < 2 ? f < d : i === 2 ? f >= d && f < d + Math.round((D - d) * 0.5) : f >= d + Math.round((D - d) * 0.5))} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} badge={badge} layers={[
          L("rh_journals", 0, [{ f: 0, y: 450, z: 1 }, { f: 50, y: 480, z: 1.05 }, { f: d, y: 1050, z: 1.05 }], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={{ x: 118, y: 362, w: 672, h: 32 }} from={30} to={Math.round(d * 0.55)} color={RH.accent} pad={6} radius={12} dim={0.16} />
              <Hl m={m} frame={fr} r={{ x: 120, y: 1236, w: 1200, h: 156 }} from={Math.round(d * 0.62)} to={d + 4} color={RH.accent} />
            </>
          )),
          L("rh_journal_detail", d, [
            { f: d, y: 340, z: 1.3 }, { f: d + Math.round((D - d) * 0.45), y: 340, z: 1.3 },
            { f: d + Math.round((D - d) * 0.62), y: 1495, z: 1.3 }, { f: D, y: 1495, z: 1.3 },
          ], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={R["rh.feedback"]} from={d + 12} to={d + Math.round((D - d) * 0.5)} color={RH.accent} />
              <Hl m={m} frame={fr} r={{ x: 362, y: 1452, w: 724, h: 104 }} from={d + Math.round((D - d) * 0.6)} to={D + 20} color={RH.accent} />
            </>
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** STEP 3-b: 자기소개서 */
const RhCover: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.4));
  const an = l1 - 6, es = l1 + Math.round((D - l1) * 0.5);
  const badge = <SampleBadge frame={f} from={20} text="화면 예시 · 가상 데이터 · AI 응답 예시" />;
  const aside = { x: 1060, y: 450, z: 1.0 };
  return (
    <FeatureShell scene={scene} step={2}>
      <SidePanel b={RH} step={2} title={<>쌓아 둔 기록으로<br />자기소개서 완성</>} desc="항목마다 쓸 만한 내 기록을 찾아 주고, 고른 기록만 근거로 초안을 써요."
        chips={["항목별 재료", "AI 경험 분석", "초안 작성"]} chipOn={(i) => (i === 0 ? f < an : i === 1 ? f >= an && f < es : f >= es)} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} badge={badge} layers={[
          L("rh_cl_materials", 0, [{ f: 0, x: 760, y: 450, z: 1.0 }, { f: 40, x: 760, y: 450, z: 1.0 }, { f: an, x: 900, y: 360, z: 1.2 }], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={R["rh.cl_item"]} from={14} to={Math.round(an * 0.5)} color={RH.accent} />
              <Hl m={m} frame={fr} r={R["rh.cl_aside"]} from={Math.round(an * 0.5)} to={an + 4} color={RH.accent} />
            </>
          )),
          L("rh_cl_analysis", an, [{ f: an, x: 900, y: 360, z: 1.2 }, { f: an + 40, ...aside, z: 1.45, y: 420 }, { f: es, ...aside, z: 1.45, y: 600 }], (m, fr) => (
            <Hl m={m} frame={fr} r={{ x: 925, y: 360, w: 270, h: 540 }} from={an + 30} to={es} color={RH.accent} dim={0.14} />
          )),
          L("rh_cl_essay", es, [{ f: es, x: 1060, y: 450, z: 1.45 }, { f: D, x: 1060, y: 450, z: 1.5 }], (m, fr) => (
            <Hl m={m} frame={fr} r={R["rh.cl_essay"]} from={es + 10} to={D + 20} color={RH.accent} />
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** STEP 3-c: 면접 질문 30개 */
const RhInterview: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const mk = Math.round(D * 0.26), dn = mk + 22;
  const badge = <SampleBadge frame={f} from={20} text="화면 예시 · 가상 데이터 · AI 응답 예시" />;
  return (
    <FeatureShell scene={scene} step={2}>
      <SidePanel b={RH} step={2} title={<>면접까지<br />미리 준비</>} desc="완성한 자기소개서로 예상 면접 질문 30개를 만들어 워드·PDF로 받아요."
        chips={["자소서 확인 12", "직무·전공 10", "인성·태도 8"]} chipOn={(i) => f >= dn + 30 + i * 30} />
      <div style={rise(f)}>
        <BrowserFrame x={FX} y={FY} w={FW} badge={badge} layers={[
          L("rh_iq_empty", 0, [{ f: 0, y: 450, z: 1 }, { f: mk, x: 760, y: 300, z: 1.3 }], (m, fr) => (
            <>
              <Hl m={m} frame={fr} r={R["rh.iq_make"]} from={mk - 30} to={dn} color={RH.accent} radius={10} />
              <Cursor m={m} frame={fr} show={[10, dn + 6]} keys={[
                { f: 10, x: 700, y: 520 }, { f: mk - 6, x: R["rh.iq_make"].x + 88, y: R["rh.iq_make"].y + 24, click: true },
              ]} />
            </>
          )),
          L("rh_iq_done", dn, [
            { f: dn, x: 720, y: 330, z: 1.3 }, { f: dn + 50, x: 720, y: 520, z: 1.3 },
            { f: D, x: 720, y: 1500, z: 1.15 },
          ], (m, fr) => (
            <Hl m={m} frame={fr} r={rc(R["rh.iq_filter"], { w: -560 })} from={dn + 20} to={dn + 110} color={RH.accent} radius={12} dim={0.16} />
          )),
        ]} />
      </div>
    </FeatureShell>
  );
};

/** 정리: 찾고 → 준비하고 → 기록하다 + 계정 하나 */
const Recap: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = lineAt(scene, 1, Math.round(D * 0.5));
  const out = 1 - prog(f, D - 12, 12, ease);
  const items = [
    { s: STEPS[0], d: "전국 직업계고 검색 · 학교 문의 · 진로 테스트", site: UDJ.site },
    { s: STEPS[1], d: "입학 전 영상 · 학과 공부 · 3년 플랜 · 학교에 질문", site: RDY.site },
    { s: STEPS[2], d: "수업·학교생활 기록 · 자기소개서 · 면접 질문", site: RH.site },
  ];
  const acc = prog(f, l1 + 2, 26);
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      <div style={{ position: "absolute", top: 250, left: 0, right: 0, display: "flex", justifyContent: "center", alignItems: "stretch", gap: 30 }}>
        {items.map((it, i) => {
          const a = prog(f, 6 + i * 14, 24);
          const col = it.s.b.key === "rdy" ? RDY.accent : it.s.b.accent;
          return (
            <div key={i} style={{ opacity: a, transform: `translateY(${(1 - a) * 40}px)`, width: 520, background: "#fff", borderRadius: 28,
              padding: "36px 36px 32px", boxShadow: "0 24px 60px rgba(60,20,10,0.10)", border: "1px solid #efe3df", display: "flex", flexDirection: "column" }}>
              <div style={{ height: 64, display: "flex", alignItems: "center" }}><Logo b={it.s.b} size={40} /></div>
              <div style={{ marginTop: 24, fontSize: 64, fontWeight: 900, color: col, letterSpacing: -2 }}>{it.s.verb}</div>
              <div style={{ marginTop: 16, fontSize: 25, fontWeight: 550, color: "#4a4f5a", lineHeight: 1.55, wordBreak: "keep-all", flex: 1 }}>{it.d}</div>
              <div style={{ marginTop: 20, fontSize: 21, fontWeight: 700, color: C.muted }}>{it.site}</div>
            </div>
          );
        })}
      </div>
      <div style={{ position: "absolute", top: 770, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: acc,
        transform: `translateY(${(1 - acc) * 30}px)` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 20, background: C.ink, color: "#fff", padding: "22px 42px", borderRadius: 999,
          fontSize: 36, fontWeight: 750, boxShadow: "0 20px 50px rgba(0,0,0,0.2)" }}>
          <Icon name="key" size={38} color={RDY.hi} stroke={2.2} />
          우리동네 직업계고 <span style={{ color: RDY.hi }}>계정 하나</span>로 세 서비스 모두
        </div>
      </div>
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** 마무리 */
const Outro: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const a = prog(f, 4, 26), b = prog(f, 20, 26);
  const out = 1 - prog(f, D - 24, 24, ease);
  const sites = [UDJ, RDY, RH] as Brand[];
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      <div style={{ position: "absolute", top: 260, left: 0, right: 0, textAlign: "center" }}>
        <div style={{ opacity: a, transform: `translateY(${(1 - a) * 24}px)`, fontSize: 88, fontWeight: 900, color: C.ink, letterSpacing: -3 }}>
          <span style={{ color: UDJ.accent }}>찾고</span>, <span style={{ color: RDY.accent }}>준비하고</span>, <span style={{ color: RH.accent }}>기록하다</span>
        </div>
        <div style={{ opacity: b, marginTop: 26, fontSize: 36, fontWeight: 650, color: C.steel }}>직업계고 진학의 처음부터 끝까지</div>
      </div>
      <div style={{ position: "absolute", top: 600, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 26 }}>
        {sites.map((s, i) => {
          const p = prog(f, 30 + i * 10, 22);
          return (
            <div key={s.key} style={{ opacity: p, transform: `translateY(${(1 - p) * 26}px)`, background: "#fff", borderRadius: 24, padding: "26px 34px",
              boxShadow: "0 18px 44px rgba(60,20,10,0.10)", border: "1px solid #efe3df", display: "flex", flexDirection: "column", alignItems: "center", gap: 18, width: 470 }}>
              <div style={{ height: 52, display: "flex", alignItems: "center" }}><Logo b={s} size={34} /></div>
              <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 29, fontWeight: 750, color: "#fff",
                background: s.key === "rdy" ? RDY.accent : C.ink, padding: "10px 24px", borderRadius: 999 }}>
                <Icon name="link" size={26} color={s.key === "rdy" ? RDY.hi : "#ffb199"} stroke={2.2} /> {s.site}
              </div>
            </div>
          );
        })}
      </div>
      <div style={{ position: "absolute", top: 845, left: 0, right: 0, textAlign: "center", opacity: prog(f, 60, 20), fontSize: 22, color: C.muted, fontWeight: 600 }}>
        준비해·기록해의 일부 기능은 이용권이 필요해요 · 화면 속 학교·학생은 가상 예시입니다
      </div>
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** 특성화고신문 제호(신문 제호처럼 위아래 두 줄) */
const Sinmoon: React.FC<{ size?: number }> = ({ size = 96 }) => (
  <div style={{ display: "inline-flex", flexDirection: "column", alignItems: "stretch", fontFamily: FONT, color: C.ink }}>
    <div style={{ height: size * 0.06, background: C.ink }} />
    <div style={{ height: size * 0.03, background: C.ink, marginTop: size * 0.05 }} />
    <div style={{ fontSize: size, fontWeight: 900, letterSpacing: size * 0.06, lineHeight: 1.25, padding: `${size * 0.06}px ${size * 0.2}px`, textAlign: "center" }}>
      특성화고<span style={{ color: C.accent }}>신문</span>
    </div>
    <div style={{ height: size * 0.03, background: C.ink, marginBottom: size * 0.05 }} />
    <div style={{ height: size * 0.06, background: C.ink }} />
  </div>
);

const ServiceRow: React.FC<{ a: number; size?: number }> = ({ a, size = 34 }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 34, opacity: a, transform: `translateY(${(1 - a) * 20}px)` }}>
    <UdjLogo size={size} />
    <span style={{ width: 2, height: size, background: "#d8cfcb" }} />
    <RdyLogo size={size} />
    <span style={{ width: 2, height: size, background: "#d8cfcb" }} />
    <RhLogo size={size} />
  </div>
);

/** 맨 앞: 특성화고신문이 운영하는 서비스 */
const Opening: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const m = prog(f, 4, 30), t = prog(f, 26, 24), r = prog(f, 44, 26);
  const out = 1 - prog(f, D - 14, 14, ease);
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", paddingBottom: 60 }}>
      <div style={{ opacity: m, transform: `scale(${0.94 + m * 0.06})` }}><Sinmoon size={104} /></div>
      <div style={{ opacity: t, marginTop: 40, fontSize: 38, fontWeight: 700, color: C.steel }}>직업계고 진학 서비스</div>
      <div style={{ marginTop: 56 }}><ServiceRow a={r} /></div>
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

/** 맨 끝: 특성화고신문이 함께합니다 */
const Endcard: React.FC<{ scene: SceneT }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const m = prog(f, 4, 30), t = prog(f, 22, 24), r = prog(f, 36, 26), c = prog(f, 50, 24);
  const out = 1 - prog(f, D - 30, 30, ease);
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", paddingBottom: 60 }}>
      <div style={{ opacity: m, transform: `scale(${0.94 + m * 0.06})` }}><Sinmoon size={96} /></div>
      <div style={{ opacity: t, marginTop: 36, fontSize: 40, fontWeight: 750, color: C.ink }}>직업계고 학생의 처음부터 끝까지 함께합니다</div>
      <div style={{ marginTop: 50 }}><ServiceRow a={r} size={32} /></div>
      <div style={{ opacity: c, marginTop: 44, fontSize: 24, fontWeight: 600, color: C.muted }}>문의 070-7867-7970 · news@sinmoon.net</div>
      <Subtitles scene={scene} bottom={40} fontSize={34} />
    </AbsoluteFill>
  );
};

const SCENES: Record<string, React.FC<{ scene: SceneT }>> = {
  opening: Opening, endcard: Endcard,
  intro: Intro, udj_search: UdjSearch, udj_school: UdjSchool, udj_quiz: UdjQuiz, pass: Pass,
  rdy_home: RdyHome, rdy_learn: RdyLearn, rdy_plan: RdyPlan, bridge: Bridge,
  rh_journals: RhJournals, rh_cover: RhCover, rh_interview: RhInterview, recap: Recap, outro: Outro,
};

/** 준비해 구간은 배경을 준비해 색(푸른 회색 + 노랑)으로 바꾼다 */
const CoolBg: React.FC<{ a: number }> = ({ a }) => (
  <AbsoluteFill style={{ opacity: a, background: "#F3F5F9" }}>
    <div style={{ position: "absolute", width: 1300, height: 1300, borderRadius: "50%", right: -420, top: -620,
      background: "radial-gradient(circle, rgba(255,241,194,0.95) 0%, rgba(255,241,194,0) 65%)" }} />
    <div style={{ position: "absolute", width: 1150, height: 1150, borderRadius: "50%", left: -480, bottom: -700,
      background: "radial-gradient(circle, rgba(200,212,236,0.8) 0%, rgba(200,212,236,0) 65%)" }} />
  </AbsoluteFill>
);

export const BGM_BASE = 0.2, BGM_DUCK = 0.07;

export const TrioMain: React.FC = () => {
  const frame = useCurrentFrame();
  const tl = TRIO_TL;
  const sc = (id: string) => tl.scenes.find((s) => s.id === id)!;
  const coolIn = sc("pass").from + lineAt(sc("pass"), 1, 120);
  const coolOut = sc("bridge").from;
  const cool = Math.min(prog(frame, coolIn - 10, 30, ease), 1 - prog(frame, coolOut - 10, 30, ease));
  const speech = tl.scenes.flatMap((s) => s.lines.map((l) => [s.from + l.at, s.from + l.at + l.frames] as const));
  const bgmVolume = (fr: number) => {
    let duck = 0;
    for (const [a, b] of speech) duck = Math.max(duck, interpolate(fr, [a - 15, a, b, b + 15], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
    const fadeOut = 1 - prog(fr, tl.frames - 90, 90, ease);
    return (BGM_BASE + (BGM_DUCK - BGM_BASE) * duck) * fadeOut;
  };
  return (
    <AbsoluteFill style={{ background: C.bgWarm }}>
      <Background />
      <CoolBg a={cool} />
      {tl.scenes.map((s) => {
        const Comp = SCENES[s.id];
        return (
          <Sequence key={s.id} from={s.from} durationInFrames={s.frames} name={s.id}>
            <Comp scene={s} />
          </Sequence>
        );
      })}
      {tl.scenes.flatMap((s) => s.lines.map((l, i) => (
        <Sequence key={`${s.id}-${i}`} from={s.from + l.at} durationInFrames={l.frames + 6} name={`vo:${s.id}:${i}`}>
          <Audio src={staticFile(l.src)} volume={1} />
        </Sequence>
      )))}
      <Audio src={staticFile("audio/bgm_trio.wav")} volume={bgmVolume} />
    </AbsoluteFill>
  );
};
