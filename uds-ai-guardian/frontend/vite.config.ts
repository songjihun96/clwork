import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// 운영 nginx(deploy/nginx/frontend.conf)와 같은 CSP 를 미리 보기에도 걸어, 빌드 결과가 CSP 를 어기지 않는지 확인한다.
const CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; " +
  "font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
const API = process.env.GUARDIAN_API ?? 'http://127.0.0.1:8710'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: '127.0.0.1', port: 5180, strictPort: true, proxy: { '/api': { target: API, changeOrigin: false } } },
  preview: { host: '127.0.0.1', port: 5181, strictPort: true, proxy: { '/api': { target: API, changeOrigin: false } },
    headers: { 'Content-Security-Policy': CSP, 'X-Frame-Options': 'DENY', 'X-Content-Type-Options': 'nosniff' } },
  build: { sourcemap: false, chunkSizeWarningLimit: 600 },
})
