import { expect, test, type APIRequestContext } from '@playwright/test'
import path from 'node:path'

const SHOTS = path.resolve(process.cwd(), '../docs/screenshots')
const SAMPLES = path.resolve(process.cwd(), '../assets/vision/samples_synthetic')
const VIDEO = path.resolve(process.cwd(), '../assets/generated/demo-synthetic.mp4')
const BASE = process.env.OIV_BASE_URL ?? 'http://127.0.0.1:8000'

/**
 * Phase 2 functional E2E: drives the real vision engine through the UI.
 * Each test starts from a clean engine state (the service keeps one session).
 */

async function resetEngine(request: APIRequestContext) {
  await request.post(`${BASE}/api/v1/vision/session/stop`)
  const sources = await request.get(`${BASE}/api/v1/vision/sources`)
  for (const src of (await sources.json()).data ?? []) {
    await request.delete(`${BASE}/api/v1/vision/sources/${src.id}`)
  }
}

/** Wait until the UI is idle (no Pause/Stop buttons) so Start is available. */
async function waitIdle(page: import('@playwright/test').Page) {
  await expect(page.getByRole('button', { name: /^Stop$/ })).toHaveCount(0, { timeout: 20000 })
}

test.beforeEach(async ({ request }) => {
  await resetEngine(request)
})

test.afterEach(async ({ request }) => {
  // The product has one live engine; release it so the next test/run starts clean.
  await request.post(`${BASE}/api/v1/vision/session/stop`).catch(() => undefined)
})

test.describe('live vision workstation', () => {
  test('import image, process, receive real detections', async ({ page }) => {
    await page.goto('/live')
    await expect(page.getByRole('heading', { name: 'Live Vision', level: 1 })).toBeVisible()
    await expect(page.getByText('ws open')).toBeVisible({ timeout: 15000 })
    await waitIdle(page)

    await page.getByTestId('source-file-input').setInputFiles(path.join(SAMPLES, 'demo-scene-wide.png'))
    await expect(page.getByText('Source imported')).toBeVisible({ timeout: 20000 })
    await expect(page.getByRole('button', { name: /^demo-scene-wide\.png image/ })).toBeVisible({ timeout: 15000 })

    await page.getByRole('button', { name: 'Start processing' }).click()
    await expect(page.getByText(/detections [1-9]/, { exact: false }).first()).toBeVisible({ timeout: 120000 })
    await expect(page.getByText(/model inference/).first()).toBeVisible()
    await expect(page.locator('img[alt="Processed video frame with detections"]')).toBeVisible({ timeout: 20000 })
    await page.waitForTimeout(500)
    await page.screenshot({ path: path.join(SHOTS, '11-live-vision-image.png') })
  })

  test('import video, process frames, pause and stop', async ({ page }) => {
    await page.goto('/live')
    await expect(page.getByText('ws open')).toBeVisible({ timeout: 15000 })
    await waitIdle(page)

    await page.getByTestId('source-file-input').setInputFiles(VIDEO)
    await expect(page.getByText('Source imported')).toBeVisible({ timeout: 60000 })

    await page.getByRole('button', { name: 'Start processing' }).click()
    await expect(page.getByRole('button', { name: /^Pause$/ })).toBeVisible({ timeout: 30000 })

    await page.waitForTimeout(8000)
    await expect(page.getByText(/Processing FPS/)).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS, '12-live-vision-video.png') })

    await page.getByRole('button', { name: /^Pause$/ }).click({ timeout: 20000 })
    await expect(page.getByRole('button', { name: /^Resume$/ })).toBeVisible({ timeout: 15000 })
    await expect(page.getByText('Processing paused')).toBeVisible()
    await page.waitForTimeout(800)
    await page.screenshot({ path: path.join(SHOTS, '13-live-vision-paused.png') })

    await page.getByRole('button', { name: /^Resume$/ }).click({ timeout: 20000 })
    await page.getByRole('button', { name: /^Stop$/ }).click({ timeout: 20000 })
    await waitIdle(page)
  })

  test('rejects invalid format with a clear message', async ({ page }) => {
    await page.goto('/live')
    await expect(page.getByText('ws open')).toBeVisible({ timeout: 15000 })
    await page.getByTestId('source-file-input').setInputFiles({
      name: 'notes.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from('not an image'),
    })
    await expect(page.getByText('Import rejected')).toBeVisible({ timeout: 20000 })
    await expect(page.getByText(/unsupported_format/)).toBeVisible()
  })
})

test.describe('models & devices (real engine)', () => {
  test('model registry, provider matrix and benchmark', async ({ page }) => {
    await page.goto('/models')
    await expect(page.getByRole('heading', { name: 'Models & Devices', level: 1 })).toBeVisible()
    await expect(page.getByText('ssd-mobilenet-v1-coco', { exact: true })).toBeVisible({ timeout: 20000 })
    await expect(page.getByText('Apache-2.0').first()).toBeVisible()
    await expect(page.getByText(/onnxruntime 1\./).first()).toBeVisible({ timeout: 20000 })

    await page.getByRole('button', { name: 'Run benchmark' }).click()
    await expect(page.getByText('Benchmark complete')).toBeVisible({ timeout: 90000 })
    await expect(page.getByText(/Cold start/)).toBeVisible()
    await page.waitForTimeout(400)
    await page.screenshot({ path: path.join(SHOTS, '14-models-benchmark.png'), fullPage: true })
  })
})







