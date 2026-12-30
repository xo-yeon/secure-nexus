import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  testMatch: 'embed.spec.ts',
  timeout: 90_000,
  workers: 1,
  expect: { timeout: 12_000 },
  use: { baseURL: 'http://localhost:8090', channel: process.env.PLAYWRIGHT_CHANNEL, actionTimeout: 15_000 },
})
