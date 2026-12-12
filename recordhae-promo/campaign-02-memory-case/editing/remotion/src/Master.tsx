import React from "react";
import { AbsoluteFill, Audio, Easing, Img, Sequence, interpolate, random, staticFile, useCurrentFrame } from "remotion";
import { CourtWall, Spotlight, WitnessStand } from "./components/Courtroom";
import { Camera, FilmLook, Subtitle } from "./components/Film";
import { ManFront, StudentTop } from "./components/Figures";
import { Gavel } from "./components/Props";
import { Chip, Clock, Helmet, Mic, Paper, Pen, PhoneScreen } from "./components/Props2";
import { Robot } from "./components/Robot";
import { CourtWide, InterviewOTS, InterviewRoom, Interviewer, Judge, JudgeBench } from "./components/Rooms";
import { ProsecutorBack, StudentBack } from "./components/Silhouettes";
import { C, FONT, H, W } from "./theme";
import tl from "./timeline.json";

// THE MEMORY CASE — 본편. 샷 순서·길이는 timeline.json(= editing/build_audio.py 가 만든 것)을 따른다.
const FPS = tl.fps;
const s = (sec: number) => Math.round(sec * FPS);
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.inOut(Easing.sin);
const TOP = 1150; // 증인석 윗면

type ShotProps = { len: number };
const useF = () => useCurrentFrame();

// ---------- 공통 장면 조각 ----------
const Witness: React.FC<{ light?: number; plate?: [string, string]; children: React.ReactNode; wall?: boolean }> = ({
  light = 1,
  plate,
  children,
  wall = true,
}) => (
  <AbsoluteFill>
    {wall && <CourtWall dim={0.55 + 0.45 * light} />}
    <Spotlight on={light} />
    <WitnessStand topY={TOP} lit={light} plate={plate} />
    <div style={{ filter: `brightness(${0.25 + 0.85 * light})` }}>{children}</div>
  </AbsoluteFill>
);

const RobotOn: React.FC<{ look: number; wheel: number; near: number }> = ({ look, wheel, near }) => (
  <div style={{ position: "absolute", left: W / 2 - 300, top: TOP + 34 - 330, transform: `scale(${near})`, transformOrigin: "50% 95%" }}>
    <Robot look={look} wheel={wheel} />
  </div>
);
const MicOn: React.FC<{ led: number; tilt: number }> = ({ led, tilt }) => (
  <div style={{ position: "absolute", left: W / 2 - 180, top: TOP + 30 - 606 }}>
    <Mic led={led} tilt={tilt} width={360} />
  </div>
);
const HelmetOn: React.FC<{ strap?: number; droop?: number; turn?: number }> = (p) => (
  <div style={{ position: "absolute", left: W / 2 - 260, top: TOP + 34 - 372 }}>
    <Helmet {...p} width={520} />
  </div>
);

// 세 증인 나란히(03L·03M)
const Trio: React.FC<{ turn: number }> = ({ turn }) => (
  <>
    <div style={{ position: "absolute", left: 250 - 165, top: TOP + 30 - 180, transform: `translateX(${turn * 20}px) scaleX(${1 - turn * 0.28})` }}>
      <Robot look={-0.6 + turn * 0.6} wheel={turn * 30} width={330} />
    </div>
    <div style={{ position: "absolute", left: 540 - 100, top: TOP + 30 - 337 }}>
      <Mic led={0} tilt={turn * 14} width={200} />
    </div>
    <div style={{ position: "absolute", left: 830 - 150, top: TOP + 30 - 214 }}>
      <Helmet turn={turn} droop={1} width={300} />
    </div>
  </>
);

// 판사석의 판사(낮은 앵글)
const JudgeScene: React.FC<{ nod?: number; glint?: number; tilt?: number }> = ({ nod = 0, glint = 0.7, tilt = 0 }) => (
  <AbsoluteFill>
    <CourtWall dim={0.7} />
    <Spotlight on={0.85} cx={540} topY={-60} bottomY={760} spread={340} />
    <Judge x={40} y={420} width={1000} nod={nod} glint={glint} tilt={tilt} />
    <JudgeBench top={1180} />
  </AbsoluteFill>
);

