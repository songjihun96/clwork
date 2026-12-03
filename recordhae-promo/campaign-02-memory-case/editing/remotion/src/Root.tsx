import React from "react";
import { Composition } from "remotion";
import { Master } from "./Master";
import tl from "./timeline.json";

export const Root: React.FC = () => (
  <>
    <Composition id="master" component={Master} durationInFrames={tl.frames} fps={tl.fps} width={1080} height={1920} />
  </>
);
