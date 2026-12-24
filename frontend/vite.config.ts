import { defineConfig } from 'vite'

// Keep the original Q01 practice page and the teacher workbench independent.
export default defineConfig(({ mode }) => {
  const proxy = {
    '/api': { target: mode === 'mock' ? 'http://127.0.0.1:6007' : 'http://127.0.0.1:6006', changeOrigin: false },
  }
  return {
    server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
    preview: { host: '127.0.0.1', port: 4173, strictPort: true, proxy },
    build: {
      rolldownOptions: {
        input: { practice: 'index.html', teacher: 'teacher.html' },
      },
    },
  }
})
