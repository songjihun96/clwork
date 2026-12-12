import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 출근해(chulgeunhae.ggm.kr). 자체 백엔드(chulgeun-backend, 개발 :8620)만 부른다.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5198,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8620', changeOrigin: true },
    },
  },
})