const Blurred: React.FC<{ px?: number; bright?: number; children: React.ReactNode }> = ({ px = 3, bright = 0.85, children }) => (
  <AbsoluteFill style={{ filter: `blur(${px}px) brightness(${bright})` }}>{children}</AbsoluteFill>
);

const shake = (f: number, at: number, amp = 14, len = 7) => {
  if (f < at) return 0;
  const k = Math.max(0, 1 - (f - at) / len);
  return (random(`sh${f}`) * 2 - 1) * amp * k;
};

// ---------- S01 면접 ----------
const S01A: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const press = f >= s(0.12) && f < s(0.12) + 3 ? 1 : 0;
  return (
    <AbsoluteFill style={{ background: "linear-gradient(160deg,#e8d6b8,#c9ab83)" }}>
      <Camera scale={interpolate(f, [0, len], [1.0, 1.05])}>
        <div style={{ position: "absolute", left: 150, top: 300, transform: "rotate(-7deg)" }}>
          <Paper width={700} />
        </div>
        <div style={{ position: "absolute", left: 120, top: 1330, transform: "rotate(-24deg)" }}>
          <Pen press={press} width={900} />
        </div>
        <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(200,225,240,.18), rgba(0,0,0,.12))" }} />
      </Camera>
    </AbsoluteFill>
  );
};

const S01B: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.0, 1.03])} oy={60}>
      <InterviewOTS lean={interpolate(f, [s(0.1), s(0.4)], [0, 0.12], clamp)} />
    </Camera>
  );
};

const S01C: React.FC<ShotProps> = () => {
  const f = useF();
  return (
    <InterviewRoom>
      <Interviewer x={40} y={420} width={1000} nod={interpolate(f, [0, 6], [0, 4], clamp)} glint={0.5 + 0.4 * Math.sin(f / 4)} />
    </InterviewRoom>
  );
};

const S01D: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const sec = 37 + (f >= s(0.15) ? 1 : 0) + (f >= s(1.15) ? 1 : 0);
  return (
    <AbsoluteFill style={{ background: "#dfe6ea", alignItems: "center", justifyContent: "center" }}>
      <Camera scale={interpolate(f, [0, len], [1.0, 1.08])}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
          <Clock sec={sec} size={860} />
        </AbsoluteFill>
      </Camera>
    </AbsoluteFill>
  );
};

// ---------- S02 법정 ----------
const Lids: React.FC<{ close: number }> = ({ close }) => {
  const h = (H / 2) * close + 40 * close;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div style={{ position: "absolute", left: -200, right: -200, top: -60, height: h + 60, background: "#000", borderRadius: "0 0 50% 50% / 0 0 120px 120px" }} />
      <div style={{ position: "absolute", left: -200, right: -200, bottom: -60, height: h + 60, background: "#000", borderRadius: "50% 50% 0 0 / 120px 120px 0 0" }} />
    </AbsoluteFill>
  );
};

const CourtWideScene: React.FC<{ light?: number }> = ({ light = 1 }) => (
  <AbsoluteFill>
    <CourtWall dim={0.6} />
    <Spotlight on={0.7 * light} cx={540} topY={-80} bottomY={1220} spread={300} />
    <CourtWide light={light} />
  </AbsoluteFill>
);

const S02A: React.FC<ShotProps> = () => {
  const f = useF();
  const sw = s(0.42);
  const close = f < sw ? interpolate(f, [0, s(0.32)], [0, 1], { ...clamp, easing: Easing.in(Easing.quad) }) : interpolate(f, [sw, s(0.85)], [1, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {f < sw ? (
        <InterviewOTS />
      ) : (
        <Camera scale={1.35} oy={0} y={0}>
          <CourtWideScene />
        </Camera>
      )}
      <Lids close={close} />
    </AbsoluteFill>
  );
};

const S02B: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const p = interpolate(f, [0, len], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={1.35 - 0.35 * p} oy={0}>
        <CourtWideScene />
      </Camera>
    </AbsoluteFill>
  );
};

const S02C: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.0, 1.07])} oy={40}>
      <JudgeScene glint={0.5 + 0.3 * Math.sin(f / 6)} />
    </Camera>
  );
};

