import { defineConfig } from 'vite'

// Keep the original Q01 practice page and the teacher workbench independent.
export default defineConfig(({ mode }) => {
  const port = mode === 'campus' ? process.env.EDU_CAMPUS_PORT || '6010'
    : mode === 'mock' ? '6007' : '6006'
  const proxy = {
    '/api': { target: `http://127.0.0.1:${port}`, changeOrigin: false },
  }
  return {
    server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
    preview: { host: '127.0.0.1', port: 4173, strictPort: true, proxy },
    build: {
      rolldownOptions: {
        input: { practice: 'index.html', teacher: 'teacher.html', campus: 'campus.html' },
      },
    },
  }
})
