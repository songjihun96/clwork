import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 개발: 화면 5300 → API 8400
export default defineConfig({
  plugins: [react()],
  server: { port: 5300, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8400' } },
  build: { outDir: 'dist', sourcemap: false },
})
