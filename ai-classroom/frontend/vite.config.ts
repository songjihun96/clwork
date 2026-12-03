import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 개발: 화면 5210, API 8510. 운영에서는 API 서버가 dist 를 같은 출처로 내보낸다.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5210,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8510', changeOrigin: false },
      '/ws': { target: 'ws://127.0.0.1:8510', ws: true },
    },
  },
})
