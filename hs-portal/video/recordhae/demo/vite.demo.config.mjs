// 기록해 영상 촬영용 화면 — 실제 frontend-journal 코드를 그대로 띄우되, API 를 테스트 기록해 서버(8101)로 보낸다.
//   (frontend-journal 폴더에서) npx vite --config ../video/recordhae/demo/vite.demo.config.mjs
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const app = path.resolve(here, "../../../frontend-journal");
const require = createRequire(path.join(app, "package.json"));
const react = (await import(pathToFileURL(require.resolve("@vitejs/plugin-react")).href)).default;

export default {
  root: app,
  plugins: [react()],
  cacheDir: path.join(here, "data/.vite"),
  server: {
    host: "127.0.0.1",
    port: 5191,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8101", changeOrigin: true } },
  },
};
