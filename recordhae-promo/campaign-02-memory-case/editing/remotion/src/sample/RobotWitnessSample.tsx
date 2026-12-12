import React from "react";
import { AbsoluteFill, Audio, Easing, Sequence, interpolate, random, staticFile, useCurrentFrame } from "remotion";
import { CourtWall, Spotlight, WitnessStand } from "../components/Courtroom";
import { Camera, FilmLook, Subtitle } from "../components/Film";
import { Gavel } from "../components/Props";
import { Robot } from "../components/Robot";
import { ProsecutorBack, StudentBack } from "../components/Silhouettes";
import { W } from "../theme";
import tl from "../timeline_sample.json";

// 시험 장면: 의사봉 → 증인 1(라인트레이서 로봇) 증언 → 침묵 (shot-list 02G·03A~03E)
const FPS = tl.fps;
const s = (sec: number) => Math.round(sec * FPS);
const shot = (id: string) => tl.shots.find((x) => x.id === id)!;
const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const TOP = 1150; // 증인석 윗면

type RobotState = { look: number; wheel: number; near: number };

// 증인석 위 로봇이 있는 법정 한 장면(카메라는 밖에서 감싼다)
const WitnessScene: React.FC<{ light: number; robot: RobotState; plate?: boolean; wall?: boolean }> = ({
  light,
  robot,
  plate = true,
  wall = true,
}) => (
  <AbsoluteFill>
    {wall && <CourtWall dim={0.55 + 0.45 * light} />}
    <Spotlight on={light} />
    <WitnessStand topY={TOP} lit={light} plate={plate ? ["증인 1", "라인트레이서 로봇"] : undefined} />
    <div
      style={{
        position: "absolute",
        left: W / 2 - 300,
        top: TOP + 34 - 330,
        transform: `scale(${robot.near})`,
        transformOrigin: "50% 95%",
        filter: `brightness(${0.25 + 0.85 * light})`,
      }}
    >
      <Robot look={robot.look} wheel={robot.wheel} />
    </div>
  </AbsoluteFill>
);

const Sfx: React.FC<{ list?: (string | number)[][] }> = ({ list }) => (
  <>
    {(list || []).map(([name, at, vol]) => (
      <Sequence key={String(name)} from={s(at as number)} layout="none">
        <Audio src={staticFile(`audio/sfx/${name}.wav`)} volume={vol as number} />
      </Sequence>
    ))}
  </>
);
const Vo: React.FC<{ list?: (string | number)[][] }> = ({ list }) => (
  <>
    {(list || []).map(([name, at]) => (
      <Sequence key={String(name)} from={s(at as number)} layout="none">
        <Audio src={staticFile(`audio/vo/${name}.wav`)} volume={1} />
      </Sequence>
    ))}
  </>
);

// ---------- 샷 ----------
const Shot02G: React.FC = () => {
  const f = useCurrentFrame();
  const hit = s(0.42);
  const angle =
    f < hit - 3
      ? interpolate(f, [0, hit - 3], [10, 40], { ...clamp, easing: Easing.out(Easing.cubic) })
      : interpolate(f, [hit - 3, hit], [40, 0], { ...clamp, easing: Easing.in(Easing.quad) });
  const k = Math.max(0, 1 - (f - hit) / 7);
  const shake = f >= hit ? (random(`g${f}`) * 2 - 1) * 14 * k : 0;
  return (
    <AbsoluteFill style={{ background: "#0a0604" }}>
      <Camera scale={1} y={shake}>
        <CourtWall dim={0.35} />
        <Spotlight on={0.9} spread={520} bottomY={1300} />
        <div style={{ position: "absolute", left: 0, top: 560 }}>
          <Gavel angle={angle} />
        </div>
      </Camera>
    </AbsoluteFill>
  );
};

const Shot03A: React.FC = () => {
  const f = useCurrentFrame();
  const on = s(0.15);
  // 무대 조명이 켜질 때 한 번 깜빡
  const light = f < on ? 0 : f < on + 2 ? 1 : f < on + 4 ? 0.35 : interpolate(f, [on + 4, on + 8], [0.7, 1], clamp);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={1.02 + f * 0.0006}>
        <WitnessScene light={light} robot={{ look: 0, wheel: 0, near: 1 }} />
      </Camera>
    </AbsoluteFill>
  );
};