// 검사 뒤에서 판사석을 본다 — 검사가 일어선다
const S02D: React.FC<ShotProps> = () => {
  const f = useF();
  const rise = interpolate(f, [0, s(0.3)], [1, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Blurred px={3}>
        <CourtWall dim={0.5} />
        <div style={{ position: "absolute", inset: 0, transform: "scale(0.62) translate(160px, -120px)", transformOrigin: "50% 30%" }}>
          <JudgeScene />
        </div>
      </Blurred>
      <ProsecutorBack x={-240} y={1000 + rise * 120} scale={1.45} />
    </AbsoluteFill>
  );
};

// 피고인석, 도윤 뒤에서 판사석
const CourtOTSStudent: React.FC<{ lean?: number; tilt?: number; dim?: number; children?: React.ReactNode }> = ({ lean = 0, tilt = 0, dim = 1, children }) => (
  <AbsoluteFill style={{ background: "#000" }}>
    <Blurred px={3} bright={0.85 * dim}>
      <CourtWall dim={0.55} />
      {children ?? (
        <div style={{ position: "absolute", inset: 0, transform: "scale(0.6) translate(-150px, -160px)", transformOrigin: "50% 30%" }}>
          <JudgeScene />
        </div>
      )}
    </Blurred>
    <StudentBack x={220} y={1040 - lean * 10} scale={1.38} lean={lean} tilt={tilt} />
  </AbsoluteFill>
);

const S02E: React.FC<ShotProps> = () => {
  const f = useF();
  return <CourtOTSStudent lean={interpolate(f, [s(0.05), s(0.25)], [0, 0.9], { ...clamp, easing: Easing.out(Easing.back(2)) })} />;
};

const S02F: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.08, 1.12])} oy={40}>
      <JudgeScene tilt={interpolate(f, [0, len], [0, -2])} />
    </Camera>
  );
};

const GavelShot: React.FC<{ hitAt: number; big?: boolean }> = ({ hitAt, big }) => {
  const f = useF();
  const hit = s(hitAt);
  const angle =
    f < hit - 3
      ? interpolate(f, [0, Math.max(1, hit - 3)], [hitAt < 0.1 ? 40 : 10, 40], { ...clamp, easing: Easing.out(Easing.cubic) })
      : interpolate(f, [hit - 3, hit], [40, 0], { ...clamp, easing: Easing.in(Easing.quad) });
  return (
    <AbsoluteFill style={{ background: "#0a0604" }}>
      <Camera scale={big ? 1.08 : 1} y={shake(f, hit, big ? 22 : 14, big ? 10 : 7)}>
        <CourtWall dim={0.35} />
        <Spotlight on={0.9} spread={520} bottomY={1300} />
        <div style={{ position: "absolute", left: 0, top: 560 }}>
          <Gavel angle={angle} />
        </div>
      </Camera>
    </AbsoluteFill>
  );
};
const S02G: React.FC<ShotProps> = () => <GavelShot hitAt={0.28} />;

