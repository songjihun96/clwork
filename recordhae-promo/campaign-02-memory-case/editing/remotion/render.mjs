// THE MEMORY CASE 렌더
//   node render.mjs sample-robot            → ../../exports/previews/sample-robot.mp4
//   node render.mjs sample-robot --stills   → ../../exports/previews/stills/ (검수용)
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const id = process.argv[2] || "sample-robot";
const stills = process.argv.includes("--stills");
const outDir = path.resolve(here, "../../exports/previews");
fs.mkdirSync(outDir, { recursive: true });

const serveUrl = await bundle({ entryPoint: path.join(here, "src/index.ts"), publicDir: path.join(here, "public") });
const comp = await selectComposition({ serveUrl, id });

if (stills) {
  const dir = path.join(outDir, "stills", process.env.STILLS_DIR || id);
  fs.mkdirSync(dir, { recursive: true });
  const frames = process.argv.filter((a) => /^\d+$/.test(a)).map(Number);
  for (const f of frames.length ? frames : [0]) {
    await renderStill({ composition: comp, serveUrl, frame: f, output: path.join(dir, `${String(f).padStart(4, "0")}.png`), scale: 0.5 });
  }
  console.log("stills →", dir);
  process.exit(0);
}

const raw = path.join(os.tmpdir(), `${id}_raw.mp4`);
let last = -1;
await renderMedia({
  composition: comp, serveUrl, codec: "h264", outputLocation: raw, crf: 12, pixelFormat: "yuv420p",
  imageFormat: "jpeg", jpegQuality: 95, audioBitrate: "192k",
  concurrency: Math.max(2, Math.floor(os.cpus().length * 0.6)),
  onProgress: ({ progress }) => {
    const p = Math.floor(progress * 20);
    if (p !== last) { last = p; process.stdout.write(`\r${id} ${Math.round(progress * 100)}%  `); }
  },
});
const out = path.join(outDir, `${id}.mp4`);
execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", raw,
  "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high", "-pix_fmt", "yuv420p",
  "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
  "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
  "-movflags", "+faststart", out]);
fs.unlinkSync(raw);
console.log("\n→", out);
