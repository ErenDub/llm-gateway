import { describe, expect, it } from 'vitest'

import { formatCost, formatRequestTime } from './format'

describe('formatCost', () => {
  it.each([
    ['0.00001568', '$0.00001568'],
    ['0.00000001', '$0.00000001'],
    ['12.50000000', '$12.50'],
    ['0.00000000', '$0.00'],
    ['3', '$3.00'],
    ['1234567.00000001', '$1,234,567.00000001'],
  ])('formats %s as %s', (cost, expected) => {
    expect(formatCost(cost)).toBe(expected)
  })

  // A float holds about 17 significant digits, so converting would change these.
  it('keeps every digit of a value too precise for a float', () => {
    expect(formatCost('12345678901234567.12345678')).toBe(
      '$12,345,678,901,234,567.12345678',
    )
  })

  it('returns text it does not understand unchanged', () => {
    expect(formatCost('n/a')).toBe('n/a')
  })
})

describe('formatRequestTime', () => {
  const now = new Date(2026, 11, 13, 12, 0)
  const local = (...parts: [number, number, number, number, number, number]) =>
    new Date(...parts).toISOString()

  it('shows only the local time for today', () => {
    const iso = local(2026, 11, 13, 0, 5, 9)

    expect(formatRequestTime(iso, now)).toBe('00:05:09')
  })

  it('adds the date for another day', () => {
    const iso = local(2026, 11, 12, 23, 59, 59)

    expect(formatRequestTime(iso, now)).toBe('Dec 12, 23:59:59')
  })

  it('adds the year for another year', () => {
    const iso = local(2025, 11, 13, 12, 0, 0)

    expect(formatRequestTime(iso, now)).toBe('Dec 13, 2025, 12:00:00')
  })

  it('returns text it cannot read unchanged', () => {
    expect(formatRequestTime('soon', now)).toBe('soon')
  })
})
