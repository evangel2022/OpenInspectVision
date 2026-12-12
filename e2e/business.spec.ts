import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import path from 'node:path'

const SHOTS = path.resolve(process.cwd(), '../docs/screenshots')
const BASE = process.env.OIV_BASE_URL ?? 'http://127.0.0.1:8000'
const API = `${BASE}/api/v1`

/**
 * Phase 3 functional E2E: the persisted inspection workflow driven through the UI
 * against the real edge service + SQLite database + ONNX Runtime engine.
 */

async function apiJson<T>(request: APIRequestContext, method: 'GET' | 'POST' | 'DELETE', path: string, data?: unknown) {
  const res = await request.fetch(`${API}${path}`, { method, data })
  expect(res.ok(), `${method} ${path} -> ${res.status()}`).toBeTruthy()
  return (await res.json()) as { data: T }
}

async function resetBusiness(request: APIRequestContext) {
  await request.post(`${API}/vision/session/stop`)
  const tasks = await apiJson<{ items: { id: string; status: string }[] }>(request, 'GET', '/tasks?limit=200')
  for (const task of tasks.data.items) {
    if (task.status === 'running' || task.status === 'paused') continue
    await request.delete(`${API}/tasks/${task.id}`)
  }
  const sources = await apiJson<{ id: string }[]>(request, 'GET', '/vision/sources')
  for (const source of sources.data) {
    await request.delete(`${API}/vision/sources/${source.id}`)
  }
}

async function attachSource(request: APIRequestContext): Promise<string> {
  const video = path.resolve(process.cwd(), '../assets/generated/demo-synthetic.mp4')
  const fs = await import('node:fs/promises')
  const bytes = await fs.readFile(video)
  const res = await request.post(`${API}/vision/sources`, {
    multipart: { file: { name: 'demo-synthetic.mp4', mimeType: 'video/mp4', buffer: bytes } },
  })
  expect(res.ok(), `upload -> ${res.status()}`).toBeTruthy()
  const body = (await res.json()) as { data: { id: string } }
  return body.data.id
}

async function waitForTasksPage(page: Page) {
  await expect(page.getByRole('heading', { name: 'Inspection', level: 1 })).toBeVisible()
  await expect(page.getByText('persisted', { exact: false }).first()).toBeVisible()
}

test.describe('phase 3 persisted workflow', () => {
  test.beforeEach(async ({ request }) => {
    await resetBusiness(request)
  })

  test('task created in the UI is persisted and survives a reload', async ({ page }) => {
    await page.goto('/inspection')
    await waitForTasksPage(page)

    await page.getByRole('button', { name: 'New task' }).click()
    await page.getByLabel('Name').fill(`UI persisted task ${Date.now()}`)
    await page.getByLabel('Description').fill('created by the Playwright suite')
    await page.getByRole('button', { name: 'Create task', exact: true }).click()
    await expect(page.getByText('Task created')).toBeVisible({ timeout: 15000 })

    // Reload: the record must come from SQLite, not React state.
    await page.reload()
    await waitForTasksPage(page)
    await expect(page.getByText('UI persisted task', { exact: false }).first()).toBeVisible({ timeout: 15000 })
    await page.screenshot({ path: path.join(SHOTS, '15-inspection-persisted.png') })
  })

  test('manual finding is persisted and can be acknowledged + resolved', async ({ page }) => {
    await page.goto('/events')
    await expect(page.getByRole('heading', { name: 'Events', level: 1 })).toBeVisible()
    await expect(page.getByText('persisted').first()).toBeVisible()

    await page.getByRole('button', { name: 'Log finding' }).click()
    await page.getByLabel('Description').fill('Operator observed water on the floor near bay 3')
    await page.getByRole('button', { name: 'Record finding', exact: true }).click()
    await expect(page.getByText('Finding recorded')).toBeVisible({ timeout: 15000 })
    await expect(page.getByText('water on the floor').first()).toBeVisible({ timeout: 15000 })

    await page.getByRole('button', { name: 'Acknowledge', exact: true }).click()
    // The server must have persisted the disposition (verify through the API, so the
    // assertion cannot accidentally match a <select> option).
    await expect
      .poll(
        async () => {
          const res = await page.request.get(`${API}/events?status=acknowledged&limit=5`)
          const body = (await res.json()) as { data: { items: { description: string }[] } }
          return body.data.items.some((e) => e.description.includes('water on the floor'))
        },
        { timeout: 15000 },
      )
      .toBe(true)

    await page.getByRole('button', { name: 'Resolve', exact: true }).click()
    await page.getByLabel(/Resolution note/).fill('Area dried and marked with a wet-floor sign')
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByText('Event resolved')).toBeVisible({ timeout: 15000 })

    // After reload the disposition still shows resolved status and the note.
    await page.reload()
    await expect(page.getByText('Area dried and marked with a wet-floor sign')).toBeVisible({ timeout: 15000 })
    await page.screenshot({ path: path.join(SHOTS, '16-events-persisted.png') })
  })

  test('real inference run is summarised and exported', async ({ page, request }) => {
    const stamp = Date.now()
    const sourceId = await attachSource(request)
    await page.goto('/inspection')
    await waitForTasksPage(page)

    // Create a task against the demo clip and start it (real ONNX inference).
    await page.getByRole('button', { name: 'New task' }).click()
    await page.getByLabel('Name').fill(`E2E run ${stamp}`)
    await page.getByLabel('Description').fill('playwright run')
    await page.getByLabel('Input source').selectOption(sourceId)
    await page.getByRole('button', { name: 'Create task', exact: true }).click()
    await expect(page.getByText('Task created')).toBeVisible({ timeout: 15000 })

    await page.getByRole('button', { name: /^Start$/ }).click()
    await expect(page.getByRole('button', { name: /^Stop$/ })).toBeVisible({ timeout: 30000 })
    await page.waitForTimeout(6000)
    await page.getByRole('button', { name: /^Stop$/ }).click()
    await expect
      .poll(
        async () => {
          const res = await page.request.get(`${API}/runs?limit=5`)
          const body = (await res.json()) as { data: { items: { status: string; processedFrames: number }[] } }
          const run = body.data.items[0]
          return run ? `${run.status}:${run.processedFrames > 0}` : 'none'
        },
        { timeout: 30000 },
      )
      .toBe('completed:true')

    await page.goto('/reports')
    await expect(page.getByRole('heading', { name: 'Reports', level: 1 })).toBeVisible()
    await expect(page.getByText('Run report')).toBeVisible({ timeout: 20000 })
    await expect(page.getByText('P95 inference')).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS, '17-reports-run.png'), fullPage: true })

    // CSV export download
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 20000 }),
      page.getByRole('button', { name: /^CSV$/ }).click(),
    ])
    expect(download.suggestedFilename()).toMatch(/\.csv$/)
  })

  test('overview shows persisted counters', async ({ page }) => {
    const created = await page.request.post(`${API}/events`, {
      data: { severity: 'critical', category: 'safety', description: 'Overview KPI probe' },
    })
    expect(created.ok()).toBeTruthy()
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
    await expect(page.getByText('Persisted inspection events')).toBeVisible()
    await expect(page.getByText('persisted · local SQLite').first()).toBeVisible({ timeout: 20000 })
    await page.screenshot({ path: path.join(SHOTS, '18-overview-persisted.png'), fullPage: true })
  })
})
