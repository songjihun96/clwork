import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 개발: 화면 5200, API 8300. 운영에서는 nginx 가 /api 를 백엔드로 넘긴다(deploy/nginx-lms.conf).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5200,
    proxy: { "/api": { target: "http://127.0.0.1:8300", changeOrigin: false } },
  },
  build: { chunkSizeWarningLimit: 1200 },
});