// ---------- S03 증인 ----------
const S03A: React.FC<ShotProps> = () => {
  const f = useF();
  const on = s(0.1);
  const light = f < on ? 0 : f < on + 2 ? 1 : f < on + 4 ? 0.35 : interpolate(f, [on + 4, on + 8], [0.7, 1], clamp);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={1.02 + f * 0.0006}>
        <Witness light={light} plate={["증인 1", "라인트레이서 로봇"]}>
          <RobotOn look={0} wheel={0} near={1} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03B: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const look = interpolate(f, [s(0.1), s(0.9)], [0, 0.7], { ...clamp, easing: ease });
  const roll = interpolate(f, [s(0.1), s(0.45)], [0, 1], { ...clamp, easing: Easing.inOut(Easing.quad) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={interpolate(f, [0, len], [1.28, 1.4])} oy={52}>
        <Witness>
          <RobotOn look={look} wheel={roll * 40} near={1 + roll * 0.035} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const FarWitness: React.FC<{ children: React.ReactNode; scale?: number; x?: number; y?: number }> = ({ children, scale = 0.62, x = 0, y = -90 }) => (
  <Camera scale={scale} oy={48} x={x} y={y}>
    <Witness wall={false}>{children}</Witness>
  </Camera>
);

const S03C: React.FC<ShotProps> = () => {
  const f = useF();
  const lean = interpolate(f, [s(0.08), s(0.22)], [0, 1], { ...clamp, easing: Easing.out(Easing.back(2)) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Blurred>
        <CourtWall dim={0.7} />
        <FarWitness>
          <RobotOn look={0.7} wheel={40} near={1.035} />
        </FarWitness>
      </Blurred>
      <StudentBack x={60} y={1040 - lean * 10} scale={1.38} lean={lean} tilt={lean * -2} />
    </AbsoluteFill>
  );
};

const ProsecutorAt: React.FC<{ children: React.ReactNode; tilt: number; zoom: number }> = ({ children, tilt, zoom }) => (
  <AbsoluteFill style={{ background: "#000" }}>
    <Blurred px={2.5} bright={0.9}>
      <CourtWall dim={0.75} />
      <FarWitness scale={zoom} x={170} y={-60}>
        {children}
      </FarWitness>
    </Blurred>
    <ProsecutorBack x={-250} y={1000} scale={1.45} tilt={tilt} />
  </AbsoluteFill>
);

const S03D: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <ProsecutorAt tilt={interpolate(f, [s(0.2), s(0.5), s(1.4), s(1.8)], [0, 3, 3, -1], clamp)} zoom={interpolate(f, [0, len], [0.7, 0.74])}>
      <RobotOn look={0.7} wheel={40} near={1.035} />
    </ProsecutorAt>
  );
};

const S03E: React.FC<ShotProps> = () => {
  const f = useF();
  const look = interpolate(f, [s(0.2), s(1.0)], [0.7, -1], { ...clamp, easing: ease });
  const back = interpolate(f, [s(0.6), s(1.0)], [0, 1], { ...clamp, easing: Easing.inOut(Easing.quad) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={2.05} oy={51}>
        <Witness plate={["증인 1", "라인트레이서 로봇"]}>
          <RobotOn look={look} wheel={40 - back * 25} near={1.035 - back * 0.03} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03F: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const led = f >= s(0.08) ? 1 : 0;
  const tilt = interpolate(f, [0, s(0.35)], [-5, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={interpolate(f, [0, len], [1.1, 1.2])} oy={52}>
        <Witness plate={["증인 2", "강당 무선 마이크"]}>
          <MicOn led={led} tilt={tilt} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03G: React.FC<ShotProps> = () => (
  <Camera scale={1.16} oy={38}>
    <JudgeScene glint={0.9} />
  </Camera>
);

const S03H: React.FC<ShotProps> = () => {
  const f = useF();
  const t = f / FPS;
  const led = t < 0.35 ? 1 : t < 0.45 ? 0 : t < 0.52 ? 0.6 : 0;
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={2.3} oy={40}>
        <Witness>
          <MicOn led={led} tilt={interpolate(t, [0.5, 1.0], [0, 6], clamp)} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03I: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={interpolate(f, [0, len], [1.05, 1.15])} oy={52}>
        <Witness plate={["증인 3", "실습실 안전모"]}>
          <HelmetOn strap={Math.sin(f / 9) * 2} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03J: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <ProsecutorAt tilt={interpolate(f, [s(0.2), s(0.6), s(1.6), s(2.0)], [0, 4, 4, 0], clamp)} zoom={interpolate(f, [0, len], [0.72, 0.76])}>
      <HelmetOn strap={0} />
    </ProsecutorAt>
  );
};

const S03K: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={interpolate(f, [0, len], [1.9, 1.95])} oy={53}>
        <Witness>
          <HelmetOn strap={Math.sin(f / 6) * 3 * (1 - f / len)} droop={interpolate(f, [len - s(0.5), len], [0, 1], clamp)} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03L: React.FC<ShotProps> = () => {
  const f = useF();
  const turn = interpolate(f, [s(0.12), s(0.45)], [0, 1], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={1.12} oy={55}>
        <Witness>
          <Trio turn={turn} />
        </Witness>
      </Camera>
    </AbsoluteFill>
  );
};

const S03M: React.FC<ShotProps> = () => {
  const f = useF();
  const lean = interpolate(f, [s(0.05), s(0.3)], [0, 0.8], { ...clamp, easing: Easing.out(Easing.back(1.6)) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Blurred>
        <CourtWall dim={0.7} />
        <FarWitness scale={0.66} x={-80}>
          <Trio turn={1} />
        </FarWitness>
      </Blurred>
      <StudentBack x={140} y={1040 - lean * 10} scale={1.38} lean={lean} tilt={lean * 3} />
    </AbsoluteFill>
  );
};

// ---------- S04 ----------
const S04A: React.FC<ShotProps> = () => <GavelShot hitAt={0.05} big />;

const S04C: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.0, 1.22], { easing: ease })} oy={36}>
      <JudgeScene glint={interpolate(f, [len * 0.55, len * 0.7], [0.4, 1], clamp)} />
    </Camera>
  );
};

const S04D: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return <CourtOTSStudent dim={0.75} lean={0} tilt={interpolate(f, [len - s(0.6), len], [0, 3], clamp)} />;
};

const TopDown: React.FC<{ look?: number; phoneX?: number; phoneOn?: number; children?: React.ReactNode }> = ({ look = 0, phoneX, phoneOn = 0, children }) => (
  <AbsoluteFill style={{ background: "#070504" }}>
    {/* 거대한 백지 */}
    <div
      style={{
        position: "absolute",
        left: 60,
        top: 180,
        width: 960,
        height: 1360,
        background: "radial-gradient(ellipse at 50% 40%, #f4f2ec 0%, #dedad0 60%, #b9b4a8 100%)",
        boxShadow: "0 30px 80px rgba(0,0,0,.8)",
      }}
    />
    <AbsoluteFill style={{ background: "radial-gradient(ellipse 60% 50% at 50% 50%, rgba(0,0,0,0) 40%, rgba(0,0,0,.7) 100%)" }} />
    {phoneX !== undefined && (
      <div
        style={{
          position: "absolute",
          left: phoneX,
          top: 1170,
          width: 150,
          height: 300,
          borderRadius: 26,
          background: "#101214",
          border: "5px solid #2d3035",
          boxShadow: `0 10px 30px rgba(0,0,0,.6), 0 0 ${200 * phoneOn}px ${60 * phoneOn}px rgba(242,101,34,${0.55 * phoneOn})`,
          overflow: "hidden",
        }}
      >
        <Img src={staticFile("app/01_home.png")} style={{ width: 140, opacity: phoneOn, filter: `brightness(${1 + phoneOn * 0.3})` }} />
      </div>
    )}
    {children}
    <div style={{ position: "absolute", left: 540 - 150, top: 1480 }}>
      <StudentTop width={300} look={look} />
    </div>
  </AbsoluteFill>
);

const S04E: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.25, 0.95], { easing: Easing.out(Easing.quad) })} oy={70}>
      <TopDown />
    </Camera>
  );
};

