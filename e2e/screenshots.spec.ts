import { expect, test } from '@playwright/test'
import path from 'node:path'

const SHOTS = path.resolve(process.cwd(), '../docs/screenshots')

const PAGES = [
  { path: '/', name: '01-overview', heading: 'Overview' },
  { path: '/live', name: '02-live-vision', heading: 'Live Vision' },
  { path: '/inspection', name: '03-inspection', heading: 'Inspection' },
  { path: '/events', name: '04-events', heading: 'Events' },
  { path: '/models', name: '05-models-devices', heading: 'Models & Devices' },
  { path: '/reports', name: '06-reports', heading: 'Reports' },
]

test.describe('console screenshots', () => {
  for (const p of PAGES) {
    test(`capture ${p.name}`, async ({ page }) => {
      await page.goto(p.path)
      await expect(page.getByRole('heading', { name: p.heading, level: 1 })).toBeVisible()
      await expect(page.locator('footer').first()).toContainText('api-connected')
      await page.waitForTimeout(400)
      await page.screenshot({ path: path.join(SHOTS, `${p.name}.png`) })
    })
  }

  test('capture narrow viewport overview', async ({ page }) => {
    await page.setViewportSize({ width: 900, height: 1100 })
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible()
    await page.waitForTimeout(300)
    await page.screenshot({ path: path.join(SHOTS, '07-responsive-900.png') })
  })
})


