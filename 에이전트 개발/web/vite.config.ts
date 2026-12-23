import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 개발 서버는 /api, /ws를 로컬 api(8000)로 넘긴다. 배포에서는 nginx가 같은 일을 한다.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
  build: { sourcemap: false, chunkSizeWarningLimit: 900 },
})