// ---------- S05 ----------
const Arm: React.FC<{ x: number }> = ({ x }) => (
  <div style={{ position: "absolute", left: x + 120, top: 1250, width: 900, height: 120 }}>
    {/* 손가락 */}
    <div style={{ position: "absolute", left: -20, top: 6, width: 90, height: 100, borderRadius: 40, background: "#c99b7c" }} />
    {/* 셔츠 소매 + 검은 팔토시 */}
    <div style={{ position: "absolute", left: 50, top: 0, width: 70, height: 120, background: "#f1f1ee", borderRadius: 10 }} />
    <div style={{ position: "absolute", left: 110, top: -6, width: 800, height: 132, background: "#111", borderRadius: 16 }} />
  </div>
);

const S05A: React.FC<ShotProps> = () => {
  const f = useF();
  const x = interpolate(f, [s(0.05), s(0.8)], [1250, 465], { ...clamp, easing: Easing.out(Easing.cubic) });
  const armBack = interpolate(f, [s(0.82), s(1.0)], [0, 700], clamp);
  return (
    <Camera scale={0.95} oy={70}>
      <TopDown phoneX={x}>
        <Arm x={x + armBack} />
      </TopDown>
    </Camera>
  );
};

const ClerkScene: React.FC<{ zoom?: number }> = ({ zoom = 1 }) => {
  const f = useF();
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={zoom} oy={40}>
        <CourtWall dim={0.45} />
        {/* 녹색 스탠드 불빛 */}
        <AbsoluteFill style={{ background: "radial-gradient(ellipse 45% 30% at 18% 92%, rgba(255,214,140,.45), rgba(0,0,0,0) 70%)" }} />
        <div style={{ position: "absolute", left: 90, top: 560 }}>
          <ManFront kind="clerk" width={900} rim="#ffd9a8" glint={0.55 + 0.25 * Math.sin(f / 7)} glintColor="#ffe2b8" />
        </div>
        <div style={{ position: "absolute", left: -20, right: -20, top: 1420, bottom: -20, background: "linear-gradient(#4d2f1d,#1a0e07)" }} />
        <div style={{ position: "absolute", left: 60, top: 1330, width: 130, height: 90 }}>
          <div style={{ width: 130, height: 50, borderRadius: "65px 65px 10px 10px", background: "#1f5a3a" }} />
          <div style={{ width: 10, height: 40, margin: "0 auto", background: "#b98f3c" }} />
        </div>
      </Camera>
    </AbsoluteFill>
  );
};
const S05B: React.FC<ShotProps> = () => <ClerkScene />;
const S05C: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.55, 1.6])} oy={78}>
      <TopDown phoneX={465} look={1} />
    </Camera>
  );
};
const S05D: React.FC<ShotProps> = () => <ClerkScene zoom={1.1} />;

