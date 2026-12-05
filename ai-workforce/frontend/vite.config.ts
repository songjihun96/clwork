import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dev:demo 는 분리된 DEMO 서버(8711)에 붙는다
const API = process.env.AIW_API ?? (process.env.npm_lifecycle_event === "dev:demo" ? "http://127.0.0.1:8711" : "http://127.0.0.1:8710");
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5210,
    strictPort: true,
    proxy: { "/api": API, "/ws": { target: API.replace("http", "ws"), ws: true } },
  },
});