const Shot03B: React.FC = () => {
  const f = useCurrentFrame();
  const len = shot("03B").frames;
  const look = interpolate(f, [s(0.2), s(1.0)], [0, 0.7], { ...clamp, easing: Easing.inOut(Easing.sin) });
  const roll = interpolate(f, [s(0.2), s(0.55)], [0, 1], { ...clamp, easing: Easing.inOut(Easing.quad) });
  const scale = interpolate(f, [0, len], [1.28, 1.4]);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={scale} oy={52}>
        <WitnessScene light={1} robot={{ look, wheel: roll * 40, near: 1 + roll * 0.035 }} plate={false} />
      </Camera>
      <Subtitle text={tl.subs["03B"]} from={s(0.45)} dur={s(tl.vo["03B_robot"]) + 8} />
    </AbsoluteFill>
  );
};

// 피고인석 쪽, 도윤의 뒤에서 멀리 증인석을 본다
const Shot03C: React.FC = () => {
  const f = useCurrentFrame();
  const lean = interpolate(f, [s(0.15), s(0.3)], [0, 1], { ...clamp, easing: Easing.out(Easing.back(2)) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <AbsoluteFill style={{ filter: "blur(3px) brightness(0.85)" }}>
        <CourtWall dim={0.7} />
        <Camera scale={0.62} oy={48} y={-90}>
          <WitnessScene light={1} robot={{ look: 0.7, wheel: 40, near: 1.035 }} plate={false} wall={false} />
        </Camera>
      </AbsoluteFill>
      <StudentBack x={60} y={1040 - lean * 10} scale={1.38} lean={lean} tilt={lean * -2} />
      <Subtitle text={tl.subs["03C"]} from={s(0.2)} dur={s(tl.vo["03C_doyun"]) + 8} />
    </AbsoluteFill>
  );
};

// 검사석 쪽, 검사의 뒤에서 증인석을 본다
const Shot03D: React.FC = () => {
  const f = useCurrentFrame();
  const len = shot("03D").frames;
  const tilt = interpolate(f, [s(0.3), s(0.6), s(1.6), s(2.0)], [0, 3, 3, -1], clamp);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <AbsoluteFill style={{ filter: "blur(2.5px) brightness(0.9)" }}>
        <CourtWall dim={0.75} />
        <Camera scale={interpolate(f, [0, len], [0.7, 0.74])} oy={50} x={170} y={-60}>
          <WitnessScene light={1} robot={{ look: 0.7, wheel: 40, near: 1.035 }} plate={false} wall={false} />
        </Camera>
      </AbsoluteFill>
      <ProsecutorBack x={-250} y={1000} scale={1.45} tilt={tilt} />
      <Subtitle text={tl.subs["03D"]} from={s(0.2)} dur={s(tl.vo["03D_prosecutor"]) + 8} />
    </AbsoluteFill>
  );
};

// 침묵. 센서가 천천히 아래로, 1cm 뒤로
const Shot03E: React.FC = () => {
  const f = useCurrentFrame();
  const look = interpolate(f, [s(0.25), s(1.15)], [0.7, -1], { ...clamp, easing: Easing.inOut(Easing.sin) });
  const back = interpolate(f, [s(0.75), s(1.15)], [0, 1], { ...clamp, easing: Easing.inOut(Easing.quad) });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Camera scale={2.05} oy={51}>
        <WitnessScene light={1} robot={{ look, wheel: 40 - back * 25, near: 1.035 - back * 0.03 }} />
      </Camera>
    </AbsoluteFill>
  );
};

const SHOTS: Record<string, React.FC> = { "02G": Shot02G, "03A": Shot03A, "03B": Shot03B, "03C": Shot03C, "03D": Shot03D, "03E": Shot03E };

export const RobotWitnessSample: React.FC = () => (
  <AbsoluteFill style={{ background: "#000" }}>
    {tl.shots.map((sh) => {
      const Comp = SHOTS[sh.id];
      return (
        <Sequence key={sh.id} from={sh.from} durationInFrames={sh.frames}>
          <Comp />
          <Sfx list={(sh as { sfx?: (string | number)[][] }).sfx} />
          <Vo list={(sh as { vo?: (string | number)[][] }).vo} />
        </Sequence>
      );
    })}
    {/* 법정 룸톤은 의사봉 뒤부터 */}
    <Sequence from={shot("03A").from}>
      <Audio src={staticFile("audio/sfx/room_sample.wav")} volume={0.18} />
    </Sequence>
    <FilmLook />
  </AbsoluteFill>
);
