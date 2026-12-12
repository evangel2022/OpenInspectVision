/**
 * Offline-resilience contract — run by `scripts/verify_offline.ps1`, which:
 *
 *   1. serves `frontend/dist` with a plain static file server on :8090
 *      (the SPA shell, exactly as the product would serve it),
 *   2. runs this spec with OIV_BASE_URL=http://127.0.0.1:8090 while the edge
 *      service is NOT listening on :8000.
 *
 * The console must boot from the static shell, clearly report that the edge
 * service (and therefore the persisted SQLite data) is unavailable, and must not
 * invent business records.
 */
import { expect, test } from '@playwright/test'
import path from 'node:path'

const SHOTS = path.resolve(process.cwd(), '../docs/screenshots')

test.describe('offline resilience', () => {
  test('console boots without the edge service and reports it honestly', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
    await expect(page.locator('footer').first()).toContainText('api-offline')
    await page.waitForTimeout(1200)
    await expect(page.getByRole('heading', { name: 'Camera sources', level: 2 })).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS, '10-offline-overview.png'), fullPage: true })

    for (const [route, heading] of [
      ['/live', 'Live Vision'],
      ['/inspection', 'Inspection'],
      ['/events', 'Events'],
      ['/models', 'Models & Devices'],
      ['/reports', 'Reports'],
    ]) {
      await page.goto(route)
      await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
    }

    // Business pages must say the persistence layer is unreachable…
    await page.goto('/events')
    await expect(page.getByText('Could not load events', { exact: false })).toBeVisible({ timeout: 20000 })
    await page.goto('/reports')
    await expect(page.getByText('Could not load the report summary', { exact: false })).toBeVisible({ timeout: 20000 })

    // …and never invent device facts.
    await page.goto('/models')
    await expect(page.getByText('Unavailable — edge service offline')).toBeVisible()
  })
})
