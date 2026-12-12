import { describe, expect, it } from 'vitest'
import { fmtBytes, fmtDateTime, fmtDuration, fmtNum } from '@/lib/utils'

describe('formatting helpers', () => {
  it('renders an em dash for missing values instead of inventing numbers', () => {
    expect(fmtNum(null)).toBe('—')
    expect(fmtBytes(undefined)).toBe('—')
    expect(fmtDuration(null)).toBe('—')
    expect(fmtDateTime(null)).toBe('—')
  })

  it('formats numbers with fixed precision', () => {
    expect(fmtNum(1234.5, 1)).toBe('1,234.5')
    expect(fmtNum(0)).toBe('0')
  })

  it('formats byte sizes', () => {
    expect(fmtBytes(0)).toBe('0 B')
    expect(fmtBytes(1024 * 1024 * 32.5)).toBe('32.5 MB')
  })

  it('formats durations', () => {
    expect(fmtDuration(420)).toBe('420 ms')
    expect(fmtDuration(65_000)).toBe('1m 05s')
  })
})
