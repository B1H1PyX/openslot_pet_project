import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Same-origin with FastAPI after cutover (assets at /assets/*, base '/').
// Dev: Vite :5173 proxies /api and /static to uvicorn :8000.
//
// `--mode demo` builds the static GitHub Pages demo: the API is mocked in the browser
// (src/demo/), the app lives under DEMO_BASE and the output goes to dist-demo/.
export default defineConfig(({ mode }) => {
  const demo = mode === 'demo'
  if (!demo && process.env.VITE_DEMO) {
    throw new Error('VITE_DEMO is reserved for `--mode demo`; refusing to build it into this bundle.')
  }
  return {
    base: demo ? (process.env.DEMO_BASE ?? '/openslot_pet_project/demo/') : '/',
    plugins: [react()],
    build: demo ? { outDir: 'dist-demo' } : {},
    server: {
      port: 5173,
      proxy: demo
        ? undefined
        : {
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
  }
})
