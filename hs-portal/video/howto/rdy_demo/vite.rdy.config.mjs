// 준비해 사용법 영상 촬영용 화면 — 실제 frontend-readyhae 코드를 그대로 띄우고 API 만 촬영용 서버(8410)로 보낸다.
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const app = path.resolve(here, "../../../frontend-readyhae");
const require = createRequire(path.join(app, "package.json"));
const react = (await import(pathToFileURL(require.resolve("@vitejs/plugin-react")).href)).default;

export default {
  root: app,
  plugins: [react()],
  cacheDir: path.join(here, "data/.vite"),
  server: { host: "127.0.0.1", port: 5192, strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8410", changeOrigin: true } } },
};
