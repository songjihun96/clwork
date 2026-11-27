import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 준비해(readyhae.ggm.kr). 자체 백엔드(readyhae-backend, :8400)를 쓴다.
// 계정은 UDJ 계정이지만, 화면은 준비해 백엔드만 부른다(백엔드가 UDJ 에 확인한다).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5177,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8400', changeOrigin: true },
    },
  },
})
