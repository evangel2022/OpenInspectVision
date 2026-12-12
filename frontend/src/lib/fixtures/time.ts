/**
 * DEMO FIXTURES — static, hand-authored data used to exercise the Phase 1 UI.
 *
 * Every entity produced here carries an explicit provenance value
 * ('simulation' or 'fixture'). These fixtures are NOT measurements and are NOT
 * model output; the UI labels them as such.
 */

export const BASE_TIME = new Date('2026-12-11T10:24:00+08:00').getTime()

export function ago(seconds: number): string {
  return new Date(BASE_TIME - seconds * 1000).toISOString()
}
