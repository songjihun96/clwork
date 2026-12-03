// 사용법 영상(준비해·기록해) 공통 틀.
// 원고(script/howto_<이름>.json)의 문장마다 beat(화면·확대할 곳·강조·누를 곳·말풍선)가 있고,
// 이 파일은 그 beat 를 그대로 카메라 움직임·강조 상자·커서·말풍선으로 바꾼다.
import React from "react";
import { AbsoluteFill, Audio, interpolate, Sequence, staticFile, useCurrentFrame } from "remotion";
import { C, FONT } from "../theme";
import { ease, ensureFont, kf, prog, Rect, sceneFade, SceneT } from "../lib";
import { BrowserFrame, CamKey, Layer, Mapper } from "../components/BrowserFrame";
import { Cursor } from "../components/Overlays";
import { Background, Subtitles } from "../components/UI";
import { Icon } from "../components/Icons";
import metaJson from "./meta.json";
import tlRdy from "./timeline_rdy.json";
import tlRh from "./timeline_rh.json";
import tlBoth from "./timeline_both.json";

ensureFont();

type Beat = { shot: string; focus?: string | string[]; z?: number; hl?: string | string[]; click?: string; tip?: string };
type HLine = SceneT["lines"][number] & { do?: string; beat?: Beat | null };
type HScene = Omit<SceneT, "lines"> & { kind: string; title: string; lines: HLine[]; brand?: string };
type HTimeline = { version: string; brand: string; fps: number; frames: number; scenes: HScene[] };
export const HOWTO: Record<string, HTimeline> = { rdy: tlRdy as unknown as HTimeline, rh: tlRh as unknown as HTimeline,
  both: tlBoth as unknown as HTimeline };

const META = metaJson as unknown as { shots: Record<string, { h: number; url: string }>; rects: Record<string, Rect> };

/* ───────── 브랜드 ───────── */
type Brand = { name: string; site: string; accent: string; hi: string; soft: string; ink: string; bg: string };
const BRANDS: Record<string, Brand> = {
  rdy: { name: "준비해", site: "readyhae.ggm.kr", accent: "#1C2B4F", hi: "#F4B400", soft: "#FFF1C2", ink: "#18223A", bg: "#F3F5F9" },
  rh: { name: "기록해", site: "diary.ggm.kr", accent: "#b52701", hi: "#b52701", soft: "#ffdad2", ink: C.ink, bg: C.bgWarm },
};

/** 로고 옆 약어 표시(2026-11-22 사이트와 같게: 기록해 ㄱㄹ · 준비해 ㅈㅂ) */
const Mark: React.FC<{ text: string; size: number; bg: string; fg?: string }> = ({ text, size, bg, fg = "#fff" }) => (
  <span style={{ height: size, padding: `0 ${size * 0.36}px`, background: bg, color: fg, display: "inline-grid", placeItems: "center",
    borderRadius: size * 0.3, fontFamily: FONT, fontSize: size * 0.44, fontWeight: 800, letterSpacing: size * 0.04 }}>{text}</span>
);
const Logo: React.FC<{ b: string; size?: number }> = ({ b, size = 30 }) =>
  b === "rdy" ? (
    // 사이트처럼 노란 밑줄이 '준비해 ㅈㅂ' 전체 아래로 이어진다
    <div style={{ display: "inline-flex", flexDirection: "column", fontFamily: FONT }}>
      <div style={{ display: "flex", alignItems: "center", gap: size * 0.26 }}>
        <span style={{ fontSize: size * 1.05, fontWeight: 900, letterSpacing: -0.5, color: BRANDS.rdy.ink, lineHeight: 1 }}>준비해</span>
        <Mark text="ㅈㅂ" size={size * 0.62} bg={BRANDS.rdy.accent} />
      </div>
      <span style={{ height: Math.max(4, size * 0.16), background: BRANDS.rdy.hi, marginTop: size * 0.12, borderRadius: 2 }} />
    </div>
  ) : (
    <div style={{ display: "flex", alignItems: "center", gap: size * 0.32, fontFamily: FONT, color: C.ink }}>
      <span style={{ fontSize: size * 0.95, fontWeight: 850, letterSpacing: -0.5 }}>기록해</span>
      <Mark text="ㄱㄹ" size={size} bg={C.ink} />
    </div>
  );

