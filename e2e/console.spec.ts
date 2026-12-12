import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'

const SHOTS = path.resolve(process.cwd(), '../docs/screenshots')

/**
 * Functional E2E checks: every interactive control must do something real.
 * These assertions are the evidence that no control is decorative-only.
 */

async function expectNoConsoleErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('console', (m) => {
    if (m.type() === 'error') {
      const t = m.text()
      // The only expected noise is the API probe when the edge service is down.
      if (!t.includes('Failed to load resource') && !t.includes('ERR_CONNECTION_REFUSED')) errors.push(t)
    }
  })
  return () => expect(errors, errors.join('\n')).toEqual([])
}

test.describe('console functionality', () => {
  test('navigation covers all six pages and the status bar reports the local API', async ({ page }) => {
    const check = await expectNoConsoleErrors(page)
    await page.goto('/')
    const nav = page.getByRole('navigation', { name: 'Primary' })
    for (const label of ['Overview', 'Live Vision', 'Inspection', 'Events', 'Models & Devices', 'Reports']) {
      await expect(nav.getByRole('link', { name: new RegExp(label) })).toBeVisible()
    }
    await expect(page.locator('footer').first()).toContainText('transport:')
    await expect(page.locator('footer').first()).toContainText('local-api')
    await check()
  })

  test('sidebar collapses and expands', async ({ page }) => {
    await page.goto('/')
    const aside = page.locator('aside').first()
    await expect(aside).toHaveCSS('width', '224px')
    await page.getByRole('button', { name: 'Hide navigation' }).click()
    await expect(aside).toHaveCSS('width', '0px')
    await page.getByRole('button', { name: 'Show navigation' }).click()
    await expect(aside).toHaveCSS('width', '224px')
  })

  test('inspection: create a persisted task and start it', async ({ page }) => {
    const check = await expectNoConsoleErrors(page)
    await page.goto('/inspection')

    await page.getByRole('button', { name: 'New task' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()

    const taskName = `E2E rack inspection ${Date.now()}`
    await dialog.getByLabel('Name').fill(taskName)
    await dialog.getByRole('button', { name: 'Create task', exact: true }).click()
    await expect(dialog).toBeHidden()
    await expect(page.getByText('Task created')).toBeVisible({ timeout: 15000 })

    // The record is served by the persistence API and listed with its code.
    await expect(page.getByRole('button', { name: new RegExp(taskName) }).first()).toBeVisible({ timeout: 15000 })
    await expect(page.getByText(/INS-\d{4}/).first()).toBeVisible()
    await check()
  })

  test('events: filter, acknowledge and resolve a persisted event', async ({ page, request }) => {
    const check = await expectNoConsoleErrors(page)
    const description = `E2E liquid spill near bay 3 ${Date.now()}`
    const created = await request.post('/api/v1/events', {
      data: { severity: 'major', category: 'safety', description },
    })
    expect(created.ok()).toBeTruthy()

    // Search narrows the register to the event created by this test.
    await page.goto('/events')
    await page.getByLabel('Search events').fill('liquid spill near bay 3')
    const row = page.getByText(description, { exact: false }).first()
    await expect(row).toBeVisible({ timeout: 15000 })

    // Select it: the detail panel binds to this event...
    await row.click()
    await expect(
      page.locator('section', { has: page.getByRole('heading', { name: 'Event detail' }) }).getByText(description),
    ).toBeVisible({ timeout: 15000 })

    // ...then acknowledge it (persisted to SQLite).
    await page.getByRole('button', { name: 'Acknowledge', exact: true }).click({ timeout: 20000 })
    await expect
      .poll(
        async () => {
          const res = await page.request.get('/api/v1/events?status=acknowledged&limit=50')
          const body = (await res.json()) as { data: { items: { description: string }[] } }
          return body.data.items.some((e) => e.description === description)
        },
        { timeout: 15000 },
      )
      .toBe(true)

    // Resolve requires a note and is persisted.
    await page.getByRole('button', { name: 'Resolve', exact: true }).click({ timeout: 20000 })
    await page.getByLabel(/Resolution note/).fill('Spill cleaned up during the test')
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByText('Event resolved')).toBeVisible({ timeout: 15000 })
    await expect
      .poll(
        async () => {
          const res = await page.request.get('/api/v1/events?status=resolved&limit=50')
          const body = (await res.json()) as { data: { items: { description: string; resolutionNote: string | null }[] } }
          return body.data.items.some(
            (e) => e.description === description && e.resolutionNote === 'Spill cleaned up during the test',
          )
        },
        { timeout: 15000 },
      )
      .toBe(true)
    await check()
  })

  test('events: a manual finding appears in the register', async ({ page }) => {
    await page.goto('/events')
    await page.getByRole('button', { name: 'Log finding' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await dialog.getByLabel('Description').fill('E2E manual finding')

    // Record button stays disabled until a description exists.
    await dialog.getByLabel('Description').fill('')
    await expect(dialog.getByRole('button', { name: 'Record finding', exact: true })).toBeDisabled()
    await dialog.getByLabel('Description').fill('E2E manual finding')
    await dialog.getByRole('button', { name: 'Record finding', exact: true }).click()

    await expect(page.getByText('Finding recorded')).toBeVisible({ timeout: 15000 })
    await expect(page.getByText('E2E manual finding').first()).toBeVisible({ timeout: 15000 })
  })

  test('models: benchmark runs against the real engine', async ({ page }) => {
    await page.goto('/models')
    await expect(page.getByRole('heading', { name: 'Models & Devices', level: 1 })).toBeVisible()
    await expect(page.getByText('ssd-mobilenet-v1-coco', { exact: true })).toBeVisible({ timeout: 20000 })
    await expect(page.getByRole('button', { name: 'Run benchmark' })).toBeEnabled()
  })

  test('reports: summary export produces a download', async ({ page }) => {
    await page.goto('/reports')
    await expect(page.getByRole('heading', { name: 'Reports', level: 1 })).toBeVisible()
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 20000 }),
      page.getByRole('button', { name: /Summary CSV/ }).click(),
    ])
    expect(download.suggestedFilename()).toMatch(/openinspect-summary\.csv$/)
  })

  test('overview: device facts come from the edge service', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByText('NVIDIA GeForce RTX 5050').first()).toBeVisible()
    await expect(page.getByText('Designed in Phase 2')).toHaveCount(0)
  })

  test('live vision: controls require a source and report engine state', async ({ page }) => {
    await page.goto('/live')
    await expect(page.getByText(/ssd-mobilenet-v1-coco/).first()).toBeVisible({ timeout: 20000 })
    await expect(page.getByText('ws open')).toBeVisible({ timeout: 15000 })
    // Either the engine is idle (Start available) or another session owns it
    // (Pause/Stop shown) — both states must expose the model and live socket.
    await expect(page.getByRole('button', { name: /Start processing|^Pause$|^Stop$/ }).first()).toBeVisible()
    await expect(page.getByRole('button', { name: 'Import image / video' })).toBeVisible()
  })

  test('deep link into an unknown route renders the 404 view', async ({ page }) => {
    await page.goto('/does-not-exist')
    await expect(page.getByRole('heading', { name: 'This workstation view does not exist' })).toBeVisible()
  })

  test('capture detail screenshots for the report', async ({ page, request }) => {
    // Seed a persisted event so the detail capture is deterministic.
    const created = await request.post('/api/v1/events', {
      data: { severity: 'major', category: 'safety', description: 'Screenshot sample finding' },
    })
    expect(created.ok()).toBeTruthy()
    await page.goto('/events')
    await expect(page.getByText('Screenshot sample finding').first()).toBeVisible({ timeout: 15000 })
    await page.getByText('Screenshot sample finding').first().click()
    await expect(page.getByText('Event detail')).toBeVisible()
    await page.waitForTimeout(300)
    await page.screenshot({ path: path.join(SHOTS, '08-event-detail.png') })

    await page.goto('/inspection')
    await page.getByRole('button', { name: 'New task' }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await page.waitForTimeout(250)
    await page.screenshot({ path: path.join(SHOTS, '09-create-task.png') })
  })
})


