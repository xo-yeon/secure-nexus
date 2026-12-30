import { copyFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const outDir = resolve('dist-module')

export default defineConfig({
  publicDir: false,
  plugins: [react(), {
    name: 'copy-embed-loader',
    closeBundle: () => copyFile(resolve('public/embed.js'), resolve(outDir, 'embed.js')),
  }],
  build: {
    outDir,
    rolldownOptions: { input: {
      embed: resolve('embed.html'), callback: resolve('callback.html'), admin: resolve('admin.html'),
    } },
  },
})