const S05E: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const on = interpolate(f, [0, s(0.5)], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  const zoom = interpolate(f, [s(0.4), len], [1.55, 5.2], { ...clamp, easing: Easing.in(Easing.cubic) });
  const glow = interpolate(f, [0, len], [0, 1], clamp);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={zoom} ox={50} oy={69}>
        <TopDown phoneX={465} phoneOn={on} look={1} />
      </Camera>
      <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 62%, rgba(242,101,34,${0.35 * glow}) 0%, rgba(242,101,34,${0.12 * glow}) 45%, rgba(0,0,0,0) 75%)`, mixBlendMode: "screen" }} />
      <AbsoluteFill style={{ background: "#fff", opacity: interpolate(f, [len - 5, len], [0, 0.55], clamp) }} />
    </AbsoluteFill>
  );
};

// ---------- S06 실제 화면 ----------
const RecordShot: React.FC<{
  len: number;
  src: string;
  chip: string;
  when: string;
  from: number;
  to: number;
  bg: string;
  extra?: React.ReactNode;
}> = ({ len, src, chip, when, from, to, bg, extra }) => {
  const f = useF();
  const scroll = interpolate(f, [s(0.3), len], [from, to], { ...clamp, easing: ease });
  const enter = interpolate(f, [0, 6], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill style={{ background: bg }}>
      {extra}
      <div style={{ position: "absolute", top: 120, left: 0, right: 0, textAlign: "center", opacity: enter }}>
        <Chip text={chip} sub={when} />
      </div>
      <div style={{ position: "absolute", left: (W - 676) / 2, top: 250 + (1 - enter) * 40, opacity: enter }}>
        <PhoneScreen src={src} width={640} scroll={scroll} visibleRatio={1.6} />
      </div>
    </AbsoluteFill>
  );
};

const Bokeh: React.FC<{ color: string; n?: number }> = ({ color, n = 14 }) => {
  const f = useF();
  return (
    <AbsoluteFill>
      {Array.from({ length: n }).map((_, i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: random(`bx${i}`) * W - 60,
            top: random(`by${i}`) * H - 60 + Math.sin((f + i * 20) / 30) * 10,
            width: 80 + random(`bs${i}`) * 160,
            height: 80 + random(`bs${i}`) * 160,
            borderRadius: "50%",
            background: color,
            opacity: 0.18 + random(`bo${i}`) * 0.2,
            filter: "blur(18px)",
          }}
        />
      ))}
    </AbsoluteFill>
  );
};

const S06A: React.FC<ShotProps> = ({ len }) => (
  <RecordShot len={len} src="app/03_journal.png" chip="수업일지" when="3월" from={0} to={420} bg="linear-gradient(170deg,#f6e3c4,#d9b98b)" extra={<Bokeh color="#fff4d8" />} />
);
const S06B: React.FC<ShotProps> = ({ len }) => (
  <RecordShot len={len} src="app/02_journals.png" chip="학교생활일지" when="6월" from={0} to={360} bg="linear-gradient(170deg,#cfe6f2,#9fc4da)" extra={<Bokeh color="#ffffff" />} />
);
const S06C: React.FC<ShotProps> = ({ len }) => (
  <RecordShot
    len={len}
    src="app/05_cover_letter.png"
    chip="자기소개서"
    when="10월"
    from={260}
    to={820}
    bg="linear-gradient(170deg,#1b2436,#0b0f18)"
    extra={
      <>
        <AbsoluteFill style={{ background: "radial-gradient(ellipse 50% 35% at 15% 90%, rgba(255,200,120,.35), rgba(0,0,0,0) 70%)" }} />
        <div style={{ position: "absolute", left: -40, top: 1500, transform: "rotate(-8deg)", opacity: 0.9 }}>
          <Robot look={0.3} width={380} />
        </div>
      </>
    }
  />
);
const S06D: React.FC<ShotProps> = ({ len }) => (
  <RecordShot len={len} src="app/06_interview.png" chip="예상 면접 질문 30개" when="11월" from={0} to={300} bg={`linear-gradient(170deg,#2a1a12,#120a06)`} extra={<Bokeh color={C.brand} n={10} />} />
);

