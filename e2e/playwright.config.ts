import { defineConfig, devices } from '@playwright/test'

/**
 * E2E configuration for the OpenInspect Vision console.
 *
 * Default target is the production single-origin server (edge service serving
 * the built UI on :8000). For dev-server runs set OIV_BASE_URL=http://127.0.0.1:5173.
 * Select a suite explicitly, e.g.
 *   pnpm exec playwright test console.spec.ts screenshots.spec.ts
 * Screenshots land in ../docs/screenshots.
 */
export default defineConfig({
  testDir: '.',
  timeout: 45_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.OIV_BASE_URL ?? 'http://127.0.0.1:8000',
    viewport: { width: 1600, height: 1000 },
    deviceScaleFactor: 1,
    screenshot: 'only-on-failure',
    trace: 'off',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1600, height: 1000 },
        channel: undefined,
      },
    },
  ],
})
