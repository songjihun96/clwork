import React from "react";
import { Composition } from "remotion";
import { Main } from "./Main";
import { TIMELINES } from "./lib";
import { SCHOOL_TIMELINES, SchoolMain } from "./school/SchoolMain";
import { RH_TIMELINES, RecordhaeMain } from "./recordhae/Main";
import { TRIO_TL, TrioMain } from "./trio/Main";
import { HOWTO, HowtoMain } from "./howto/Howto";

export const Root: React.FC = () => (
  <>
    {Object.values(TIMELINES).map((tl) => (
      <Composition
        key={tl.version}
        id={`udj-${tl.version}`}
        component={Main}
        durationInFrames={tl.frames}
        fps={tl.fps}
        width={1920}
        height={1080}
        defaultProps={{ version: tl.version }}
      />
    ))}
    {/* 학교·교사용 기능 소개영상 */}
    {Object.values(SCHOOL_TIMELINES).map((tl) => (
      <Composition
        key={tl.version}
        id={`school-${tl.version.replace(/_/g, "-")}`}
        component={SchoolMain}
        durationInFrames={tl.frames}
        fps={tl.fps}
        width={1920}
        height={1080}
        defaultProps={{ version: tl.version }}
      />
    ))}
    {/* 기록해 학교·교사용 통합 소개영상 */}
    {Object.values(RH_TIMELINES).map((tl) => (
      <Composition
        key={tl.version}
        id={`recordhae-${tl.version}`}
        component={RecordhaeMain}
        durationInFrames={tl.frames}
        fps={tl.fps}
        width={1920}
        height={1080}
        defaultProps={{ version: tl.version }}
      />
    ))}
    {/* 세 서비스 홍보영상(우리동네 직업계고 → 준비해 → 기록해) */}
    <Composition id="trio-promo" component={TrioMain} durationInFrames={TRIO_TL.frames} fps={TRIO_TL.fps} width={1920} height={1080} />
    {/* 사용법 영상(준비해·기록해) */}
    {Object.entries(HOWTO).map(([name, tl]) => (
      <Composition key={name} id={`howto-${name}`} component={HowtoMain} durationInFrames={tl.frames} fps={tl.fps}
        width={1920} height={1080} defaultProps={{ name }} />
    ))}
  </>
);