/* ───────── 위치 도우미 ───────── */
const keys = (v?: string | string[]) => (v == null ? [] : Array.isArray(v) ? v : [v]);
function union(shot: string, v?: string | string[]): Rect | null {
  const rs = keys(v).filter((k) => k !== "top").map((k) => META.rects[`${shot}.${k}`]).filter(Boolean);
  if (!rs.length) return null;
  const x = Math.min(...rs.map((r) => r.x)), y = Math.min(...rs.map((r) => r.y));
  const x2 = Math.max(...rs.map((r) => r.x + r.w)), y2 = Math.max(...rs.map((r) => r.y + r.h));
  return { x, y, w: x2 - x, h: y2 - y };
}
/** 확대할 곳이 화면에 넉넉히 들어오게 배율을 정한다 */
function camFor(b: Beat): { x: number; y: number; z: number } {
  const r = union(b.shot, b.focus);
  if (!r) return { x: 720, y: 450, z: 1 };
  const pad = 70;
  const z = b.z ?? Math.max(1, Math.min(1.9, 1440 / (r.w + pad * 2), 900 / (r.h + pad * 2)));
  return { x: r.x + r.w / 2, y: r.y + r.h / 2, z };
}

/* ───────── 강조·말풍선 ───────── */
function Hl({ m, frame, r, from, to, color }: { m: Mapper; frame: number; r: Rect; from: number; to: number; color: string }) {
  const a = Math.min(prog(frame, from, 14), 1 - prog(frame, to - 10, 10, ease));
  if (a <= 0) return null;
  const pad = 8;
  const q = m.rect({ x: r.x - pad, y: r.y - pad, w: r.w + pad * 2, h: r.h + pad * 2 });
  const pulse = 1 + Math.sin(Math.max(0, frame - from) / 9) * 0.006;
  return (
    <div style={{ position: "absolute", left: q.x, top: q.y, width: q.w, height: q.h, borderRadius: 14, border: `4px solid ${color}`,
      opacity: a, transform: `scale(${pulse})`, boxShadow: `0 0 0 9999px rgba(20,22,30,${0.3 * a})`, pointerEvents: "none" }} />
  );
}
function Tip({ m, frame, r, text, from, to, bg, fg }: { m: Mapper; frame: number; r: Rect; text: string; from: number; to: number; bg: string; fg: string }) {
  const a = Math.min(prog(frame, from, 14), 1 - prog(frame, to - 10, 10, ease));
  if (a <= 0) return null;
  const q = m.rect(r);
  const below = q.y < 110;                       // 위쪽에 자리가 없으면 아래에
  const cx = Math.min(Math.max(q.x + q.w / 2, 130), 1170 - 130);
  const y = below ? q.y + q.h + 22 : q.y - 22;
  return (
    <div style={{ position: "absolute", left: cx, top: y, transform: `translate(-50%, ${below ? 0 : -100}%) translateY(${(1 - a) * (below ? -10 : 10)}px)`,
      opacity: a, zIndex: 6, pointerEvents: "none" }}>
      <div style={{ position: "relative", background: bg, color: fg, fontFamily: FONT, fontSize: 25, fontWeight: 800, padding: "10px 20px",
        borderRadius: 14, whiteSpace: "nowrap", boxShadow: "0 10px 24px rgba(0,0,0,0.25)" }}>
        {text}
        <span style={{ position: "absolute", left: "50%", [below ? "top" : "bottom"]: -9, width: 18, height: 18, background: bg,
          transform: "translateX(-50%) rotate(45deg)", borderRadius: 3 } as React.CSSProperties} />
      </div>
    </div>
  );
}

/* ───────── 장면 ───────── */
const FX = 650, FY = 150, FW = 1170;

