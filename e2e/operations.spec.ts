import { expect, test } from '@playwright/test'

const BASE = process.env.OIV_BASE_URL ?? 'http://127.0.0.1:8000'
const API = `${BASE}/api/v1`

/**
 * Phase 4 (OIV-004 §七): release-candidate operational surfaces —
 * system health on the Overview page, model integrity + database backup on the
 * Models page, and the build identity shown in the UI.
 */

test.describe('phase 4 operations', () => {
  test('overview shows the system health panel with real checks', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'System health' })).toBeVisible({ timeout: 20000 })

    // Startup checks come from the edge service, not from fixtures.
    for (const name of ['data-directory', 'database', 'input-directory', 'model-directory', 'log-directory']) {
      await expect(page.getByText(name, { exact: true }).first()).toBeVisible({ timeout: 15000 })
    }
    // The overall badge must be a real assessment.
    await expect(page.getByText(/^(OK|WARN|FAIL)$/).first()).toBeVisible({ timeout: 15000 })
    await page.screenshot({ path: '../docs/screenshots/19-overview-health.png', fullPage: true })
  })

  test('overview shows build identity', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByText('ONNX Runtime', { exact: false }).first()).toBeVisible({ timeout: 20000 })
    await expect(page.getByText('Commit', { exact: true })).toBeVisible()
    await expect(page.getByText('Built', { exact: true })).toBeVisible()
  })

  test('models page shows persisted model integrity', async ({ page }) => {
    await page.goto('/models')
    await expect(page.getByRole('heading', { name: 'Models & Devices', level: 1 })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Model integrity' })).toBeVisible({ timeout: 20000 })
    await expect(page.getByText('integrity verified').first()).toBeVisible({ timeout: 20000 })
    await expect(page.getByText('license approved').first()).toBeVisible()
    // Re-verify is a real action against the registry.
    await page.getByRole('button', { name: /Re-verify/ }).click()
    await expect(page.getByText('Models re-verified')).toBeVisible({ timeout: 60000 })
    await page.screenshot({ path: '../docs/screenshots/20-models-integrity.png', fullPage: true })
  })

  test('backup can be created and is listed', async ({ page, request }) => {
    await page.goto('/models')
    await expect(page.getByRole('heading', { name: 'Database backup' })).toBeVisible({ timeout: 20000 })
    await page.getByRole('button', { name: /Back up now/ }).click()
    await expect(page.getByText('Backup created')).toBeVisible({ timeout: 60000 })
    await expect(page.getByText(/openinspect-.*\.db/).first()).toBeVisible({ timeout: 15000 })

    // The API agrees.
    const res = await request.get(`${API}/backups`)
    expect(res.ok()).toBeTruthy()
    const body = (await res.json()) as { data: { backups: { fileName: string; integrity: string }[] } }
    expect(body.data.backups.length).toBeGreaterThan(0)
    expect(body.data.backups[0].integrity).toBe('ok')
  })

  test('diagnostics endpoint exposes the operational picture', async ({ request }) => {
    const res = await request.get(`${API}/system/diagnostics`)
    expect(res.ok()).toBeTruthy()
    const { data } = (await res.json()) as {
      data: { status: string; checks: { name: string; status: string }[]; models: { usable: string[] }; logs: unknown }
    }
    expect(['ok', 'warn', 'fail']).toContain(data.status)
    expect(data.checks.length).toBeGreaterThanOrEqual(6)
    expect(Array.isArray(data.models.usable)).toBe(true)
    expect(data.logs).toBeTruthy()
  })

  test('restore without confirmation is refused', async ({ request }) => {
    const created = await request.post(`${API}/backups`)
    expect(created.ok()).toBeTruthy()
    const info = (await created.json()) as { data: { fileName: string } }
    const refusal = await request.post(`${API}/backups/restore`, {
      data: { fileName: info.data.fileName, confirm: false },
    })
    expect(refusal.status()).toBe(409)
    const payload = (await refusal.json()) as { detail: { code: string } }
    expect(payload.detail.code).toBe('restore_not_confirmed')
  })
})
