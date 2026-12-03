// 세 서비스 홍보영상 렌더
//   node render_trio.mjs            → ../trio/trio_promo.mp4
//   node render_trio.mjs --stills   → 검수용 정지 화면(review/trio/)
// 렌더 뒤 ffmpeg 로 표준 yuv420p(BT.709) · -16 LUFS · faststart 로 다시 인코딩한다(render.mjs 와 같은 규격).
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const stills = process.argv.includes("--stills");
const only = process.argv.filter((a) => !a.startsWith("--")).slice(2);
const tl = JSON.parse(fs.readFileSync(path.join(here, "remotion/trio/timeline.json"), "utf8"));
const OUT = path.resolve(here, "../trio/trio_promo.mp4");

console.log("bundling…");
const serveUrl = await bundle({ entryPoint: path.join(here, "remotion/index.ts"), publicDir: path.join(here, "public") });
const comp = await selectComposition({ serveUrl, id: "trio-promo" });
if (stills) {
  const dir = path.resolve(here, "review/trio");
  fs.mkdirSync(dir, { recursive: true });
  for (const s of tl.scenes) {
    if (only.length && !only.includes(s.id)) continue;
    for (const p of [0.15, 0.4, 0.65, 0.9]) {
      const f = s.from + Math.round(s.frames * p);
      await renderStill({ composition: comp, serveUrl, output: path.join(dir, `${String(f).padStart(5, "0")}_${s.id}.png`), frame: f, scale: 0.5 });
    }
  }
  console.log("stills →", dir);
  process.exit(0);
}
const raw = path.join(os.tmpdir(), "trio_raw.mp4");
let last = -1;
const t0 = Date.now();
await renderMedia({
  composition: comp, serveUrl, codec: "h264", outputLocation: raw,
  crf: 10, pixelFormat: "yuv420p", imageFormat: "jpeg", jpegQuality: 95, audioBitrate: "192k", x264Preset: "medium",
  concurrency: Math.max(2, Math.floor(os.cpus().length * 0.75)),
  onProgress: ({ progress }) => {
    const p = Math.floor(progress * 50);
    if (p !== last) { last = p; process.stdout.write(`\rtrio ${Math.round(progress * 100)}%  `); }
  },
});
console.log(`\nrendered in ${Math.round((Date.now() - t0) / 1000)}s`);
fs.mkdirSync(path.dirname(OUT), { recursive: true });
execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", raw,
  "-vf", "scale=in_range=full:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,format=yuv420p",
  "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high", "-level", "4.2",
  "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
  "-r", "60", "-g", "120",
  "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
  "-movflags", "+faststart", OUT]);
fs.unlinkSync(raw);
console.log("→", OUT);
