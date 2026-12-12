// 사용법 영상 렌더
//   node render_howto.mjs rdy|rh|both       → ../howto/<이름>_howto.mp4 (both = 준비해+기록해 합본)
//   node render_howto.mjs rdy --stills      → 검수용 정지 화면(review/howto_<이름>/)
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const stills = args.includes("--stills");
const [name, ...only] = args.filter((a) => !a.startsWith("--"));
const tl = JSON.parse(fs.readFileSync(path.join(here, `remotion/howto/timeline_${name}.json`), "utf8"));
const OUT = path.resolve(here, `../howto/${{ rdy: "readyhae", rh: "recordhae", both: "readyhae_recordhae" }[name]}_howto.mp4`);

console.log("bundling…");
const serveUrl = await bundle({ entryPoint: path.join(here, "remotion/index.ts"), publicDir: path.join(here, "public") });
const comp = await selectComposition({ serveUrl, id: `howto-${name}`, inputProps: { name } });
if (stills) {
  const dir = path.resolve(here, `review/howto_${name}`);
  fs.mkdirSync(dir, { recursive: true });
  for (const s of tl.scenes) {
    if (only.length && !only.includes(s.id)) continue;
    // 문장마다 한 장(커서가 누르는 순간 근처)
    const picks = s.lines.map((l) => s.from + Math.min(s.frames - 1, l.at + Math.round(l.frames * 0.7)));
    for (const f of picks) await renderStill({ composition: comp, serveUrl, output: path.join(dir, `${String(f).padStart(5, "0")}_${s.id}.png`), frame: f, scale: 0.5, inputProps: { name } });
  }
  console.log("stills →", dir);
  process.exit(0);
}
const raw = path.join(os.tmpdir(), `howto_${name}_raw.mp4`);
let last = -1;
const t0 = Date.now();
await renderMedia({
  composition: comp, serveUrl, codec: "h264", outputLocation: raw, inputProps: { name },
  crf: 10, pixelFormat: "yuv420p", imageFormat: "jpeg", jpegQuality: 95, audioBitrate: "192k",
  // 중간 파일은 빠르게(화질은 crf 10 으로 충분) — CPU 를 화면 그리기에 더 쓴다(2026-11-25)
  x264Preset: "veryfast",
  concurrency: Math.max(2, Math.floor(os.cpus().length * 0.75)),
  onProgress: ({ progress }) => {
    const p = Math.floor(progress * 50);
    if (p !== last) { last = p; process.stdout.write(`\r${name} ${Math.round(progress * 100)}%  `); }
  },
});
console.log(`\nrendered in ${Math.round((Date.now() - t0) / 1000)}s`);
fs.mkdirSync(path.dirname(OUT), { recursive: true });
execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", raw,
  "-vf", "scale=in_range=full:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,format=yuv420p",
  "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-level", "4.2",
  "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
  "-r", "60", "-g", "120",
  "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
  "-movflags", "+faststart", OUT]);
fs.unlinkSync(raw);
console.log("→", OUT);
