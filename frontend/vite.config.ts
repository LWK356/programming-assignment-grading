import { defineConfig } from 'vite'
const proxy = { '/api': { target: 'http://127.0.0.1:' + (process.env.EDU_CAMPUS_PORT || '6010'), changeOrigin: false } }
export default defineConfig({
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true, proxy },
  build: { assetsDir: 'ui', target: 'es2022', cssCodeSplit: false, chunkSizeWarningLimit: 700 },
})
