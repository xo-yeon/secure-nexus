import { defineConfig } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '../..')
const venvPython = resolve(root, '.venv/bin/python')
const pythonBin = process.env.PYTHON_BIN || (existsSync(venvPython) ? venvPython : 'python3')
process.env.PYTHON_BIN = pythonBin

const integration = process.env.WEB_FAKE_API === '1'
if (integration) {
  process.env.WEB_TEST_SECRET ??= randomUUID()
  process.env.JWT_SECRET = process.env.WEB_TEST_SECRET
  process.env.DEMO_MODE = 'fake'
  process.env.API_ORIGIN = 'http://127.0.0.1:18154'
}

export default defineConfig({
  testDir: 'tests',
  use: {
    baseURL: 'http://127.0.0.1:5184',
    channel: process.env.PLAYWRIGHT_CHANNEL,
  },
  webServer: [
    ...(integration ? [{
      command: `cd ../.. && PYTHONPATH=services/api:. exec "${pythonBin}" -m scripts.web_test_api`,
      url: 'http://127.0.0.1:18154/healthz',
      gracefulShutdown: { signal: 'SIGINT' as const, timeout: 10000 },
    }] : []),
    {
      command: 'npm run build && npm run preview -- --port 5184',
      url: 'http://127.0.0.1:5184',
    },
  ],
})