/** 왼쪽: 단계 번호 + 제목 + 따라 할 순서 */
const StepPanel: React.FC<{ scene: HScene; n: number; total: number; b: Brand; cur: number; tag?: string }> = ({ scene, n, total, b, cur, tag }) => {
  const f = useCurrentFrame();
  const a = prog(f, 2, 22), c = prog(f, 10, 22);
  const items = scene.lines.map((l) => l.do || "").filter(Boolean);
  return (
    <div style={{ position: "absolute", left: 90, top: tag ? 140 : 190, width: 510, fontFamily: FONT }}>
      {tag ? <div style={{ opacity: a, marginBottom: 18 }}><Logo b={tag} size={34} /></div> : null}
      <div style={{ opacity: a, transform: `translateY(${(1 - a) * 16}px)`, display: "flex", alignItems: "baseline", gap: 12 }}>
        <span style={{ fontSize: 96, fontWeight: 900, color: b.accent, lineHeight: 1, letterSpacing: -3 }}>{n}</span>
        <span style={{ fontSize: 26, fontWeight: 700, color: C.muted }}>/ {total}</span>
      </div>
      <div style={{ opacity: a, transform: `translateY(${(1 - a) * 18}px)`, marginTop: 10, fontSize: 52, fontWeight: 850, color: C.ink,
        letterSpacing: -1.4, lineHeight: 1.2, wordBreak: "keep-all" }}>{scene.title}</div>
      <div style={{ opacity: c, marginTop: 34, display: "flex", flexDirection: "column", gap: 14 }}>
        {items.map((t, i) => {
          const on = i === cur, done = i < cur;
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 14, padding: "12px 18px", borderRadius: 16,
              background: on ? b.accent : done ? "rgba(255,255,255,0.7)" : "rgba(255,255,255,0.45)",
              border: `2px solid ${on ? b.accent : "rgba(0,0,0,0.06)"}`, transform: `scale(${on ? 1.03 : 1})`, transformOrigin: "0 50%" }}>
              <span style={{ width: 34, height: 34, borderRadius: 17, flex: "none", display: "grid", placeItems: "center", fontSize: 18, fontWeight: 800,
                background: on ? b.hi : done ? b.accent : "#e4e1e0", color: on ? (b.hi === "#F4B400" ? b.ink : "#fff") : "#fff" }}>
                {done ? <Icon name="check" size={20} color="#fff" stroke={3} /> : i + 1}
              </span>
              <span style={{ fontSize: 25, fontWeight: on ? 800 : 600, color: on ? "#fff" : done ? C.ink : "#7d7471", wordBreak: "keep-all" }}>{t}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const StepScene: React.FC<{ scene: HScene; n: number; total: number; brand: string; tag?: string }> = ({ scene, n, total, brand, tag }) => {
  const f = useCurrentFrame();
  const b = BRANDS[brand];
  const D = scene.frames;
  // beat 시작 시각: 첫 문장은 장면 처음부터, 나머지는 문장 시작보다 조금 앞서
  const beats = scene.lines.map((l, i) => ({ b: l.beat as Beat, at: i === 0 ? 0 : Math.max(0, l.at - 14) }));
  let prevShot = "";
  beats.forEach((x) => { if (!x.b.shot) x.b.shot = prevShot; prevShot = x.b.shot; });
  const cur = beats.reduce((acc, x, i) => (f >= x.at ? i : acc), 0);

  // 화면이 바뀔 때마다 레이어를 새로 만든다
  const layers: Layer[] = [];
  let i = 0;
  while (i < beats.length) {
    let j = i;
    while (j + 1 < beats.length && beats[j + 1].b.shot === beats[i].b.shot) j++;
    const group = beats.slice(i, j + 1);
    const shot = group[0].b.shot;
    const cam: CamKey[] = [];
    group.forEach((g, k) => {
      const t = camFor(g.b);
      if (k === 0) cam.push({ f: g.at, ...t });
      else { const p = camFor(group[k - 1].b); cam.push({ f: g.at, ...p }); cam.push({ f: g.at + 40, ...t }); }
    });
    const ends = group.map((g, k) => (k + 1 < group.length ? group[k + 1].at : j + 1 < beats.length ? beats[j + 1].at : D));
    layers.push({
      name: "h_" + shot, h: META.shots[shot]?.h ?? 900, url: META.shots[shot]?.url ?? b.site, start: group[0].at, fade: 12, cam,
      overlay: (m, fr) => (
        <>
          {group.map((g, k) => {
            const hr = union(shot, g.b.hl);
            const cr = g.b.click ? union(shot, g.b.click) : null;
            const tipR = hr ?? cr;
            const s0 = g.at + (k === 0 ? 20 : 44), e0 = ends[k] + 4;
            return (
              <React.Fragment key={k}>
                {hr && <Hl m={m} frame={fr} r={hr} from={s0} to={e0} color={b.hi} />}
                {g.b.tip && tipR && <Tip m={m} frame={fr} r={tipR} text={g.b.tip} from={s0 + 8} to={e0} bg={b.hi} fg={b.hi === "#F4B400" ? b.ink : "#fff"} />}
                {cr && (
                  <Cursor m={m} frame={fr} show={[g.at + 10, e0]} keys={[
                    { f: g.at + 10, x: cr.x + cr.w / 2 + 160, y: cr.y + cr.h / 2 + 120 },
                    { f: Math.min(e0 - 30, g.at + 70), x: cr.x + cr.w / 2, y: cr.y + cr.h / 2 },
                    { f: Math.min(e0 - 20, g.at + 80), x: cr.x + cr.w / 2, y: cr.y + cr.h / 2, click: true },
                  ]} />
                )}
              </React.Fragment>
            );
          })}
        </>
      ),
    });
    i = j + 1;
  }
  const rise = prog(f, 0, 26);
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D) }}>
      <StepPanel scene={scene} n={n} total={total} b={b} cur={cur} tag={tag} />
      <div style={{ position: "absolute", inset: 0, transform: `translateY(${(1 - rise) * 50}px)` }}>
        <BrowserFrame x={FX} y={FY} w={FW} layers={layers} badge={
          // 누를 곳(오른쪽 위 메뉴 등)을 가리지 않게 왼쪽 아래에 둔다
          <div style={{ position: "absolute", left: 18, bottom: 16, zIndex: 5, opacity: prog(f, 24, 14), background: "rgba(25,28,29,0.82)",
            color: "#fff", fontFamily: FONT, fontWeight: 700, fontSize: 18, padding: "8px 14px", borderRadius: 999 }}>화면 예시 · 가상 데이터</div>
        } />
      </div>
      <Subtitles scene={scene as unknown as SceneT} bottom={34} fontSize={36} maxWidth={1700} />
    </AbsoluteFill>
  );
};

