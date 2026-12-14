import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Same-origin with FastAPI after cutover (assets at /assets/*, base '/').
// Dev: Vite :5173 proxies /api and /static to uvicorn :8000.
export default defineConfig({
  base: '/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/static': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/b': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