// ---------- S07 다시 면접실 ----------
const S07A: React.FC<ShotProps> = () => <InterviewOTS warm={1} />;
const S07B: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={interpolate(f, [0, len], [1.0, 1.03])} oy={60}>
      <InterviewOTS warm={1} lean={Math.max(0, Math.sin(f / 5)) * 0.06} />
    </Camera>
  );
};
const S07C: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const half = Math.round(len / 2);
  if (f < half) {
    return (
      <AbsoluteFill style={{ background: "linear-gradient(160deg,#eedcbd,#cfb088)" }}>
        <div style={{ position: "absolute", left: 160, top: 260, transform: "rotate(-4deg) scale(1.1)" }}>
          <Paper width={700} written={0.25 + f / len} />
        </div>
      </AbsoluteFill>
    );
  }
  return (
    <InterviewRoom warm={1}>
      <Interviewer x={40} y={420} width={1000} nod={Math.max(0, Math.sin((f - half) / 3)) * 8} />
    </InterviewRoom>
  );
};
const S07D: React.FC<ShotProps> = () => {
  const f = useF();
  return (
    <InterviewRoom warm={1}>
      <Interviewer x={40} y={420} width={1000} nod={interpolate(f, [s(0.05), s(0.22), s(0.45)], [0, 16, 0], clamp)} />
    </InterviewRoom>
  );
};
const S07E: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  return (
    <Camera scale={1.0} x={interpolate(f, [0, len], [-30, 0])}>
      <InterviewOTS warm={1} />
    </Camera>
  );
};
const S07F: React.FC<ShotProps> = ({ len }) => {
  const f = useF();
  const phone = interpolate(f, [s(0.1), s(0.5)], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <Camera scale={interpolate(f, [0, len], [1.1, 1.16])} ox={55} oy={62}>
      <InterviewOTS warm={1} phone={phone} glintColor="#ffb07a" />
    </Camera>
  );
};
const S07G: React.FC<ShotProps> = () => (
  <InterviewRoom warm={1}>
    <Interviewer x={40} y={420} width={1000} glintColor="#ff9a5a" glint={0.95} />
  </InterviewRoom>
);

// ---------- S08 엔드카드 ----------
const S08: React.FC<ShotProps> = () => {
  const f = useF();
  const a = interpolate(f, [s(0.15), s(0.6)], [0, 1], clamp);
  const b = interpolate(f, [s(1.25), s(1.7)], [0, 1], clamp);
  const c = interpolate(f, [s(2.2), s(2.6)], [0, 1], clamp);
  const up = (v: number) => `translateY(${(1 - v) * 14}px)`;
  return (
    <AbsoluteFill style={{ background: C.ink, fontFamily: FONT, color: "#fff", alignItems: "center" }}>
      <div style={{ position: "absolute", top: 470, width: "100%", textAlign: "center", opacity: a, transform: up(a) }}>
        <div style={{ fontSize: 70, fontWeight: 700, lineHeight: 1.4, letterSpacing: -1 }}>
          기억은 흐려져도,
          <br />
          기록은 남는다.
        </div>
      </div>
      <div style={{ position: "absolute", top: 830, width: "100%", display: "flex", flexDirection: "column", alignItems: "center", opacity: b, transform: up(b) }}>
        <div style={{ display: "flex", alignItems: "center", gap: 30 }}>
          <Img src={staticFile("logo/recordhae-icon.svg")} style={{ width: 150, height: 150 }} />
          <span style={{ fontSize: 130, fontWeight: 800, letterSpacing: -3 }}>기록해</span>
        </div>
        <div style={{ marginTop: 34, fontSize: 40, fontWeight: 500, color: "rgba(255,255,255,.72)" }}>당신의 오늘이, 내일의 가능성이 되도록.</div>
      </div>
      <div style={{ position: "absolute", top: 1180, width: "100%", textAlign: "center", opacity: c, transform: up(c) }}>
        <div style={{ fontSize: 58, fontWeight: 800, color: C.brand, letterSpacing: 0.5 }}>diary.ggm.kr</div>
        <div style={{ marginTop: 22, fontSize: 34, fontWeight: 500, color: "rgba(255,255,255,.65)" }}>App Store에서 '기록해' · Android 준비 중</div>
      </div>
    </AbsoluteFill>
  );
};