const IntroScene: React.FC<{ scene: HScene; brand: string; steps: HScene[] }> = ({ scene, brand, steps }) => {
  const f = useCurrentFrame();
  const b = BRANDS[brand];
  const D = scene.frames;
  const l1 = scene.lines[1]?.at ?? Math.round(D * 0.4);
  const a = prog(f, 4, 26), t = prog(f, 16, 24);
  const up = prog(f, l1 - 20, 30, ease);
  const out = 1 - prog(f, D - 12, 12, ease);
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 330 - up * 230, display: "flex", flexDirection: "column", alignItems: "center",
        transform: `scale(${1 - up * 0.25})`, transformOrigin: "50% 0%" }}>
        <div style={{ opacity: a, transform: `scale(${0.9 + a * 0.1})` }}><Logo b={brand} size={92} /></div>
        <div style={{ opacity: t, marginTop: 34, fontSize: 84, fontWeight: 900, color: C.ink, letterSpacing: -2 }}>
          사용법 <span style={{ color: b.hi === "#F4B400" ? b.accent : b.accent, background: b.soft, padding: "0 18px", borderRadius: 16 }}>쉽게 따라 하기</span>
        </div>
      </div>
      <div style={{ position: "absolute", top: 430, left: 0, right: 0, display: "flex", justifyContent: "center" }}>
        <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.ceil(steps.length / 2)}, 1fr)`, gap: 16, maxWidth: 1600 }}>
          {steps.map((s, i) => {
            const p = prog(f, l1 + 4 + i * 6, 18);
            return (
              <div key={s.id} style={{ opacity: p, transform: `translateY(${(1 - p) * 20}px)`, display: "flex", alignItems: "center", gap: 12,
                background: "#fff", borderRadius: 16, padding: "14px 20px", boxShadow: "0 10px 26px rgba(0,0,0,0.07)", border: "1px solid rgba(0,0,0,0.05)" }}>
                <span style={{ width: 38, height: 38, borderRadius: 19, background: b.accent, color: "#fff", display: "grid", placeItems: "center",
                  fontSize: 19, fontWeight: 800, flex: "none" }}>{i + 1}</span>
                <span style={{ fontSize: 24, fontWeight: 750, color: C.ink, whiteSpace: "nowrap" }}>{s.title}</span>
              </div>
            );
          })}
        </div>
      </div>
      <Subtitles scene={scene as unknown as SceneT} bottom={34} fontSize={36} maxWidth={1700} />
    </AbsoluteFill>
  );
};

const OutroScene: React.FC<{ scene: HScene; brand: string }> = ({ scene, brand }) => {
  const f = useCurrentFrame();
  const b = BRANDS[brand];
  const D = scene.frames;
  const a = prog(f, 4, 26), c = prog(f, 24, 24), d = prog(f, 40, 20);
  const out = 1 - prog(f, D - 30, 30, ease);
  const note = brand === "rdy" ? "일부 기능은 학교가 준비해 이용권을 신청해야 쓸 수 있어요 · 화면 속 학교·학생은 가상 예시입니다"
    : "일지·자기소개서 등 일부 기능은 학교 또는 개인 이용권이 필요해요 · 화면 속 학교·학생은 가상 예시입니다";
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", paddingBottom: 80 }}>
      <div style={{ opacity: a, transform: `scale(${0.9 + a * 0.1})` }}><Logo b={brand} size={96} /></div>
      <div style={{ opacity: c, marginTop: 40, display: "flex", alignItems: "center", gap: 14, background: b.accent, color: "#fff", padding: "18px 40px",
        borderRadius: 999, fontSize: 46, fontWeight: 800 }}>
        <Icon name="link" size={40} color={b.hi === "#F4B400" ? b.hi : "#ffb199"} stroke={2.2} /> {b.site}
      </div>
      <div style={{ opacity: d, marginTop: 36, fontSize: 23, fontWeight: 600, color: C.muted }}>{note}</div>
      <Subtitles scene={scene as unknown as SceneT} bottom={34} fontSize={36} maxWidth={1700} />
    </AbsoluteFill>
  );
};

/** 준비해는 푸른 회색, 기록해는 따뜻한 배경 */
const Bg: React.FC<{ brand: string }> = ({ brand }) =>
  brand === "rdy" ? (
    <AbsoluteFill style={{ background: BRANDS.rdy.bg }}>
      <div style={{ position: "absolute", width: 1300, height: 1300, borderRadius: "50%", right: -420, top: -620,
        background: "radial-gradient(circle, rgba(255,241,194,0.95) 0%, rgba(255,241,194,0) 65%)" }} />
      <div style={{ position: "absolute", width: 1150, height: 1150, borderRadius: "50%", left: -480, bottom: -700,
        background: "radial-gradient(circle, rgba(200,212,236,0.8) 0%, rgba(200,212,236,0) 65%)" }} />
    </AbsoluteFill>
  ) : <Background />;

/* ───────── 합본(준비해 → 기록해) 전용 장면 ───────── */
const Pill: React.FC<{ b: Brand; n: number; title: string; p: number }> = ({ b, n, title, p }) => (
  <div style={{ opacity: p, transform: `translateY(${(1 - p) * 16}px)`, display: "flex", alignItems: "center", gap: 10, background: "#fff",
    borderRadius: 14, padding: "10px 16px", boxShadow: "0 8px 20px rgba(0,0,0,0.06)", border: "1px solid rgba(0,0,0,0.05)" }}>
    <span style={{ width: 32, height: 32, borderRadius: 16, background: b.accent, color: "#fff", display: "grid", placeItems: "center",
      fontSize: 16, fontWeight: 800, flex: "none" }}>{n}</span>
    <span style={{ fontSize: 21, fontWeight: 750, color: C.ink, whiteSpace: "nowrap" }}>{title}</span>
  </div>
);

const BothIntro: React.FC<{ scene: HScene; groups: { brand: string; steps: HScene[] }[] }> = ({ scene, groups }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const l1 = scene.lines[1]?.at ?? Math.round(D * 0.4);
  const a = prog(f, 4, 26), t = prog(f, 16, 24);
  const up = prog(f, l1 - 20, 30, ease);
  const out = 1 - prog(f, D - 12, 12, ease);
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 300 - up * 240, display: "flex", flexDirection: "column", alignItems: "center",
        transform: `scale(${1 - up * 0.32})`, transformOrigin: "50% 0%" }}>
        <div style={{ opacity: a, display: "flex", alignItems: "center", gap: 46 }}>
          <Logo b="rdy" size={80} />
          <span style={{ fontSize: 64, fontWeight: 800, color: C.muted }}>+</span>
          <Logo b="rh" size={80} />
        </div>
        <div style={{ opacity: t, marginTop: 34, fontSize: 80, fontWeight: 900, color: C.ink, letterSpacing: -2 }}>
          사용법 <span style={{ color: BRANDS.rdy.accent, background: BRANDS.rdy.soft, padding: "0 18px", borderRadius: 16 }}>한 번에 따라 하기</span>
        </div>
      </div>
      <div style={{ position: "absolute", top: 330, left: 80, right: 80, display: "flex", gap: 36, justifyContent: "center" }}>
        {groups.map((g, gi) => {
          const b = BRANDS[g.brand];
          const base = l1 + 4 + gi * 50;
          return (
            <div key={g.brand} style={{ flex: 1, maxWidth: 860, background: g.brand === "rdy" ? "rgba(255,241,194,0.55)" : "rgba(255,218,210,0.55)",
              borderRadius: 26, padding: "22px 24px 26px", opacity: prog(f, base - 6, 18) }}>
              <div style={{ display: "flex", alignItems: "center", gap: 16, marginBottom: 18 }}>
                <Logo b={g.brand} size={36} />
                <span style={{ fontSize: 24, fontWeight: 750, color: C.muted }}>{g.brand === "rdy" ? "합격 후 · 입학 전" : "입학 후 · 3년 동안"}</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                {g.steps.map((s, i) => <Pill key={s.id} b={b} n={i + 1} title={s.title} p={prog(f, base + i * 4, 16)} />)}
              </div>
            </div>
          );
        })}
      </div>
      <Subtitles scene={scene as unknown as SceneT} bottom={34} fontSize={36} maxWidth={1700} />
    </AbsoluteFill>
  );
};

const BridgeScene: React.FC<{ scene: HScene; steps: HScene[] }> = ({ scene, steps }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const b = BRANDS.rh;
  const a = prog(f, 4, 24), c = prog(f, 18, 24);
  const out = 1 - prog(f, D - 14, 14, ease);
  return (
    <AbsoluteFill style={{ opacity: Math.min(prog(f, 0, 14), out), fontFamily: FONT, display: "flex", flexDirection: "column", alignItems: "center",
      justifyContent: "center", paddingBottom: 150 }}>
      <div style={{ opacity: a, display: "flex", alignItems: "center", gap: 30, transform: `scale(${0.92 + a * 0.08})` }}>
        <span style={{ opacity: 0.45 }}><Logo b="rdy" size={52} /></span>
        <span style={{ fontSize: 60, fontWeight: 800, color: b.accent }}>→</span>
        <Logo b="rh" size={92} />
      </div>
      <div style={{ opacity: c, marginTop: 40, fontSize: 70, fontWeight: 900, color: C.ink, letterSpacing: -2 }}>
        입학한 뒤에는 <span style={{ color: b.accent, background: b.soft, padding: "0 18px", borderRadius: 16 }}>기록해</span>
      </div>
      <div style={{ marginTop: 44, display: "grid", gridTemplateColumns: "repeat(5, auto)", gap: 12 }}>
        {steps.map((s, i) => <Pill key={s.id} b={b} n={i + 1} title={s.title} p={prog(f, 40 + i * 5, 16)} />)}
      </div>
      <Subtitles scene={scene as unknown as SceneT} bottom={34} fontSize={36} maxWidth={1700} />
    </AbsoluteFill>
  );
};

const BothOutro: React.FC<{ scene: HScene }> = ({ scene }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const c = prog(f, 24, 24), d = prog(f, 40, 20);
  const out = 1 - prog(f, D - 30, 30, ease);
  return (
    <AbsoluteFill style={{ opacity: out, fontFamily: FONT, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", paddingBottom: 80 }}>
      <div style={{ display: "flex", gap: 70, alignItems: "flex-start" }}>
        {(["rdy", "rh"] as const).map((k, i) => {
          const b = BRANDS[k];
          return (
            <div key={k} style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 34, opacity: prog(f, 4 + i * 12, 24) }}>
              <Logo b={k} size={84} />
              <div style={{ opacity: c, display: "flex", alignItems: "center", gap: 12, background: b.accent, color: "#fff", padding: "16px 34px",
                borderRadius: 999, fontSize: 40, fontWeight: 800 }}>
                <Icon name="link" size={34} color={k === "rdy" ? b.hi : "#ffb199"} stroke={2.2} /> {b.site}
              </div>
            </div>
          );
        })}
      </div>
      <div style={{ opacity: d, marginTop: 46, fontSize: 30, fontWeight: 750, color: C.ink }}>이메일·비밀번호 하나로 두 곳 모두 로그인</div>
      <div style={{ opacity: d, marginTop: 18, fontSize: 23, fontWeight: 600, color: C.muted }}>
        일부 기능은 학교 또는 개인 이용권이 필요해요 · 화면 속 학교·학생은 가상 예시입니다</div>
      <Subtitles scene={scene as unknown as SceneT} bottom={34} fontSize={36} maxWidth={1700} />
    </AbsoluteFill>
  );
};

export const HowtoMain: React.FC<{ name: string }> = ({ name }) => {
  const frame = useCurrentFrame();
  const tl = HOWTO[name];
  const both = name === "both";
  const brandOf = (s: HScene) => s.brand ?? tl.brand;
  const steps = tl.scenes.filter((s) => s.kind === "step");
  const stepsOf = (br: string) => steps.filter((s) => brandOf(s) === br);
  const speech = tl.scenes.flatMap((s) => s.lines.map((l) => [s.from + l.at, s.from + l.at + l.frames] as const));
  const bgmVolume = (fr: number) => {
    let duck = 0;
    for (const [a, b2] of speech) duck = Math.max(duck, interpolate(fr, [a - 15, a, b2, b2 + 15], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
    return (0.14 + (0.045 - 0.14) * duck) * (1 - prog(fr, tl.frames - 90, 90, ease));
  };
  // 배경: 합본은 준비해 → 기록해로 넘어가는 곳에서 천천히 바꾼다
  const rhFrom = both ? (tl.scenes.find((s) => brandOf(s) === "rh")?.from ?? tl.frames) : tl.brand === "rh" ? 0 : tl.frames;
  const rhA = rhFrom <= 0 ? 1 : prog(frame, rhFrom - 20, 40, ease);
  return (
    <AbsoluteFill style={{ background: BRANDS[tl.brand].bg }}>
      {rhA < 1 ? <Bg brand="rdy" /> : null}
      {rhA > 0 ? <AbsoluteFill style={{ opacity: rhA }}><Bg brand="rh" /></AbsoluteFill> : null}
      {tl.scenes.map((s) => {
        const br = brandOf(s);
        return (
          <Sequence key={s.id} from={s.from} durationInFrames={s.frames} name={s.id}>
            {s.kind === "intro" ? (both ? <BothIntro scene={s} groups={[{ brand: "rdy", steps: stepsOf("rdy") }, { brand: "rh", steps: stepsOf("rh") }]} />
              : <IntroScene scene={s} brand={br} steps={steps} />)
              : s.kind === "bridge" ? <BridgeScene scene={s} steps={stepsOf("rh")} />
              : s.kind === "outro" ? (both ? <BothOutro scene={s} /> : <OutroScene scene={s} brand={br} />)
              : <StepScene scene={s} n={stepsOf(br).indexOf(s) + 1} total={stepsOf(br).length} brand={br} tag={both ? br : undefined} />}
          </Sequence>
        );
      })}
      {tl.scenes.flatMap((s) => s.lines.map((l, i) => (
        <Sequence key={`${s.id}-${i}`} from={s.from + l.at} durationInFrames={l.frames + 6} name={`vo:${s.id}:${i}`}>
          <Audio src={staticFile(l.src)} volume={1} />
        </Sequence>
      )))}
      <Audio src={staticFile(`audio/bgm_howto_${name}.wav`)} volume={bgmVolume} />
    </AbsoluteFill>
  );
};
