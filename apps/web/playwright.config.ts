import { defineConfig } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { delimiter, resolve } from 'node:path'

const root = resolve(import.meta.dirname, '../..')
const windows = process.platform === 'win32'
const venvPython = resolve(root, windows ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const pythonBin = process.env.PYTHON_BIN || (existsSync(venvPython) ? venvPython : windows ? 'python' : 'python3')
process.env.PYTHON_BIN = pythonBin

const live = process.env.WEB_LIVE_API === '1'
const fake = process.env.WEB_FAKE_API === '1'
if (live && fake) throw new Error('Choose either WEB_FAKE_API or WEB_LIVE_API')
const integration = live || fake
if (integration) {
  process.env.WEB_TEST_SECRET ??= randomUUID()
  process.env.JWT_SECRET = process.env.WEB_TEST_SECRET
  // Only the synthetic token issuer uses the demo environment. The API selects
  // its own model and database dimensions explicitly via --live.
  process.env.DEMO_MODE = 'fake'
  process.env.API_ORIGIN = 'http://127.0.0.1:18154'
}

export default defineConfig({
  testDir: 'tests',
  testIgnore: 'embed.spec.ts',
  ...(live && {
    testMatch: 'isolated-api.spec.ts',
    workers: 1,
    timeout: 300_000,
    expect: { timeout: 90_000 },
    preserveOutput: 'never' as const,
  }),
  use: {
    baseURL: 'http://127.0.0.1:5184',
    channel: process.env.PLAYWRIGHT_CHANNEL,
  },
  webServer: [
    ...(integration ? [{
      command: `${windows ? '' : 'exec '}"${pythonBin}" -m scripts.web_test_api${live ? ' --live' : ''}`,
      cwd: root,
      env: { PYTHONPATH: [resolve(root, 'services/api'), root].join(delimiter), PYTHONUTF8: '1' },
      timeout: live ? 180_000 : 60_000,
      url: 'http://127.0.0.1:18154/healthz',
      gracefulShutdown: { signal: 'SIGINT' as const, timeout: 10000 },
    }] : []),
    {
      command: 'npm run build && npm run preview -- --port 5184',
      url: 'http://127.0.0.1:5184',
    },
  ],
})