const SHOTS: Record<string, React.FC<ShotProps>> = {
  "01A": S01A, "01B": S01B, "01C": S01C, "01D": S01D,
  "02A": S02A, "02B": S02B, "02C": S02C, "02D": S02D, "02E": S02E, "02F": S02F, "02G": S02G,
  "03A": S03A, "03B": S03B, "03C": S03C, "03D": S03D, "03E": S03E, "03F": S03F, "03G": S03G, "03H": S03H,
  "03I": S03I, "03J": S03J, "03K": S03K, "03L": S03L, "03M": S03M,
  "04A": S04A, "04C": S04C, "04D": S04D, "04E": S04E,
  "05A": S05A, "05B": S05B, "05C": S05C, "05D": S05D, "05E": S05E,
  "06A": S06A, "06B": S06B, "06C": S06C, "06D": S06D,
  "07A": S07A, "07B": S07B, "07C": S07C, "07D": S07D, "07E": S07E, "07F": S07F, "07G": S07G,
  "08": S08,
};

// 필름 질감은 법정 장면에서만 강하게
const grainFor = (id: string) => (id.startsWith("01") || id.startsWith("07") ? 0.35 : id.startsWith("06") || id === "08" ? 0.25 : 0.75);

type Cue = (string | number)[];
type Shot = { id: string; from: number; frames: number; vo: Cue[]; sfx: Cue[] };

export const Master: React.FC = () => {
  const shots = tl.shots as Shot[];
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {shots.map((sh) => {
        const Comp = SHOTS[sh.id];
        return (
          <Sequence key={sh.id} from={sh.from} durationInFrames={sh.frames}>
            {Comp ? <Comp len={sh.frames} /> : <AbsoluteFill style={{ background: "#300" }} />}
            <FilmLook vignette={grainFor(sh.id)} />
            {sh.sfx.map(([name, at, vol], i) => (
              <Sequence key={`fx${i}`} from={s(at as number)} layout="none">
                <Audio src={staticFile(`audio/sfx/${name}.wav`)} volume={vol as number} />
              </Sequence>
            ))}
            {sh.vo.map(([name, at], i) => (
              <Sequence key={`vo${i}`} from={s(at as number)} layout="none">
                <Audio
                  src={staticFile(`audio/vo/${name}.wav`)}
                  volume={
                    name === "07C_doyun"
                      ? (fr: number) => interpolate(fr, [0, sh.frames - 8, sh.frames], [0.45, 0.45, 0], clamp)
                      : 1
                  }
                />
              </Sequence>
            ))}
          </Sequence>
        );
      })}
      {(tl.beds as Cue[]).map(([name, from, to, vol], i) => (
        <Sequence key={`bed${i}`} from={s(from as number)} durationInFrames={Math.max(1, s((to as number) - (from as number)))}>
          <Audio src={staticFile(`audio/sfx/${name}.wav`)} volume={vol as number} />
        </Sequence>
      ))}
      {(tl.music as (string | number | number[][])[][]).map(([name, from, vol], i) => (
        <Sequence key={`mu${i}`} from={s(from as number)}>
          <Audio
            src={staticFile(`audio/music/${name}.wav`)}
            volume={
              Array.isArray(vol)
                ? (fr: number) => {
                    const pts = vol as number[][];
                    return interpolate(fr / FPS, pts.map((p) => p[0]), pts.map((p) => p[1]), clamp);
                  }
                : (vol as number)
            }
          />
        </Sequence>
      ))}
      {tl.subs.map((sb, i) => (
        <Subtitle key={i} text={sb.text} from={sb.from} dur={sb.frames} />
      ))}
    </AbsoluteFill>
  );
};
