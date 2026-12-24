// Serve only the built front end. Keep test scans away from the teacher's 6006 cache.
import { preview } from 'vite'
import { access } from 'node:fs/promises'
await access('dist/teacher.html')
const server = await preview({
  configFile: false,
  preview: {
    host: '127.0.0.1', port: 4186, strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:6016', changeOrigin: false } },
  },
})
server.printUrls()
