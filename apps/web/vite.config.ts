import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const target = process.env.API_ORIGIN || 'http://127.0.0.1:8000'
const local = {
  host: '127.0.0.1',
  strictPort: true,
  proxy: { '/healthz': target, '/v1/': target },
}

export default defineConfig({
  plugins: [react()],
  server: local,
  preview: local,
})
